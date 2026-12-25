"""Search, history and statistics over the Feedback Repository. Read-only: works on stored records, never evaluates
an article again and never changes a record.

``unit_rows`` gives one row per stored evaluation unit (article x event x company x model + prompt version) with its
first evaluation, routing and correction outcome. It is the retrieval view for people, the API and future Loop 2
experiments; Loop 2 itself reads the same records (loop2.ingest)."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from typing import Any

from . import taxonomy as tx
from .error_analysis import unit_key
from .feedback_repository import UNIFIED_KINDS

LIST_FILTERS = {"error_code": "error_codes", "error_category": "error_categories", "guardrail": "guardrails",
                "error_origin": "error_origins", "route": "routes", "finding_type": "finding_types"}
FIELD_FILTERS = ("article_id", "event_id", "decision", "final_decision", "model_name", "model_version",
                 "prompt_version", "correction_status", "verification_status", "lineage_id", "level2_status",
                 "article_decision")
FILTERS = (*FIELD_FILTERS, *LIST_FILTERS, "company_id", "date_from", "date_to", "include_synthetic")


def _blocks(records: list[dict]) -> list[dict]:
    """Group records into evaluations: a lineage starts a new block with every stored evaluation record."""
    current: dict[Any, dict] = {}
    out = []
    for r in records:
        if r["kind"] == "pattern_candidate" or r["kind"] in UNIFIED_KINDS:      # v1.3 records: long_term.py
            continue
        fp = (r.get("payload") or {}).get("input_fingerprint")
        lin = None if r.get("lineage_id") is None else (r["lineage_id"], fp)
        if fp is None and lin is not None and lin not in current and r["kind"] != "evaluation":
            lin = next((k for k in reversed(current) if k[0] == r["lineage_id"]), lin)
        if r["kind"] == "evaluation" or (lin is not None and lin not in current):
            b = {"lineage_id": r.get("lineage_id"), "article_id": r.get("article_id"), "recs": defaultdict(list),
                 "synthetic": bool(r.get("synthetic")), "verification_status": r.get("verification_status"),
                 "recorded_at": r.get("ts")}
            out.append(b)
            if lin is not None:
                current[lin] = b
        b = out[-1] if lin is None else current[lin]
        b["recs"][r["kind"]].append(r["payload"] or {})
        if r.get("verification_status") not in (None, "unverified"):
            b["verification_status"] = r["verification_status"]
    return out


def _correction_status(outcome: dict, attempts: list[dict], final: dict | None, first_decision: str) -> str:
    if first_decision == "PASS":
        return "not_needed"
    if final and final.get("final_decision") == "PASS":
        return "corrected"
    if outcome.get("stop_reason") == "pending_external":
        return "pending_external"
    return "failed" if any(a.get("attempt_consumed") for a in attempts) else "not_attempted"


def unit_rows(records: list[dict]) -> list[dict]:
    rows = []
    for b in _blocks(records):
        rec = b["recs"]
        ev = (rec["evaluation"] or [{}])[0]
        env, meta = ev.get("envelope") or {}, ev.get("article_meta") or {}
        outcome = (rec["lineage_outcome"] or [{}])[-1]
        analysed = {u["unit_key"]: u for u in (rec["error_analysis"] or [{}])[0].get("units") or []}
        routed = {u["unit_key"]: u for u in (rec["routing"] or [{}])[0].get("routes") or []}
        final = {u["unit_key"]: u for u in outcome.get("final_units") or []}
        attempts = {a.get("request_id"): a for a in rec["correction_attempt"]}      # last state per request
        for rep in ev.get("reports") or []:
            uk = unit_key(rep["packet_id"])
            errs = (analysed.get(uk) or {}).get("errors")
            if errs is None:                       # stored without a lineage: codes from the report itself
                errs = [{"error_code": e["code"], "taxonomy_category": tx.lookup(e["code"])["category"],
                         "guardrail": e.get("guardrail"), "suspected_origin": None, "root_cause_certainty": None}
                        for e in rep.get("errors") or []]
            rt, fin = routed.get(uk) or {}, final.get(uk)
            idx = rep.get("event_index")
            rel = (rec["article_release"] or [rep.get("article_release") or {}])[-1]
            passed = (fin or {}).get("final_decision", rep["decision"]) == "PASS"
            released = fin["level2_eligible"] if fin else bool(rep.get("enters_level2"))
            mine = [a for a in attempts.values() if uk in (a.get("targets") or [])]
            rows.append({
                "unit_key": uk, "lineage_id": b["lineage_id"], "article_id": b["article_id"],
                "event_id": None if idx is None else f"{b['article_id']}|e{idx}", "event_index": idx,
                "company_id": rep.get("company_id"), "canonical_company_id": rep.get("canonical_company_id"),
                "record_kind": rep.get("record_kind"), "evaluation_id": rep.get("evaluation_id"),
                "decision": rep["decision"], "final_decision": (fin or {}).get("final_decision", rep["decision"] if
                                                                               not final else "SUPERSEDED"),
                "level2_status": "released" if released else "held" if passed else "not_released",
                "article_decision": rel.get("article_decision"),
                "finding_types": sorted({e.get("finding_type") or "error" for e in errs}),
                "error_codes": [e["error_code"] for e in errs],
                "error_categories": sorted({e["taxonomy_category"] for e in errs if e["taxonomy_category"]}),
                "guardrails": sorted({e["guardrail"] for e in errs if e["guardrail"]}),
                "error_origins": sorted({e["suspected_origin"] for e in errs if e["suspected_origin"]}),
                "root_cause_certainty": sorted({e["root_cause_certainty"] for e in errs if e["root_cause_certainty"]}),
                "primary_route": rt.get("primary_route"),
                "routes": sorted({rt.get("primary_route"), *(s["route"] for s in rt.get("secondary_routes") or [])}
                                 - {None}),
                "correction_status": _correction_status(outcome, mine, fin, rep["decision"]),
                "correction_attempts": sum(bool(a.get("attempt_consumed")) for a in mine),
                "correction_request_ids": [a.get("request_id") for a in mine],
                "stop_reason": outcome.get("stop_reason"), "model_name": env.get("model_name"),
                "model_version": env.get("model_version"), "prompt_version": env.get("prompt_version"),
                "published_at": meta.get("published_at"), "recorded_at": b["recorded_at"],
                "verification_status": b["verification_status"], "synthetic": b["synthetic"]})
    return rows


def _day(value: Any, name: str) -> str:
    try:
        return datetime.fromisoformat(str(value)).date().isoformat()
    except ValueError as exc:
        raise ValueError(f"{name}={value!r} is not an ISO-8601 date") from exc


def search_units(rows: list[dict], **filters: Any) -> list[dict]:
    """All filters are combined with AND. company_id matches the raw or the canonical id; route matches primary and
    secondary routes; date_from / date_to compare the article publication date (inclusive). Synthetic records are
    excluded unless include_synthetic is true."""
    unknown = sorted(set(filters) - set(FILTERS))
    if unknown:
        raise ValueError(f"unknown filter(s) {unknown}; supported: {list(FILTERS)}")
    f = {k: v for k, v in filters.items() if v is not None}
    lo = _day(f["date_from"], "date_from") if "date_from" in f else None
    hi = _day(f["date_to"], "date_to") if "date_to" in f else None

    def ok(r: dict) -> bool:
        if r["synthetic"] and not f.get("include_synthetic"):
            return False
        if any(str(r[k]) != str(f[k]) for k in FIELD_FILTERS if k in f):
            return False
        if any(f[k] not in r[c] for k, c in LIST_FILTERS.items() if k in f):
            return False
        if "company_id" in f and f["company_id"] not in (r["company_id"], r["canonical_company_id"]):
            return False
        day = str(r["published_at"] or "")[:10]
        return not ((lo or hi) and (not day or (lo and day < lo) or (hi and day > hi)))
    return [r for r in rows if ok(r)]


def statistics(rows: list[dict]) -> dict:
    """Aggregates of the selected rows; every rate carries its denominator."""
    n_art = len({r["article_id"] for r in rows})
    codes, arts, by_version, by_month = Counter(), defaultdict(set), defaultdict(Counter), defaultdict(Counter)
    for r in rows:
        ver = f"{r['model_name']}|{r['model_version']}|{r['prompt_version']}"
        month = str(r["published_at"] or "unknown")[:7]
        for group in (by_version[ver], by_month[month]):
            group["units"] += 1
            group["units_not_pass"] += r["decision"] != "PASS"
        for c in r["error_codes"]:
            codes[c] += 1
            arts[c].add(r["article_id"])
    rate = lambda g: {**g, "not_pass_rate": g["units_not_pass"] / g["units"]}
    count = lambda k: dict(Counter(r[k] for r in rows if r[k]))
    flat = lambda k: dict(Counter(x for r in rows for x in r[k]))
    return {"units": len(rows), "articles": n_art, "decisions": count("decision"),
            "final_decisions": count("final_decision"),
            "errors": [{"error_code": c, "category": tx.lookup(c)["category"], "occurrences": n,
                        "distinct_articles": len(arts[c]), "article_rate": len(arts[c]) / n_art,
                        "article_rate_denominator": n_art} for c, n in codes.most_common()],
            "finding_types": flat("finding_types"), "level2_status": count("level2_status"),
            "error_categories": flat("error_categories"), "guardrails": flat("guardrails"),
            "error_origins": flat("error_origins"), "primary_routes": count("primary_route"),
            "correction_status": count("correction_status"),
            "by_model_and_prompt": {k: rate(v) for k, v in sorted(by_version.items())},
            "by_month": {k: rate(v) for k, v in sorted(by_month.items())}}


def article_history(records: list[dict], article_id: str) -> list[dict]:
    """Every stored evaluation of an article: original prediction, each attempt with its corrected prediction and
    comparison, and the final outcome. The original is always kept next to the corrections."""
    out = []
    for b in _blocks([r for r in records if r.get("article_id") == str(article_id)]):
        rec = b["recs"]
        ev = (rec["evaluation"] or [{}])[0]
        outcome = (rec["lineage_outcome"] or [{}])[-1]
        out.append({"lineage_id": b["lineage_id"], "recorded_at": b["recorded_at"],
                    "prediction_id": ev.get("prediction_id"), "original_prediction": ev.get("original_prediction"),
                    "model": {k: (ev.get("envelope") or {}).get(k) for k in ("model_name", "model_version",
                                                                             "prompt_version")},
                    "initial_decisions": {unit_key(r["packet_id"]): r["decision"] for r in ev.get("reports") or []},
                    "attempts": [{k: a.get(k) for k in (
                        "request_id", "attempt_number", "provider_status", "attempt_consumed", "outcome", "accepted",
                        "corrected_output", "comparison", "model_latency_s", "cost", "error")}
                        for a in rec["correction_attempt"]],
                    "stop_reason": outcome.get("stop_reason"), "final_decisions": outcome.get("final_decisions"),
                    "level2_releases": rec["level2_release"], "verification_status": b["verification_status"],
                    "synthetic": b["synthetic"]})
    return out
