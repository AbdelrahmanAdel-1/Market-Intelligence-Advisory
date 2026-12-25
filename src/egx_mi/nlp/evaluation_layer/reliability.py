"""
Laya output validation and probability-distribution diagnostics (shared by G1, G4, G6 and metrics).

Laya contract: branch feat/laya-sentiment-pipeline, docs/nlp/laya/output_schema.md and
src/egx_mi/nlp/laya/aggregation.py. One record per article:
  sentiment_{positive,negative,neutral}_probability   selected (production) distribution
  predicted_sentiment                                  argmax of the selected distribution
  aggregation_method                                   production: token_count_weighted_mean
  aggregation_results.{equal_weighted_mean, token_count_weighted_mean, majority_vote}
      each: the three probabilities, predicted_sentiment, aggregation_method; majority_vote also
      vote_counts (probabilities = votes / chunk_count; ties broken neutral > negative > positive)
  methods_agree                                        all three methods predict the same class
  chunk_count, model_id, model_version, prompt_version, processing_status ("success")

The three aggregation methods summarise the SAME chunk predictions of ONE model: their agreement is a
stability signal, not independent evidence, and none of these diagnostics is accuracy.

Diagnostics (natural log; p = (p_pos, p_neg, p_neu); 0 * ln 0 = 0):
  max_probability       max_i p_i                                  in [1/3, 1]
  top2_margin           p_(1) - p_(2)                              in [0, 1]
  entropy               H(p) = -sum_i p_i ln p_i                   in [0, ln 3]
  normalized_entropy    H(p) / ln 3                                in [0, 1]
  jensen_shannon        JSD(p, q) = 1/2 KL(p||m) + 1/2 KL(q||m), m = (p+q)/2, divided by ln 2 -> [0, 1]
All are O(1) per record. A missing or invalid distribution gives None, never a made-up value.
"""
from __future__ import annotations

import math
from itertools import combinations
from typing import Any, Optional

CLASSES = ("positive", "negative", "neutral")
PROB_FIELDS = tuple(f"sentiment_{c}_probability" for c in CLASSES)
METHODS = ("equal_weighted_mean", "token_count_weighted_mean", "majority_vote")
PRODUCTION_METHOD = "token_count_weighted_mean"
MAJORITY_TIE_BREAK = ("neutral", "negative", "positive")
LN3, LN2 = math.log(3), math.log(2)


