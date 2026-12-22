"""
Run the Evaluation & Guardrail Layer on files produced by NLP Level 1.

    python -m egx_mi.nlp.evaluation_layer.run \
        --articles articles.jsonl --extractions qwen_events.jsonl [--laya final_article_sentiment.jsonl] \
        [--labels human_labels.csv] [--company-master companies.csv] [--aliases aliases.csv] \
        [--decision-cutoff 2026-12-01T14:30:00+02:00] --out reports/run1

Inputs (JSON array or JSON Lines):
  articles     article_id, article_text | title + body, published_at, effective_trade_date,
               collected_at, source, url, content_hash, company_ids (Entity Layer candidates)
  extractions  article_id, output (raw model string or object), model_name, model_version,
               prompt_version, codebook_version, attempt_count, latency_s
  laya         Laya final_article_sentiment.jsonl records (docs/nlp/laya/output_schema.md)

Outputs in --out: evaluation_reports.{json,csv,xlsx}, evaluation_metrics.json,
evaluation_report.md, level2_input.jsonl (decisions that may enter Level 2), audit_log.jsonl.
Reads files only: no database writes.
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
from pathlib import Path
from typing import Optional

from egx_mi.nlp.entity_linking import normalize as normalize_arabic
from egx_mi.nlp.evaluation_layer.adapters import build_packets, index_by_article, read_json_records
from egx_mi.nlp.evaluation_layer.audit import AuditLogger
from egx_mi.nlp.evaluation_layer.config import ConfigError, load_config
from egx_mi.nlp.evaluation_layer.guardrails import parse_timestamp
from egx_mi.nlp.evaluation_layer.metrics import label_based_metrics, label_free_metrics
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.reporting import write_reports

log = logging.getLogger("egx_mi.nlp.evaluation_layer")
VERSION_KEYS = ("model_name", "model_version", "prompt_version", "codebook_version")


def read_csv(path: str | Path) -> list[dict]:
    with Path(path).open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def load_aliases(path: str | Path) -> dict[str, list[str]]:
    """CSV with company_id and alias columns -> {company_id: [normalised aliases]} (same rule as entity_linking)."""
    out: dict[str, list[str]] = {}
    for row in read_csv(path):
        cid, alias = (row.get("company_id") or "").strip(), (row.get("alias") or "").strip()
        if cid and alias:
            n = normalize_arabic(alias)
            if len(n) >= 3:
                out.setdefault(cid, []).append(n)
    return out


def load_labels(path: str | Path) -> list[dict]:
    rows = read_csv(path) if str(path).lower().endswith(".csv") else read_json_records(path)
    for r in rows:
        v = r.get("is_relevant")
        if isinstance(v, str):
            r["is_relevant"] = {"true": True, "1": True, "yes": True, "false": False, "0": False,
                                "no": False}.get(v.strip().lower())
    return rows


def evaluate_files(articles_path, extractions_path, out_dir, laya_path=None, labels_path=None,
                   company_master_path=None, aliases_path=None, decision_cutoff: Optional[str] = None,
                   config_path=None, overrides: Optional[dict] = None) -> dict:
    cfg = load_config(config_path, overrides)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    audit = AuditLogger(out / "audit_log.jsonl", redact_keys=cfg.get("reporting", {}).get("redact_keys") or ())
    articles = read_json_records(articles_path)
    extractions = index_by_article(read_json_records(extractions_path)) if extractions_path else {}
    laya = index_by_article(read_json_records(laya_path)) if laya_path else {}
    ctx = {}
    if company_master_path:
        ctx["company_master"] = {r.get("company_id", "").strip() for r in read_csv(company_master_path)} - {""}
    if aliases_path:
        ctx["company_aliases"] = load_aliases(aliases_path)
    if decision_cutoff:
        cut = parse_timestamp(decision_cutoff, cfg["guardrails"]["G7_temporal_and_duplicates"]["assume_timezone_if_missing"])
        if cut is None:
            raise ValueError(f"--decision-cutoff {decision_cutoff!r} is not ISO-8601")
        ctx["decision_cutoff"] = cut
    packets, latencies, no_event = [], [], 0
    for art in articles:
        aid = str(art.get("article_id")) if isinstance(art, dict) else None
        ext = extractions.get(aid) if aid else None
        versions = {k: ext.get(k) for k in VERSION_KEYS if ext and ext.get(k) is not None}
        if ext and isinstance(ext.get("latency_s"), (int, float)):
            latencies.append(float(ext["latency_s"]))
        attempt = ext.get("attempt_count", 0) if ext else 0
        attempt = attempt if isinstance(attempt, int) and not isinstance(attempt, bool) and attempt >= 0 else 0
        ps = build_packets(art, ext.get("output") if ext else None, laya.get(aid) if aid else None, versions,
                           attempt, has_llm_output=bool(extractions_path))
        if not ps:
            no_event += 1
        packets.extend(ps)
    reports = evaluate_packets(packets, cfg, ctx, audit)
    labels = load_labels(labels_path) if labels_path else None
    metrics = {"label_free": label_free_metrics(reports, len(articles), latencies),
               "label_based": label_based_metrics(reports, labels)}
    metrics["label_free"]["articles_without_packets"] = no_event
    run_meta = {"run_id": audit.run_id, "config_version": cfg["config_version"], "config_hash": cfg["_config_hash"],
                "schema_profile": cfg["active_schema_profile"], "inputs": {
                    "articles": str(articles_path), "extractions": str(extractions_path), "laya": str(laya_path),
                    "labels": str(labels_path)}}
    with (out / "level2_input.jsonl").open("w", encoding="utf-8") as fh:
        for r in reports:
            if r.enters_level2:
                fh.write(json.dumps({"packet_id": r.packet_id, "article_id": r.article_id, "company_id": r.company_id,
                                     "decision": r.decision.value, "vector_9d": r.vector_9d, "evidence": r.evidence,
                                     "versions": r.versions}, ensure_ascii=False, default=str) + "\n")
    rep = write_reports(reports, metrics, out, cfg.get("reporting", {}).get("formats") or ("json", "csv", "md"),
                        run_meta)
    audit.log("reports_written", **rep)
    return {"reports": reports, "metrics": metrics, "written": rep, "run_meta": run_meta}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--articles", required=True)
    ap.add_argument("--extractions")
    ap.add_argument("--laya")
    ap.add_argument("--labels")
    ap.add_argument("--company-master")
    ap.add_argument("--aliases")
    ap.add_argument("--decision-cutoff")
    ap.add_argument("--config")
    ap.add_argument("--profile", help="override active_schema_profile")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        res = evaluate_files(a.articles, a.extractions, a.out, a.laya, a.labels, a.company_master, a.aliases,
                             a.decision_cutoff, a.config, {"active_schema_profile": a.profile} if a.profile else None)
    except (ConfigError, ValueError, OSError) as exc:
        log.error("%s", exc)
        return 2
    lf = res["metrics"]["label_free"]
    print(json.dumps({"decisions": lf["decisions"], "written": res["written"]}, ensure_ascii=False, indent=2))
    return 1 if res["written"]["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
