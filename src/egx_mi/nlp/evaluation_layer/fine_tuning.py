"""Component H: controlled fine-tuning of the extraction model (model-weight improvement, Feedback Loop 2).

Training data eligibility is the core safety rule: only independently verified Gold labels, explicitly approved
Silver labels and independently verified corrections are accepted. Synthetic records, unverified JAIS / Laya
predictions, unverified Loop 1 corrections, guardrail PASS without independent verification, records without
provenance, records with later information and records of held-out periods are rejected (a guardrail PASS is not a
ground-truth label). Training never starts without eligible examples, a local base checkpoint and an explicit call;
no API request or evaluation run triggers it.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .adapters import parse_llm_output
from .config import active_profile
from .release import VersionRegistry

COMPONENT_H_VERSION = "component-h-v1.0.0"
ACCEPTED_SOURCES = {"gold": ("verified",), "silver": ("approved",), "verified_correction": ("verified",)}
REJECTED_SOURCES = {"jais_prediction", "laya_prediction", "loop1_correction", "guardrail_pass", "model_prediction"}


class TrainingBlocked(RuntimeError):
    """Training prerequisites are not met (no eligible data, no local checkpoint, or no explicit approval)."""


def _sha(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def validate_target(target: Any, cfg: dict) -> list[str]:
    """The target must satisfy the approved output contract (same fields and vocabularies as G1)."""
    out, perrs = parse_llm_output(target)
    if perrs or out is None:
        return [e.code for e in perrs] or ["invalid_target"]
    prof = active_profile(cfg)
    errs = []
    for i, ev in enumerate(out.get("events") or []):
        for f in prof.get("required_event_fields", []):
            if f not in ev:
                errs.append(f"events[{i}].{f} missing")
        for f, allowed in (("event_type", "event_types"), ("event_status", "event_statuses"),
                           ("time_horizon", "time_horizons")):
            if f in ev and ev[f] not in prof.get(allowed, []):
                errs.append(f"events[{i}].{f} not allowed")
        for j, c in enumerate(ev.get("affected_companies") or []):
            if c.get("sentiment_polarity") not in prof.get("sentiment_polarities", []):
                errs.append(f"events[{i}].affected_companies[{j}].sentiment_polarity not allowed")
            v = c.get("sentiment_intensity")
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not -1 <= v <= 1:
                errs.append(f"events[{i}].affected_companies[{j}].sentiment_intensity out of range")
    return errs


def check_eligibility(rec: dict, *, held_out: list[tuple[str, str]] | None = None) -> list[str]:
    """Reasons for rejection (empty = eligible). ``held_out``: (start, end) ISO date ranges reserved for validation /
    test of releases; their articles never enter training."""
    reasons = []
    prov = rec.get("provenance") or {}
    if not prov:
        reasons.append("missing_provenance")
    if prov.get("kind") != "real" or rec.get("synthetic"):
        reasons.append("synthetic_or_non_genuine")
    src, ver = rec.get("label_source"), (rec.get("verification") or {})
    if src in REJECTED_SOURCES:
        reasons.append(f"unverified_source:{src}")
    elif src not in ACCEPTED_SOURCES:
        reasons.append(f"unknown_label_source:{src}")
    elif ver.get("status") not in ACCEPTED_SOURCES[src] or not ver.get("verified_by"):
        reasons.append(f"{src}_without_independent_{'/'.join(ACCEPTED_SOURCES[src])}_verification")
    if src == "verified_correction" and (rec.get("loop1_record") or {}).get("training_label_eligible") is False \
            and ver.get("status") != "verified":
        reasons.append("loop1_correction_not_verified")
    pub, used = rec.get("published_at"), rec.get("label_information_until")
    if not pub:
        reasons.append("missing_published_at")
    elif used and str(used) > str(pub) and not rec.get("label_uses_only_article", True):
        reasons.append("future_information")
    if pub and any(a <= str(pub)[:10] <= b for a, b in held_out or []):
        reasons.append("held_out_period")
    return reasons


def prepare_dataset(records: list[dict], cfg: dict, *, validation_start: str, test_start: str,
                    held_out: list[tuple[str, str]] | None = None, name: str = "jais-sft-feedback") -> dict:
    """Eligibility -> contract validation -> dedup -> article-grouped temporal split -> manifest.
    Splits by publication date: train < validation_start <= validation < test_start <= test."""
    if not validation_start < test_start:
        raise ValueError("validation_start must precede test_start")
    rejected, kept, seen = [], [], set()
    for r in records:
        why = check_eligibility(r, held_out=held_out)
        if not why:
            why = [f"target_contract:{e}" for e in validate_target(r.get("target_output"), cfg)]
        key = (str(r.get("article_id")), _sha(r.get("target_output")))
        if not why and key in seen:
            why = ["duplicate"]
        if why:
            rejected.append({"example_id": r.get("example_id"), "article_id": r.get("article_id"), "reasons": why})
            continue
        seen.add(key)
        kept.append(r)
    splits: dict[str, list] = {"train": [], "validation": [], "test": []}
    art_split: dict[str, str] = {}
    for r in sorted(kept, key=lambda x: str(x["published_at"])):
        d = str(r["published_at"])[:10]
        s = "train" if d < validation_start else ("validation" if d < test_start else "test")
        a = str(r["article_id"])
        if art_split.setdefault(a, s) != s:          # one article, one split (no leakage across splits)
            rejected.append({"example_id": r.get("example_id"), "article_id": a, "reasons": ["article_split_leakage"]})
            continue
        splits[s].append({"example_id": r.get("example_id"), "article_id": a, "published_at": r["published_at"],
                          "input": r.get("input"), "target_output": r["target_output"], "label_source": r["label_source"]})
    text_split: dict[str, str] = {}
    for s, rows in splits.items():
        for x in rows:
            h = _sha((x.get("input") or {}).get("article_text"))
            if text_split.setdefault(h, s) != s:
                raise ValueError(f"leakage: the same article text appears in {text_split[h]} and {s}")
    reasons = {}
    for x in rejected:
        for why in x["reasons"]:
            reasons[why.split(":")[0]] = reasons.get(why.split(":")[0], 0) + 1
    manifest = {"component": COMPONENT_H_VERSION, "dataset_name": name,
                "dataset_version": _sha([(x["example_id"], _sha(x["target_output"])) for s in splits.values() for x in s])[:16],
                "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "split_policy": {"validation_start": validation_start, "test_start": test_start, "held_out": held_out or [],
                                 "grouping": "article"},
                "counts": {s: len(v) for s, v in splits.items()}, "eligible_examples": sum(len(v) for v in splits.values()),
                "records_in": len(records), "rejected": len(rejected), "rejection_reasons": reasons,
                "date_ranges": {s: [v[0]["published_at"], v[-1]["published_at"]] if v else None for s, v in splits.items()},
                "accepted_label_sources": sorted(ACCEPTED_SOURCES)}
    return {"manifest": manifest, **splits, "rejected": rejected}


@dataclass
class TrainingConfig:
    base_checkpoint: str                     # local path of the JAIS 7B SFT checkpoint (never downloaded here)
    dataset_dir: str
    output_dir: str
    base_model_version: str = ""
    method: str = "lora"
    lora_r: int = 16
    lora_alpha: int = 32
    lora_dropout: float = 0.05
    learning_rate: float = 1e-4
    epochs: int = 2
    max_seq_len: int = 4096
    batch_size: int = 1
    gradient_accumulation: int = 16
    seed: int = 13
    load_in_4bit: bool = True
    extra: dict = field(default_factory=dict)


def write_dataset(ds: dict, out_dir: str | Path) -> Path:
    """Write train / validation / test JSONL and the manifest (to a data directory outside the repository)."""
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    for s in ("train", "validation", "test"):
        (d / f"{s}.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in ds[s]), encoding="utf-8")
    (d / "rejected.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in ds["rejected"]),
                                      encoding="utf-8")
    (d / "manifest.json").write_text(json.dumps(ds["manifest"], indent=1, ensure_ascii=False), encoding="utf-8")
    return d


def training_prerequisites(config: TrainingConfig) -> list[str]:
    problems = []
    man = Path(config.dataset_dir) / "manifest.json"
    if not man.exists():
        problems.append("no dataset manifest")
    else:
        m = json.loads(man.read_text(encoding="utf-8"))
        if m["counts"]["train"] == 0:
            problems.append("0 eligible training examples (verified labels required)")
        if m["counts"]["validation"] == 0:
            problems.append("0 validation examples")
    if not Path(config.base_checkpoint).exists():
        problems.append(f"base checkpoint not found locally: {config.base_checkpoint}")
    return problems


def run_training(config: TrainingConfig, *, approved_by: str | None, registry: VersionRegistry | None = None,
                 executor: Callable[[TrainingConfig], dict] | None = None) -> dict:
    """Run one fine-tuning job and register the result as a CANDIDATE model version (never stable)."""
    problems = training_prerequisites(config)
    if not approved_by:
        problems.append("no explicit approval (approved_by)")
    if problems:
        raise TrainingBlocked("; ".join(problems))
    result = (executor or lora_sft_executor)(config)
    version = f"{config.base_model_version or 'base'}-h{_sha(asdict(config))[:8]}"
    if registry is not None:
        registry.register(version, parent=config.base_model_version or None,
                          metadata={"training_config": asdict(config), "result": result, "approved_by": approved_by})
    return {"candidate_model_version": version, "result": result, "status": "candidate (validation pending)"}


def lora_sft_executor(config: TrainingConfig) -> dict:  # pragma: no cover - needs GPU + local checkpoint
    """LoRA supervised fine-tuning with transformers + peft from a LOCAL checkpoint (local_files_only)."""
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import (
        AutoModelForCausalLM,
        AutoTokenizer,
        BitsAndBytesConfig,
        DataCollatorForLanguageModeling,
        Trainer,
        TrainingArguments,
    )
    tok = AutoTokenizer.from_pretrained(config.base_checkpoint, local_files_only=True, trust_remote_code=True)
    q = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=torch.bfloat16) if config.load_in_4bit else None
    model = AutoModelForCausalLM.from_pretrained(config.base_checkpoint, local_files_only=True, trust_remote_code=True,
                                                 quantization_config=q, device_map="auto")
    model = get_peft_model(model, LoraConfig(r=config.lora_r, lora_alpha=config.lora_alpha,
                                             lora_dropout=config.lora_dropout, task_type="CAUSAL_LM"))
    tok.pad_token = tok.pad_token or tok.eos_token

    def load(split: str) -> list[dict]:
        rows = [json.loads(x) for x in (Path(config.dataset_dir) / f"{split}.jsonl").read_text(encoding="utf-8").splitlines() if x]
        return [tok((r["input"] or {}).get("prompt", "") + json.dumps(r["target_output"], ensure_ascii=False),
                    truncation=True, max_length=config.max_seq_len) for r in rows]
    args = TrainingArguments(output_dir=config.output_dir, num_train_epochs=config.epochs,
                             learning_rate=config.learning_rate, per_device_train_batch_size=config.batch_size,
                             gradient_accumulation_steps=config.gradient_accumulation, seed=config.seed,
                             save_strategy="epoch", eval_strategy="epoch", logging_steps=10, report_to=[])
    tr = Trainer(model=model, args=args, train_dataset=load("train"), eval_dataset=load("validation"),
                 data_collator=DataCollatorForLanguageModeling(tok, mlm=False))
    out = tr.train()
    model.save_pretrained(config.output_dir)
    return {"train_loss": out.training_loss, "checkpoint_dir": config.output_dir, "eval": tr.evaluate()}


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - thin CLI
    import argparse
    ap = argparse.ArgumentParser(description="Component H: prepare a verified dataset or run LoRA fine-tuning")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--records", required=True, help="JSONL of label records (verified Gold / approved Silver / verified corrections)")
    p.add_argument("--out", required=True)
    p.add_argument("--validation-start", required=True)
    p.add_argument("--test-start", required=True)
    t = sub.add_parser("train")
    t.add_argument("--config", required=True, help="JSON TrainingConfig")
    t.add_argument("--approved-by", required=True)
    t.add_argument("--registry", help="model VersionRegistry JSON")
    a = ap.parse_args(argv)
    from .config import load_config
    if a.cmd == "prepare":
        recs = [json.loads(x) for x in Path(a.records).read_text(encoding="utf-8").splitlines() if x.strip()]
        ds = prepare_dataset(recs, load_config(), validation_start=a.validation_start, test_start=a.test_start)
        write_dataset(ds, a.out)
        print(json.dumps(ds["manifest"], indent=1))
        return 0
    cfg = TrainingConfig(**json.loads(Path(a.config).read_text(encoding="utf-8")))
    try:
        r = run_training(cfg, approved_by=a.approved_by, registry=VersionRegistry("model", a.registry) if a.registry else None)
    except TrainingBlocked as e:
        print(f"BLOCKED: {e}")
        return 2
    print(json.dumps(r, indent=1, default=str))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