def _num(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def distribution(rec: Any) -> Optional[tuple[float, float, float]]:
    """(p_pos, p_neg, p_neu) if all three are finite numbers in [0, 1], else None."""
    if not isinstance(rec, dict):
        return None
    vals = [rec.get(f) for f in PROB_FIELDS]
    if not all(_num(v) and 0.0 <= float(v) <= 1.0 for v in vals):
        return None
    return tuple(float(v) for v in vals)  # type: ignore[return-value]


def argmax_labels(p, tol: float = 1e-9) -> set[str]:
    """Every class within tol of the maximum (several when tied)."""
    m = max(p)
    return {c for c, v in zip(CLASSES, p) if m - v <= tol}


def max_probability(p) -> Optional[float]:
    return max(p) if p else None


def top2_margin(p) -> Optional[float]:
    if not p:
        return None
    s = sorted(p, reverse=True)
    return s[0] - s[1]


def entropy(p) -> Optional[float]:
    if not p:
        return None
    t = sum(p)
    if t <= 0:
        return None
    return -sum((v / t) * math.log(v / t) for v in p if v > 0)


def normalized_entropy(p) -> Optional[float]:
    h = entropy(p)
    return None if h is None else h / LN3


def jensen_shannon(p, q) -> Optional[float]:
    """Jensen-Shannon divergence in [0, 1] (base-2 scaling). None if either input is missing."""
    if not p or not q:
        return None
    sp, sq = sum(p), sum(q)
    if sp <= 0 or sq <= 0:
        return None
    p = [v / sp for v in p]
    q = [v / sq for v in q]
    m = [(a + b) / 2 for a, b in zip(p, q)]

    def kl(a, b):
        return sum(x * math.log(x / y) for x, y in zip(a, b) if x > 0)
    return max(0.0, (0.5 * kl(p, m) + 0.5 * kl(q, m)) / LN2)


def summarize(p) -> dict:
    return {"max_probability": max_probability(p), "top2_margin": top2_margin(p), "entropy": entropy(p),
            "normalized_entropy": normalized_entropy(p)}


def method_predictions(rec: dict) -> dict[str, Optional[str]]:
    res = rec.get("aggregation_results") if isinstance(rec, dict) else None
    if not isinstance(res, dict):
        return {}
    return {m: (res[m].get("predicted_sentiment") if isinstance(res.get(m), dict) else None)
            for m in METHODS if m in res}


def laya_diagnostics(rec: Any) -> dict:
    """Label-free reliability diagnostics of one Laya record (informational only)."""
    if not isinstance(rec, dict):
        return {"available": False, "reason": "no Laya record"}
    p = distribution(rec)
    out: dict[str, Any] = {"available": p is not None, **summarize(p)}
    out["predicted_sentiment"] = rec.get("predicted_sentiment")
    out["chunk_count"] = rec.get("chunk_count") if isinstance(rec.get("chunk_count"), int) else None
    out["processing_status"] = rec.get("processing_status")
    preds = method_predictions(rec)
    out["method_predictions"] = preds or None
    vals = [v for v in preds.values() if v in CLASSES]
    out["methods_agree_recomputed"] = (len(set(vals)) == 1) if len(vals) == len(METHODS) else None
    out["methods_agree_reported"] = rec.get("methods_agree") if isinstance(rec.get("methods_agree"), bool) else None
    res = rec.get("aggregation_results") if isinstance(rec.get("aggregation_results"), dict) else {}
    dists = {m: distribution(res.get(m)) for m in METHODS}
    js = {f"{a}__{b}": jensen_shannon(dists[a], dists[b]) for a, b in combinations(METHODS, 2)}
    out["jensen_shannon"] = js
    known = [v for v in js.values() if v is not None]
    out["jensen_shannon_max"] = max(known) if known else None
    return out


def validate_laya_record(rec: Any, sum_tol: float = 1e-3, match_tol: float = 1e-6) -> list[tuple[str, str, str]]:
    """Contract check of one Laya record. Returns (code, field, message) tuples; [] = valid.

    sum_tol: |sum(p) - 1| allowed (Laya's own aggregation uses 1e-3).
    match_tol: allowed |difference| between the top-level and the selected method's probabilities.
    """
    if not isinstance(rec, dict):
        return [("laya_not_object", "laya", "Laya record is not an object")]
    out = []
    for f in PROB_FIELDS:
        v = rec.get(f)
        if v is None:
            out.append(("missing_probability", f, f"{f} is missing"))
        elif not (_num(v) and 0.0 <= float(v) <= 1.0):
            out.append(("invalid_probability", f, f"{f}={v!r} is not a finite number in [0, 1]"))
    p = distribution(rec)
    if p is not None and abs(sum(p) - 1.0) > sum_tol:
        out.append(("probabilities_do_not_sum_to_one", "sentiment_*_probability",
                    f"probabilities sum to {sum(p):.6f} (tolerance {sum_tol})"))
    pred = rec.get("predicted_sentiment")
    if pred is None:
        out.append(("missing_required_field", "predicted_sentiment", "predicted_sentiment is missing"))
    elif pred not in CLASSES:
        out.append(("invalid_label", "predicted_sentiment", f"predicted_sentiment={pred!r}"))
    elif p is not None and pred not in argmax_labels(p, 1e-9):
        out.append(("label_probability_mismatch", "predicted_sentiment",
                    f"predicted_sentiment={pred} is not the argmax of the selected probabilities"))
    status = rec.get("processing_status")
    if status is not None and status != "success":
        out.append(("laya_not_successful", "processing_status", f"processing_status={status!r}"))
    cc = rec.get("chunk_count")
    if "chunk_count" in rec and not (isinstance(cc, int) and not isinstance(cc, bool) and cc >= 1):
        out.append(("invalid_chunk_count", "chunk_count", f"chunk_count={cc!r} must be an integer >= 1"))
    res = rec.get("aggregation_results")
    method = rec.get("aggregation_method")
    if res is None:
        return out          # aggregation diagnostics are optional in the contract
    if not isinstance(res, dict):
        return out + [("invalid_aggregation_results", "aggregation_results", "aggregation_results must be an object")]
    for m, r in res.items():
        if m not in METHODS:
            out.append(("unknown_aggregation_method", f"aggregation_results.{m}", f"unknown method {m!r}"))
            continue
        q = distribution(r)
        if q is None:
            out.append(("invalid_aggregation_result", f"aggregation_results.{m}", "probabilities missing or invalid"))
            continue
        if abs(sum(q) - 1.0) > sum_tol:
            out.append(("aggregation_probabilities_do_not_sum_to_one", f"aggregation_results.{m}",
                        f"sum {sum(q):.6f}"))
        mp = r.get("predicted_sentiment")
        if m == "majority_vote":
            vc = r.get("vote_counts")
            if isinstance(vc, dict) and all(isinstance(vc.get(c), int) for c in CLASSES):
                total = sum(vc[c] for c in CLASSES)
                if isinstance(cc, int) and total != cc:
                    out.append(("vote_count_mismatch", "aggregation_results.majority_vote.vote_counts",
                                f"votes sum to {total}, chunk_count is {cc}"))
                if total > 0:
                    if any(abs(vc[c] / total - qv) > match_tol for c, qv in zip(CLASSES, q)):
                        out.append(("vote_share_mismatch", "aggregation_results.majority_vote",
                                    "probabilities are not the vote shares"))
                    top = max(vc[c] for c in CLASSES)
                    winner = next(c for c in MAJORITY_TIE_BREAK if vc[c] == top)
                    if mp != winner:
                        out.append(("majority_vote_label_mismatch", "aggregation_results.majority_vote",
                                    f"predicted {mp!r}, votes {vc} give {winner} "
                                    "(tie-break neutral>negative>positive)"))
            elif mp not in CLASSES or mp not in argmax_labels(q, 1e-9):
                out.append(("aggregation_label_mismatch", f"aggregation_results.{m}", f"predicted {mp!r}"))
        elif mp not in CLASSES or mp not in argmax_labels(q, 1e-9):
            out.append(("aggregation_label_mismatch", f"aggregation_results.{m}",
                        f"predicted {mp!r} is not the argmax of its probabilities"))
    if method is not None:
        if method not in METHODS:
            # v0.7 (G1-25): a selected method outside the known methods is reported as such, not only as missing
            out.append(("unknown_aggregation_method", "aggregation_method",
                        f"aggregation_method={method!r} is not one of {list(METHODS)}"))
        elif method not in res:
            out.append(("selected_method_missing", "aggregation_method",
                        f"aggregation_method={method!r} has no entry in aggregation_results"))
        else:
            q = distribution(res[method])
            if p is not None and q is not None and any(abs(a - b) > match_tol for a, b in zip(p, q)):
                out.append(("selected_method_mismatch", "aggregation_method",
                            f"top-level probabilities differ from aggregation_results.{method}"))
            if pred in CLASSES and isinstance(res[method], dict) and res[method].get("predicted_sentiment") != pred:
                out.append(("selected_method_label_mismatch", "predicted_sentiment",
                            f"top-level {pred} vs aggregation_results.{method} "
                            f"{res[method].get('predicted_sentiment')}"))
    reported = rec.get("methods_agree")
    preds = [r.get("predicted_sentiment") for m, r in res.items() if m in METHODS and isinstance(r, dict)]
    if isinstance(reported, bool) and len(preds) == len(METHODS):
        if reported != (len(set(preds)) == 1):
            out.append(("methods_agree_incorrect", "methods_agree",
                        f"methods_agree={reported} but method predictions are {preds}"))
    return out
