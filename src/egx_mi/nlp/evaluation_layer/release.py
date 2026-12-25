"""Independent validation and release policy shared by Component G (prompt / system) and Component H (fine-tuning).

A candidate (prompt version or model version) is compared with the current stable version on independent,
temporally separated evaluation data. Guardrail metrics describe output quality, not prediction accuracy: a lower
error count alone never releases a candidate. Without independent data (and, by default, verified labels) the decision
is ``pending`` and the stable version is kept. Release changes only which version future NLP Level 1 runs use; it
never rewrites completed historical evaluations.
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import taxonomy as tx

RELEASE_VERSION = "release-policy-v1.0.0"
STATUSES = ("stable", "candidate", "validated", "rejected", "retired", "rolled_back")
LOWER_IS_BETTER = ("model_error_rate", "entity_attribution_error_rate", "evidence_failure_rate", "regression_rate",
                   "overcorrection_rate")
HIGHER_IS_BETTER = ("output_validity_rate", "macro_f1")
EVIDENCE_CODES = {c for c, e in tx.CATALOGUE.items() if e["category"] == "E3" and c.startswith(("missing_evidence",
                                                                                                  "evidence_"))}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ReleaseRefused(ValueError):
    """A version change that the release policy does not allow."""


class VersionRegistry:
    """Versions of one artifact kind (``prompt`` or ``model``) with one stable pointer and a full history.
    Persistent when a path is given (JSON). Nothing is deleted; rollback restores the previous stable version."""

    def __init__(self, kind: str, path: str | Path | None = None):
        self.kind, self.path = kind, Path(path) if path else None
        self.data: dict[str, Any] = {"kind": kind, "stable": None, "versions": {}, "history": []}
        if self.path and self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self) -> None:
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, indent=1, ensure_ascii=False, default=str), encoding="utf-8")

    def _log(self, action: str, version: str | None, **kw: Any) -> None:
        self.data["history"].append({"ts": _now(), "action": action, "version": version, **kw})

    def register(self, version: str, *, parent: str | None = None, status: str = "candidate",
                 metadata: dict | None = None) -> dict:
        if version in self.data["versions"]:
            raise ReleaseRefused(f"{self.kind} version {version!r} already registered")
        if status not in ("stable", "candidate"):
            raise ReleaseRefused("a version is registered as stable (baseline) or candidate")
        if status == "stable" and self.data["stable"] is not None:
            raise ReleaseRefused("a stable version exists: candidates reach stable only through a release decision")
        self.data["versions"][version] = {"version": version, "parent": parent, "status": status,
                                          "registered_at": _now(), "metadata": metadata or {}, "decisions": []}
        if status == "stable":
            self.data["stable"] = version
        self._log("register", version, status=status)
        self._save()
        return self.data["versions"][version]

    def get(self, version: str) -> dict:
        return self.data["versions"][version]

    @property
    def stable(self) -> str | None:
        return self.data["stable"]

    def record_decision(self, version: str, decision: dict) -> None:
        v = self.get(version)
        v["decisions"].append(decision)
        if decision["decision"] == "reject":
            v["status"] = "rejected"
        elif decision["decision"] == "release":
            v["status"] = "validated"
        self._log("decision", version, decision=decision["decision"])
        self._save()

    def promote(self, version: str) -> None:
        v = self.get(version)
        if v["status"] != "validated" or not v["decisions"] or v["decisions"][-1]["decision"] != "release":
            raise ReleaseRefused(f"{version!r} has no release decision: the stable version is kept")
        prev = self.data["stable"]
        if prev:
            self.data["versions"][prev]["status"] = "retired"
        v["status"], self.data["stable"] = "stable", version
        self._log("promote", version, previous_stable=prev)
        self._save()

    def rollback(self) -> str:
        """Restore the stable version that preceded the current one."""
        promos = [h for h in self.data["history"] if h["action"] == "promote" and h["version"] == self.stable]
        if not promos or not promos[-1].get("previous_stable"):
            raise ReleaseRefused("no previous stable version to roll back to")
        cur, prev = self.stable, promos[-1]["previous_stable"]
        self.data["versions"][cur]["status"] = "rolled_back"
        self.data["versions"][prev]["status"] = "stable"
        self.data["stable"] = prev
        self._log("rollback", prev, rolled_back=cur)
        self._save()
        return prev


def _codes(report: dict) -> list[str]:
    return [e.get("code") for e in report.get("errors") or []]


def compute_metrics(reports: list[dict] | None = None, *, outcomes: list[dict] | None = None,
                    comparisons: list[dict] | None = None, labels: dict | None = None,
                    latency_s: list[float] | None = None, cost: list[float] | None = None) -> dict:
    """Output-quality metrics of one version on one evaluation set. ``labels`` (unit packet key -> verified polarity)
    are required for macro-F1; without them accuracy is not measured. Financial-logic violations are not reported
    because G5 is disabled."""
    reports = reports or []
    n = len(reports)
    m: dict[str, Any] = {"units": n, "articles": len({str(r.get("article_id")) for r in reports})}
    if n:
        model_err = [r for r in reports if any(tx.lookup(c)["category"] == "E1" and
                                               tx.lookup(c)["default_route"] == tx.LOOP1 for c in _codes(r))]
        m["output_validity_rate"] = 1 - len(model_err) / n
        m["model_error_rate"] = len(model_err) / n
        m["entity_attribution_error_rate"] = sum(any(tx.lookup(c)["category"] == "E2" for c in _codes(r))
                                                 for r in reports) / n
        m["evidence_failure_rate"] = sum(any(c in EVIDENCE_CODES for c in _codes(r)) for r in reports) / n
        m["guardrail_pass_rate"] = sum(r.get("decision") == "PASS" for r in reports) / n
        m["error_category_frequency"] = dict(Counter(tx.lookup(c)["category"] for r in reports for c in _codes(r)))
        m["coverage"] = sum(r.get("record_kind") == "event_company" for r in reports) / n
    if outcomes:
        tried = [o for o in outcomes if o.get("attempts_used")]
        m["correction_success_rate"] = (sum(o.get("stop_reason") == "passed" for o in tried) / len(tried)) if tried \
            else None
    if comparisons:
        m["regression_rate"] = sum(c.get("outcome") == "regression" for c in comparisons) / len(comparisons)
        m["overcorrection_rate"] = sum(bool(c.get("unrelated_fields_modified") or
                                            c.get("previously_passing_units_lost")) for c in comparisons) / len(comparisons)
    if labels:
        m["macro_f1"], m["labelled_units"] = _macro_f1(reports, labels)
    if latency_s:
        m["mean_latency_s"] = sum(latency_s) / len(latency_s)
    if cost:
        m["mean_cost"] = sum(cost) / len(cost)
    return m


def _macro_f1(reports: list[dict], labels: dict) -> tuple[float | None, int]:
    pairs = []
    for r in reports:
        k = r.get("packet_id", "").rsplit("|a", 1)[0]
        if k in labels and r.get("decision") == "PASS":
            pol = (r.get("level2_record") or {}).get("sentiment_polarity") or r.get("sentiment_polarity")
            pairs.append((labels[k], pol))
    if not pairs:
        return None, 0
    f1s = []
    for c in sorted({y for y, _ in pairs}):
        tp = sum(y == c and p == c for y, p in pairs)
        fp = sum(y != c and p == c for y, p in pairs)
        fn = sum(y == c and p != c for y, p in pairs)
        f1s.append(2 * tp / (2 * tp + fp + fn) if tp else 0.0)
    return sum(f1s) / len(f1s), len(pairs)


def check_validation_set(validation_articles: list[dict], *, reference_cutoff: str | None,
                         excluded_article_ids: set[str] | None = None, min_articles: int = 50) -> dict:
    """Independent and temporally separated: every validation article is published after ``reference_cutoff``
    (the last article used to find the pattern or to train), none was used for the pattern / training, and the set
    is large enough."""
    ids = [str(a.get("article_id")) for a in validation_articles]
    overlap = sorted(set(ids) & {str(x) for x in excluded_article_ids or ()})
    early = [str(a.get("article_id")) for a in validation_articles
             if reference_cutoff is None or not a.get("published_at") or str(a["published_at"]) <= reference_cutoff]
    problems = []
    if len(ids) < min_articles:
        problems.append(f"{len(ids)} validation articles < required {min_articles}")
    if overlap:
        problems.append(f"{len(overlap)} validation articles were used for the pattern or for training")
    if reference_cutoff is None:
        problems.append("no reference cutoff: temporal separation cannot be shown")
    elif early:
        problems.append(f"{len(early)} validation articles are not published after {reference_cutoff}")
    return {"articles": len(ids), "independent": not overlap, "temporally_separated": reference_cutoff is not None
            and not early, "size_ok": len(ids) >= min_articles, "problems": problems, "valid": not problems}


def decide_release(baseline: dict, candidate: dict, validation: dict, policy: dict | None = None, *,
                   target_metrics: tuple[str, ...] = (), evaluation_kind: str = "genuine") -> dict:
    """release / reject / pending. Release requires: genuine evaluation, a valid independent validation set,
    verified-label evidence (macro-F1, unless the policy explicitly waives it), strict improvement of the targeted
    metrics, no macro-F1 drop and no regression beyond tolerance."""
    p = {"max_regression": 0.0, "require_verified_labels": True, **(policy or {})}
    base = {"policy": RELEASE_VERSION, "evaluation_kind": evaluation_kind, "decided_at": _now(),
            "baseline": baseline, "candidate": candidate, "validation": validation}
    reasons = []
    if evaluation_kind != "genuine":
        reasons.append(f"{evaluation_kind} evaluation: improvement of the real model is not demonstrated")
    if not validation.get("valid"):
        reasons += validation.get("problems") or ["no valid independent validation set"]
    if p["require_verified_labels"] and candidate.get("macro_f1") is None:
        reasons.append("no verified labels: guardrail metrics alone cannot justify a release")
    if reasons:
        return {**base, "decision": "pending", "reasons": reasons}
    regress = []
    for k in LOWER_IS_BETTER:
        if baseline.get(k) is not None and candidate.get(k) is not None and candidate[k] - baseline[k] > p["max_regression"]:
            regress.append(f"{k} rose {baseline[k]:.4f} -> {candidate[k]:.4f}")
    for k in HIGHER_IS_BETTER:
        if baseline.get(k) is not None and candidate.get(k) is not None and baseline[k] - candidate[k] > p["max_regression"]:
            regress.append(f"{k} fell {baseline[k]:.4f} -> {candidate[k]:.4f}")
    if regress:
        return {**base, "decision": "reject", "reasons": regress}
    targets = target_metrics or ("macro_f1",)
    improved = []
    for k in targets:
        b, c = baseline.get(k), candidate.get(k)
        if b is None or c is None:
            continue
        if (k in LOWER_IS_BETTER and c < b) or (k not in LOWER_IS_BETTER and c > b):
            improved.append(k)
    if not improved:
        return {**base, "decision": "reject", "reasons": [f"no improvement on {list(targets)}"]}
    return {**base, "decision": "release", "reasons": [f"improved: {improved}; no regression"]}
