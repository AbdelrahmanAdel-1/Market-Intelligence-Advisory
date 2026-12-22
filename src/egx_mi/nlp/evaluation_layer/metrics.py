"""
Evaluation metrics. Formulas: docs/nlp/evaluation_layer/README.md ("Metrics") and the docstrings below.

Label-free metrics describe what the guardrails saw. They are NOT accuracy: a PASS means the
prediction met every mandatory check, not that it is right. Label-based metrics need human
labels in the shape of the `human_labels` table (article_id, company_id, is_relevant, label
[, event_type]); without labels they are reported as null with the reason. Model agreement
(Laya vs Qwen) is never reported as accuracy.

Every ratio returns None when its denominator is 0.
"""
from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict
from typing import Iterable, Optional

from egx_mi.nlp.evaluation_layer.contracts import GuardrailEvaluationReport

LABELS = ("positive", "negative", "neutral")
NOT_APPLICABLE_FEEDBACK = "Feedback Layer (Loop 1/Loop 2) is out of scope: no corrections are made"


def ratio(num: float, den: float) -> Optional[float]:
    return None if not den else num / den


def _status(rep: GuardrailEvaluationReport, g: str) -> Optional[str]:
    for r in rep.results:
        if r.guardrail == g:
            return r.status.value if hasattr(r.status, "value") else r.status
    return None


def label_free_metrics(reports: list[GuardrailEvaluationReport], n_input_articles: Optional[int] = None,
                       latencies_s: Optional[Iterable[float]] = None) -> dict:
    n = len(reports)
    dec = Counter(r.decision.value for r in reports)
    evaluated_statuses = ("pass", "fail", "flag")
    per_g = {}
    for g in ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8"):
        c = Counter(_status(r, g) for r in reports)
        ev = sum(c[s] for s in evaluated_statuses)
        per_g[g] = {"counts": dict(c), "evaluated": ev, "failure_rate": ratio(c["fail"], ev),
                    "flag_rate": ratio(c["flag"], ev)}
    errs = Counter(e.code for r in reports for e in r.errors)
    classes = Counter(e.error_class for r in reports for e in r.errors)
    flags = Counter(f for r in reports for f in r.conflict_flags)
    articles = {str(r.article_id) for r in reports}
    articles_pass = {str(r.article_id) for r in reports if r.decision.value == "PASS"}
    g1 = per_g["G1"]
    g3c, g4c = per_g["G3"]["counts"], per_g["G4"]["counts"]
    fin_viol = sum(1 for r in reports for e in r.errors if e.code == "financial_direction_contradiction")
    opposite = sum(1 for r in reports if "laya_qwen_opposite_direction" in r.conflict_flags)
    confs = [r.raw_confidence for r in reports if r.raw_confidence is not None]
    lat = [x for x in (latencies_s or []) if isinstance(x, (int, float)) and math.isfinite(x)]
    den_articles = n_input_articles if n_input_articles is not None else len(articles)
    return {
        "n_packets": n,
        "n_articles_with_packets": len(articles),
        "n_input_articles": n_input_articles,
        "decisions": {k: dec.get(k, 0) for k in ("PASS", "REVIEW", "REJECT")},
        "pass_rate": ratio(dec["PASS"], n),
        "review_rate": ratio(dec["REVIEW"], n),
        "reject_rate": ratio(dec["REJECT"], n),
        "reject_reason_types": dict(Counter(r.reason_type for r in reports if r.decision.value == "REJECT")),
        "output_validity_rate": ratio(g1["counts"].get("pass", 0) + g1["counts"].get("flag", 0), g1["evaluated"]),
        "article_coverage": ratio(len(articles_pass), den_articles),
        "evidence_grounding_rate": ratio(g3c.get("pass", 0) + g3c.get("flag", 0), per_g["G3"]["evaluated"]),
        "financial_logic_violation_rate": ratio(fin_viol, per_g["G5"]["evaluated"]),
        "laya_qwen_direction_agreement_rate": ratio(g4c.get("pass", 0), per_g["G4"]["evaluated"]),
        "laya_qwen_opposite_direction_rate": ratio(opposite, per_g["G4"]["evaluated"]),
        "level2_records": sum(r.enters_level2 for r in reports),
        "per_guardrail": per_g,
        "error_codes": dict(errs.most_common()),
        "error_classes": dict(sorted(classes.items())),
        "flags": dict(flags.most_common()),
        "confidence": ({"n": len(confs), "mean": statistics.fmean(confs), "median": statistics.median(confs),
                        "min": min(confs), "max": max(confs)} if confs else None),
        "latency_seconds": ({"n": len(lat), "mean": statistics.fmean(lat), "median": statistics.median(lat),
                             "max": max(lat)} if lat else None),
        "correction_success_rate": None,
        "overcorrection_rate": None,
        "feedback_metrics_note": NOT_APPLICABLE_FEEDBACK,
        "note": "Label-free: describes guardrail outcomes, not verified accuracy.",
    }


