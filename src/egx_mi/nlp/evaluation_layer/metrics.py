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
from egx_mi.nlp.evaluation_layer.taxonomy import is_compatibility_flag

LABELS = ("positive", "negative", "neutral")
NOT_APPLICABLE_FEEDBACK = "Feedback Layer (Loop 1/Loop 2) is out of scope: no corrections are made"


def ratio(num: float, den: float) -> Optional[float]:
    return None if not den else num / den


def _status(rep: GuardrailEvaluationReport, g: str) -> Optional[str]:
    for r in rep.results:
        if r.guardrail == g:
            return r.status.value if hasattr(r.status, "value") else r.status
    return None


PARSE_CODES = ("invalid_model_json", "model_output_not_object", "missing_events", "events_not_list")
INTEGRATION_CODES = ("article_id_mismatch", "missing_article_id", "invalid_input_json", "unsupported_news_scope")
TEMPORAL_CODES = ("invalid_published_at", "published_in_future", "after_decision_cutoff", "effective_date_lookahead",
                  "date_only_same_day_lookahead", "effective_date_not_a_session", "missing_effective_trade_date",
                  "invalid_effective_trade_date")
DUPLICATE_SIGNALS = ("duplicate_article", "duplicate_article_content_conflict", "duplicate_packet",
                     "duplicate_event", "duplicate_company_record", "conflicting_company_records",
                     "same_story_other_article")
STATUSES = ("pass", "flag", "fail", "not_evaluated", "not_applicable", "disabled", "logged")


def _summary(xs):
    xs = [x for x in xs if isinstance(x, (int, float)) and math.isfinite(x)]
    if not xs:
        return None
    return {"n": len(xs), "mean": statistics.fmean(xs), "median": statistics.median(xs), "min": min(xs), "max": max(xs)}


def _guardrail_counts(reports, g):
    c = Counter(_status(r, g) for r in reports)
    evaluated = c["pass"] + c["fail"] + c["flag"] + c["logged"]       # G8 "logged" = executed
    return {"counts": {k: c.get(k, 0) for k in STATUSES if c.get(k)},
            "eligible": len(reports) - c["not_applicable"] - c["disabled"],
            "evaluated": evaluated, "passed": c["pass"] + c["flag"] + c["logged"], "failed": c["fail"],
            "not_applicable": c["not_applicable"], "not_evaluated": c["not_evaluated"], "disabled": c["disabled"],
            "failure_rate": ratio(c["fail"], evaluated), "flag_rate": ratio(c["flag"], evaluated)}


def _subcheck(reports, name):
    """Counts of one G2 sub-check (details.checks[name]); the overall G2 status mixes several checks."""
    c = Counter()
    for r in reports:
        v = str((_details(r, "G2").get("checks") or {}).get(name, "absent"))
        c["pass" if v.startswith("pass") else "fail" if v == "fail" else
          "not_applicable" if v == "not_applicable" else "absent" if v == "absent" else "not_evaluated"] += 1
    ev = c["pass"] + c["fail"]
    return {"eligible": len(reports) - c["not_applicable"] - c["absent"], "evaluated": ev, "passed": c["pass"],
            "failed": c["fail"], "not_evaluated": c["not_evaluated"], "rate": ratio(c["pass"], ev)}


def _g4_subchecks(reports) -> dict:
    """G4 sub-checks counted on their own: not_applicable / not_evaluated are never counted as agreement."""
    out = {}
    for name in ("cross_model_agreement", "laya_aggregation_agreement"):
        c = Counter(str((_details(r, "G4").get("subchecks") or {}).get(name, "absent")).split(":")[0]
                    for r in reports)
        ev = c["pass"] + c["flag"]
        out[name] = {"executed": ev, "pass": c["pass"], "flag": c["flag"], "not_applicable": c["not_applicable"],
                     "not_evaluated": c["not_evaluated"], "absent": c["absent"],
                     "agreement_rate": ratio(c["pass"], ev)}
    return out


def _details(rep, g):
    for r in rep.results:
        if r.guardrail == g:
            return r.details or {}
    return {}


def _provenance(rep) -> str:
    """real | the provenance kind of a simulated / transformed input (input_provenance.kind)."""
    prov = (rep.versions or {}).get("input_provenance")
    return str(prov.get("kind")) if isinstance(prov, dict) and prov.get("kind") else "real"


def _by(reports, key):
    out = defaultdict(Counter)
    for r in reports:
        out[str(key(r))][r.decision.value] += 1
    return {k: dict(v) for k, v in sorted(out.items())}


