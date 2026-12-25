"""Long-term Improvement path (v1.3): Schema 04 records -> pattern analysis -> root cause -> Components G and H.

Read-only over the Feedback Repository. The pattern engine that decides what reaches Component G or H is still
loop2.analyze_patterns (unchanged thresholds and rules); this module gives both components one standard input built from
Schema 04 and adds the article-level view of the same records.

A PASS, an agreement between models or an accepted correction is never ground truth: only a RESOLVED record that a person
confirmed can become a training example, and Component H checks it again (fine_tuning.check_eligibility).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from . import unified_schemas as us

FILTERS = {"article_id": "article_id", "model_name": "model_name", "model_version": "model_version",
           "prompt_version": "prompt_version", "resolution_status": "resolution_status",
           "verification_status": "verification_status", "final_decision": "final_decision", "lineage_id": "lineage_id"}
LIST_FILTERS = {"guardrail": "responsible_guardrails", "error_category": "error_categories",
                "error_code": "error_codes", "bucket": "feedback_buckets", "error_origin": "error_origins"}

# origin (Error Analysis) -> root-cause group. An error of the model cannot be split into prompt or model behaviour
# without comparing versions: see ``_version_view``.
ROOT_CAUSES = {
    "originating_model": "model_behavior_or_prompt_instructions", "laya_model": "model_behavior_or_prompt_instructions",
    "entity_layer": "entity_recognition", "reference_data": "missing_reference_data",
    "record_integration": "generation_metadata", "generation_infrastructure": "infrastructure",
    "attribution": "pipeline_logic", "data_source": "pipeline_logic", "correction_provider": "infrastructure",
}
UNDETERMINED = "undetermined_needs_a_person"


def root_cause(finding: dict) -> str:
    if finding["error_code"] == "event_extraction_loss":
        return "pipeline_logic"
    return ROOT_CAUSES.get(finding["error_origin"], UNDETERMINED)


def latest(records: list[dict], include_synthetic: bool = False) -> list[dict]:
    """The newest revision of every Schema 04 record. Articles whose findings belong to a stored systematic pattern are
    also shown under E6 / SYSTEMATIC: E6 is a property of many articles, so it is derived here, not written into one."""
    cur: dict[tuple, dict] = {}
    patterns: dict[str, dict] = {}
    for r in records:
        if r.get("synthetic") and not include_synthetic:
            continue
        if r["kind"] == "long_term_feedback":
            cur[r["payload"]["feedback_id"]] = {**r["payload"], "synthetic": bool(r.get("synthetic"))}
        elif r["kind"] == "pattern_candidate" and r["payload"].get("pattern_id"):
            patterns[r["payload"]["pattern_id"]] = r["payload"]
    members = defaultdict(list)
    for p in patterns.values():
        for a in p.get("supporting_article_ids") or []:
            members[a, p.get("model_name"), p.get("model_version"), p.get("prompt_version")].append(p)
    out = []
    for rec in cur.values():
        rec = {k: v for k, v in rec.items() if k != "input_fingerprint"}
        ps = [p for p in members.get((rec["article_id"], rec["model_name"], rec["model_version"], rec["prompt_version"]),
                                     []) if set(p.get("error_codes") or {}) & set(rec["error_codes"])]
        if ps:
            rec["systematic_pattern_ids"] = sorted(p["pattern_id"] for p in ps)
            rec["error_categories"] = [*rec["error_categories"], "E6"]
            rec["feedback_buckets"] = [*rec["feedback_buckets"], us.BUCKETS["E6"]]
        out.append(rec)
    return out


def search(records: list[dict], *, include_synthetic: bool = False, **filters: Any) -> list[dict]:
    """Newest revisions that match every given filter."""
    unknown = sorted(set(filters) - set(FILTERS) - set(LIST_FILTERS))
    if unknown:
        raise ValueError(f"unknown filter(s) {unknown}; supported: {sorted([*FILTERS, *LIST_FILTERS])}")
    f = {k: v for k, v in filters.items() if v is not None}
    return [r for r in latest(records, include_synthetic)
            if all(str(r.get(FILTERS[k])) == str(v) for k, v in f.items() if k in FILTERS)
            and all(v in r[LIST_FILTERS[k]] for k, v in f.items() if k in LIST_FILTERS)]


def _groups(rows: list[dict], keys) -> list[dict]:
    """Distinct articles and findings are counted apart: five findings of one article are one article."""
    arts, n = defaultdict(set), Counter()
    for r in rows:
        for f in r["findings"]:
            for k in keys(r, f):
                arts[k].add(r["article_id"])
                n[k] += 1
    return [{"name": k, "distinct_articles": len(arts[k]), "findings": n[k]}
            for k in sorted(arts, key=lambda k: (-len(arts[k]), str(k)))]


def _version_view(rows: list[dict]) -> dict:
    by = defaultdict(lambda: defaultdict(set))
    for r in rows:
        ver = f"{r['model_name']} | model {r['model_version'] or 'not recorded'} | prompt {r['prompt_version'] or 'not recorded'}"
        for c in r["error_codes"]:
            by[ver][c].add(r["article_id"])
    recorded = {r["prompt_version"] for r in rows if r["prompt_version"]}
    return {"by_version": {v: {c: len(a) for c, a in sorted(cs.items())} for v, cs in sorted(by.items())},
            "prompt_specific_errors": "assessable" if len(recorded) > 1 else
            "not assessable: fewer than two recorded prompt versions"}


def pattern_summary(records: list[dict], include_synthetic: bool = False) -> dict:
    """Pattern and root-cause analysis over Schema 04."""
    rows = latest(records, include_synthetic)
    history = [(r, h) for r in rows for h in r["correction_history"]]
    corr = lambda kind: {"responses": sum(h["kind"] == kind for _, h in history),
                         "accepted": sum(h["kind"] == kind and h["accepted"] for _, h in history),
                         "distinct_articles": len({r["article_id"] for r, h in history if h["kind"] == kind})}
    cause = defaultdict(lambda: {"articles": set(), "codes": Counter()})
    for r in rows:
        for f in r["findings"]:
            c = cause[root_cause(f)]
            c["articles"].add(r["article_id"])
            c["codes"][f["error_code"]] += 1
    return {"records": len(rows), "distinct_articles": len({r["article_id"] for r in rows}),
            "resolution_status": dict(Counter(r["resolution_status"] for r in rows)),
            "verification_status": dict(Counter(r["verification_status"] for r in rows)),
            "categories": _groups(rows, lambda r, f: [f["error_category"]]),
            "error_codes": _groups(rows, lambda r, f: [f["error_code"]]),
            "guardrails": _groups(rows, lambda r, f: [f["guardrail_id"]]),
            "error_origins": _groups(rows, lambda r, f: [f["error_origin"]]),
            "action_types": _groups(rows, lambda r, f: [f["action_type"]]),
            "root_causes": [{"root_cause": k, "distinct_articles": len(v["articles"]), "error_codes": dict(v["codes"])}
                            for k, v in sorted(cause.items(), key=lambda x: -len(x[1]["articles"]))],
            "versions": _version_view(rows),
            "corrections": {"model_inference": corr("model_inference"), "upstream_resolution": corr("upstream_resolution")},
            "note": "unverified findings, not ground truth; a pattern is a candidate for human verification"}


def improvement_input(pattern: dict, records: list[dict], include_synthetic: bool = False) -> dict:
    """Standard input of Components G and H for one Loop 2 pattern: its Schema 04 records, by reference."""
    arts, codes = set(pattern["supporting_article_ids"]), set(pattern["error_codes"])
    key = tuple(pattern.get(k) for k in ("model_name", "model_version", "prompt_version"))
    rows = [r for r in latest(records, include_synthetic) if r["article_id"] in arts
            and key == tuple(r[k] for k in ("model_name", "model_version", "prompt_version"))]
    hit = [f for r in rows for f in r["findings"] if f["error_code"] in codes]
    return {"schema_version": us.SCHEMA_VERSION, "long_term_feedback_ids": sorted(r["feedback_id"] for r in rows),
            "distinct_articles": len({r["article_id"] for r in rows}),
            "root_causes": dict(Counter(root_cause(f) for f in hit)),
            "resolution_status": dict(Counter(r["resolution_status"] for r in rows)),
            "verification_status": dict(Counter(r["verification_status"] for r in rows))}


def training_candidates(records: list[dict], texts: dict[str, str], include_synthetic: bool = False) -> dict:
    """Schema 04 -> records of fine_tuning.prepare_dataset. ``texts``: article_id -> article text (the repository has
    none). Only corrections that were resolved AND confirmed by a person are offered; everything else is counted."""
    out, refused = [], Counter()
    for r in latest(records, include_synthetic):
        hv = r.get("human_verification") or {}
        why = ("synthetic" if r["synthetic"] else "not_resolved" if r["resolution_status"] != us.RESOLVED else
               "not_human_verified" if r["verification_status"] != "human_verified" else
               "no_corrected_prediction" if r["corrected_prediction"] is None else
               "article_text_not_supplied" if r["article_id"] not in texts else None)
        if why:
            refused[why] += 1
            continue
        out.append({"example_id": r["feedback_id"], "article_id": r["article_id"], "published_at": r.get("published_at"),
                    "input": {"article_text": texts[r["article_id"]]}, "target_output": r["corrected_prediction"],
                    "label_source": "verified_correction", "verification": {
                        "status": "verified", "verified_by": hv.get("verified_by")}, "provenance": {"kind": "real"}})
    return {"records": out, "refused": dict(refused)}