def classification_report(y_true: list[str], y_pred: list[str], labels=LABELS) -> dict:
    """Accuracy, per-class precision/recall/F1 and macro-F1 over the given labels."""
    n = len(y_true)
    per = {}
    for c in labels:
        tp = sum(t == c and p == c for t, p in zip(y_true, y_pred))
        fp = sum(t != c and p == c for t, p in zip(y_true, y_pred))
        fn = sum(t == c and p != c for t, p in zip(y_true, y_pred))
        # precision of a class never predicted = 0 (zero_division=0); recall undefined without support
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = ratio(tp, tp + fn)
        f1 = None if rec is None else (0.0 if prec + rec == 0 else 2 * prec * rec / (prec + rec))
        per[c] = {"precision": prec, "recall": rec, "f1": f1, "support": tp + fn}
    f1s = [v["f1"] for v in per.values() if v["support"] > 0 and v["f1"] is not None]
    return {"n": n, "accuracy": ratio(sum(t == p for t, p in zip(y_true, y_pred)), n),
            "macro_f1": (sum(f1s) / len(f1s)) if f1s else None, "per_class": per}


def expected_calibration_error(conf: list[float], correct: list[bool], n_bins: int = 10) -> Optional[float]:
    """ECE = sum_b (|B_b| / N) * |acc(B_b) - mean_conf(B_b)|, equal-width bins on [0, 1]."""
    if not conf:
        return None
    bins = defaultdict(list)
    for c, ok in zip(conf, correct):
        bins[min(int(c * n_bins), n_bins - 1)].append((c, ok))
    n = len(conf)
    return sum(len(b) / n * abs(sum(ok for _, ok in b) / len(b) - sum(c for c, _ in b) / len(b))
               for b in bins.values())


def label_based_metrics(reports: list[GuardrailEvaluationReport], labels: Optional[list[dict]]) -> dict:
    if not labels:
        return {"available": False, "reason": "no human labels supplied; nothing is computed or estimated"}
    by_pair = {}
    for lab in labels:
        key = (str(lab.get("article_id")), str(lab.get("company_id")))
        by_pair.setdefault(key, lab)        # first labeller wins; agreement is a separate study
    out = {"available": True, "n_label_rows": len(labels)}
    for scope, subset in (("all_packets", reports), ("pass_only", [r for r in reports if r.decision.value == "PASS"])):
        matched = [(r, by_pair[(str(r.article_id), str(r.company_id))]) for r in subset
                   if r.company_id is not None and (str(r.article_id), str(r.company_id)) in by_pair]
        rel = [lab.get("is_relevant") for _, lab in matched if isinstance(lab.get("is_relevant"), bool)]
        pol = [(r, lab["label"], (r.vector_9d or {}).get("D1_sentiment_polarity")) for r, lab in matched
               if lab.get("is_relevant") is True and lab.get("label") in LABELS
               and (r.vector_9d or {}).get("D1_sentiment_polarity") in LABELS]
        pol_pairs = [(t, p) for _, t, p in pol]
        ev_pairs = [(lab["event_type"], (r.vector_9d or {}).get("D3_event_type")) for r, lab in matched
                    if lab.get("event_type")]
        confs = [(r.raw_confidence, t == p) for r, t, p in pol if r.raw_confidence is not None]
        out[scope] = {
            "n_matched_packets": len(matched),
            "company_identification_precision": ratio(sum(rel), len(rel)),
            "sentiment": classification_report([t for t, _ in pol_pairs], [p for _, p in pol_pairs]) if pol_pairs else None,
            "event_type_accuracy": ratio(sum(t == p for t, p in ev_pairs), len(ev_pairs)),
            "confidence_ece": expected_calibration_error([c for c, _ in confs], [ok for _, ok in confs]),
        }
    return out