def label_free_metrics(reports: list[GuardrailEvaluationReport], n_input_articles: Optional[int] = None,
                       latencies_s: Optional[Iterable[float]] = None) -> dict:
    """Label-free diagnostics with explicit denominators. Not-applicable, not-evaluated and disabled checks
    are reported separately and never counted as passed. Nothing here is accuracy."""
    n = len(reports)
    dec = Counter(r.decision.value for r in reports)
    per_g = {g: _guardrail_counts(reports, g) for g in ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8")}
    errs = Counter(e.code for r in reports for e in r.errors)
    classes = Counter(e.error_class for r in reports for e in r.errors)
    flags = Counter(f for r in reports for f in r.conflict_flags if not is_compatibility_flag(f))
    compat = Counter(f for r in reports for f in r.conflict_flags if is_compatibility_flag(f))
    releases = {str(r.article_id): r.article_release for r in reversed(reports) if r.article_release}
    by_article = defaultdict(list)
    for r in reports:
        by_article[str(r.article_id)].append(r)
    den_articles = n_input_articles if n_input_articles is not None else len(by_article)
    codes_of = {a: {e.code for r in rs for e in r.errors} for a, rs in by_article.items()}
    llm_articles = [a for a, rs in by_article.items() if any(r.record_kind != "article_sentiment" for r in rs)
                    or any(c in PARSE_CODES + ("model_output_truncated", "missing_model_output") for c in codes_of[a])]
    events = defaultdict(list)
    for r in reports:
        if r.event_index is not None:
            events[(str(r.article_id), r.event_index)].append(r)
    company = [r for r in reports if r.record_kind == "event_company"]
    res_attempts = [r for r in company if _details(r, "G2").get("company_resolution")]
    resolved = [r for r in res_attempts if _details(r, "G2")["company_resolution"].get("status") == "resolved"]
    g2 = _guardrail_counts(company, "G2")
    levels = Counter(_details(r, "G3").get("match_level") for r in reports if _status(r, "G3") in
                     ("pass", "flag", "fail"))
    g3 = per_g["G3"]
    comparisons = Counter((_details(r, "G4").get("llm_laya_comparison") or "n/a").split(":")[0] for r in company)
    comparable = comparisons["agree"] + comparisons["opposite"] + comparisons["neutral_vs_directional"]
    laya_by_article = {}
    for a, rs in by_article.items():
        d = next((_details(r, "G4").get("laya") for r in rs if _details(r, "G4").get("laya")), None)
        if d and d.get("available"):
            laya_by_article[a] = d
    agree = [d["methods_agree_recomputed"] for d in laya_by_article.values() if d.get("methods_agree_recomputed")
             is not None]
    temporal = sum(1 for r in reports for e in r.errors if e.code in TEMPORAL_CODES)
    dup = Counter(c for r in reports for c in [e.code for e in r.errors] + r.conflict_flags if c in DUPLICATE_SIGNALS)
    confs = [r.raw_confidence for r in reports if r.raw_confidence is not None]
    # v0.8: confidence is article-level; one value per article (event units of an article share it)
    art_conf = {str(r.article_id): r.raw_confidence for r in reports if r.raw_confidence is not None}
    conf_src = Counter(r.confidence_source or "none" for r in reports if r.record_kind != "article_sentiment")
    t_status = Counter((r.intensity_transform or {}).get("status") for r in reports if r.intensity_transform)
    lat = [x for x in (latencies_s or []) if isinstance(x, (int, float)) and math.isfinite(x)]
    passed = lambda rs: [r for r in rs if r.decision.value == "PASS"]  # noqa: E731
    return {
        "n_packets": n,
        "n_input_articles": n_input_articles,
        "n_articles_with_packets": len(by_article),
        "n_events": len(events),
        "n_event_company_units": len(company),
        "n_article_level_units": sum(1 for r in reports if r.record_kind == "article_sentiment"),
        "packets_by_kind": dict(Counter(r.record_kind for r in reports)),
        "units_by_input_provenance": dict(Counter(_provenance(r) for r in reports)),
        "out_of_scope_units": sum(1 for r in reports if any(e.code == "unsupported_news_scope" for e in r.errors)),
        "decisions": {k: dec.get(k, 0) for k in ("PASS", "REVIEW", "REJECT")},
        "pass_rate": ratio(dec["PASS"], n), "review_rate": ratio(dec["REVIEW"], n),
        "reject_rate": ratio(dec["REJECT"], n),
        "reject_reason_types": dict(Counter(r.reason_type for r in reports if r.decision.value == "REJECT")),
        "review_reason_types": dict(Counter(r.reason_type for r in reports if r.decision.value == "REVIEW")),
        "llm_outputs": {
            "articles_with_llm_output": len(llm_articles),
            "json_parse_success_rate": ratio(sum(1 for a in llm_articles if not codes_of[a] & set(PARSE_CODES)),
                                             len(llm_articles)),
            "truncation_rate": ratio(sum(1 for a in llm_articles if "model_output_truncated" in codes_of[a]),
                                     len(llm_articles)),
        },
        "schema_validity_rate": ratio(per_g["G1"]["passed"], per_g["G1"]["evaluated"]),
        "record_integration_success_rate": ratio(sum(1 for a in by_article if not codes_of[a] & set(INTEGRATION_CODES)),
                                                 len(by_article)),
        "company_id_resolution": {"attempted": len(res_attempts), "resolved": len(resolved),
                                         "rate": ratio(len(resolved), len(res_attempts))},
        "company_target_validation": {**{k: g2[k] for k in ("eligible", "evaluated", "passed", "failed",
                                                            "not_evaluated")},
                                      "rate": ratio(g2["passed"], g2["evaluated"]),
                                     "note": "overall G2 company path: ID format + resolution + candidates + master + "
                                             "entity mention"},
        "entity_grounding": {name: _subcheck(company, name) for name in
                             ("company_id_format", "company_resolution", "historical_alias_resolution",
                              "company_master", "entity_layer_candidates", "entity_mention")},
        "evidence_grounding": {"evaluated": g3["evaluated"], "not_evaluated": g3["not_evaluated"],
                               "levels": dict(levels), "grounding_rate": ratio(g3["passed"], g3["evaluated"]),
                               "exact_match_rate": ratio(levels.get("exact", 0), g3["evaluated"]),
                               "normalized_match_rate": ratio(levels.get("normalized", 0), g3["evaluated"])},
        "llm_laya_agreement": {"comparable": comparable, "agree": comparisons["agree"],
                               "opposite": comparisons["opposite"],
                               "neutral_vs_directional": comparisons["neutral_vs_directional"],
                               "agreement_rate": ratio(comparisons["agree"], comparable),
                               "not_comparable_or_not_evaluated": sum(v for k, v in comparisons.items()
                                                                      if k not in ("agree", "opposite",
                                                                                   "neutral_vs_directional")),
                               "note": "model agreement, not accuracy"},
        "laya_diagnostics": {"articles": len(laya_by_article),
                             "aggregation_agreement_rate": ratio(sum(agree), len(agree)),
                             "max_probability": _summary(d.get("max_probability") for d in laya_by_article.values()),
                             "top2_margin": _summary(d.get("top2_margin") for d in laya_by_article.values()),
                             "normalized_entropy": _summary(d.get("normalized_entropy")
                                                            for d in laya_by_article.values()),
                             "jensen_shannon_max": _summary(d.get("jensen_shannon_max")
                                                            for d in laya_by_article.values()),
                             "note": "stability of three aggregations of one model; not independent evidence"},
        "g4_subchecks": _g4_subchecks(reports),
        "temporal_classification": dict(Counter(str(_details(r, "G7").get("temporal_classification"))
                                                for r in reports)),
        "temporal_violation_rate": ratio(temporal, per_g["G7"]["evaluated"]),
        "duplicate_signals": dict(dup),
        "coverage": {
            "article_coverage": ratio(len({str(r.article_id) for r in passed(reports)}), den_articles),
            "event_coverage": ratio(sum(1 for rs in events.values() if passed(rs)), len(events)),
            "company_event_coverage": ratio(len(passed(company)), len(company)),
        },
        "level2_records": sum(r.enters_level2 for r in reports),
        "finding_types": dict(Counter(e.finding_type for r in reports for e in r.errors)),
        "article_release": {
            "article_decisions": dict(Counter(v["article_decision"] for v in releases.values())),
            "level2_status": dict(Counter(v["level2_status"] for v in releases.values())),
            "held_pass_units": sum(r.decision.value == "PASS" and not r.enters_level2 for r in reports),
            "generation_states": dict(Counter(str(v["generation_state"]) for v in releases.values())),
            "articles_missing_metadata": dict(Counter(f for v in releases.values() for f in v["missing_metadata"]))},
        "per_guardrail": per_g,
        "g5_financial_logic": {"status": "disabled (deferred)", "executed": 0,
                               "note": "financial semantic correctness is not verified; no contradiction or "
                                       "ambiguity rates are computed"},
        "g6_calibration": "deferred (P08): raw, uncalibrated confidence; provisional threshold",
        "breakdowns": {
            "by_record_kind": _by(reports, lambda r: r.record_kind),
            "by_event_type": _by([r for r in reports if r.event], lambda r: r.event.get("event_type")),
            "by_event_status": _by([r for r in reports if r.event], lambda r: r.event.get("event_status")),
            "by_time_horizon": _by([r for r in reports if r.event], lambda r: r.event.get("time_horizon")),
            "by_company": _by(reports, lambda r: r.canonical_company_id or r.company_id),
            "by_input_provenance": _by(reports, _provenance),
            "by_temporal_classification": _by(reports, lambda r: _details(r, "G7").get("temporal_classification")),
            "by_model_version": _by(reports, lambda r: "|".join(str(r.versions.get(k)) for k in
                                                                ("model_name", "model_version", "prompt_version"))),
            "by_error_class": dict(sorted(classes.items())),
        },
        "error_codes": dict(errs.most_common()),
        "error_classes": dict(sorted(classes.items())),
        "flags": dict(flags.most_common()),
        "compatibility_notes": dict(compat.most_common()),
        "confidence": _summary(confs),
        "article_confidence": {**(_summary(list(art_conf.values())) or {}), "scope": "article",
                               "n_articles": len(art_conf), "source_by_unit": dict(sorted(conf_src.items()))},
        "intensity_transform_status": dict(sorted(t_status.items())),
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
            "sentiment": (classification_report([t for t, _ in pol_pairs], [p for _, p in pol_pairs])
                          if pol_pairs else None),
            "event_type_accuracy": ratio(sum(t == p for t, p in ev_pairs), len(ev_pairs)),
            "confidence_ece": expected_calibration_error([c for c, _ in confs], [ok for _, ok in confs]),
        }
    return out
