"""
Component B - Error Analysis & Classification (architecture Figure 3, Feedback Layer section 1).

Input : a Guardrail Evaluation Report (object or its to_dict() form), optionally the original model output of the
        article, the extraction envelope (metadata such as run_error, pipeline_stage_retry_limit and, when the
        pipeline supplies it, pipeline_completeness) and the run configuration.
Output: one structured analysis per evaluation unit: every error classified into the taxonomy (taxonomy.py) with
        field, observed value, expected constraint, supporting evidence, suspected origin, root-cause certainty,
        recoverability, recommended action and recommended route; informational flags as observations.

Error Analysis only DESCRIBES. It never modifies the prediction and never proposes a replacement company,
sentiment, event or confidence. A root cause is narrowed only by evidence present in the report or the envelope;
otherwise every possible origin is kept and the certainty is 'undetermined'.

Certainty levels: confirmed (deterministic evidence, e.g. run_error, a contract violation), probable (the
available evidence points to one origin), possible (one origin among several), undetermined.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from typing import Any

from egx_mi.nlp.evaluation_layer import taxonomy as tx
from egx_mi.nlp.evaluation_layer.contracts import UNCERTAIN

ANALYSIS_VERSION = "error-analysis-v1.3.0"
PIPELINE_OWNER = "extraction pipeline owner (JAIS)"
CERTAINTY = ("confirmed", "probable", "possible", "undetermined")
ACTIONS = {
    tx.LOOP1: "re-examine the cited evidence and the article with the originating model; return a complete output",
    tx.UPSTREAM: "fix in the responsible upstream component, then re-run the prediction",
    tx.TERMINAL: "terminal: never corrected, never released to Level 2; keep the rejection reason",
    tx.INFO: "record only",
    tx.LOOP2: "record as a systematic-pattern candidate for the future Loop 2",
    tx.DETERMINISTIC: "approved deterministic processing already applied; no correction needed",
}


def _d(report: Any) -> dict:
    return report if isinstance(report, dict) else report.to_dict()


def _uid(*parts: Any) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:16]


def unit_key(packet_id: str) -> str:
    """packet_id without its attempt suffix: the same evaluation target across correction attempts."""
    return packet_id.rsplit("|a", 1)[0] if isinstance(packet_id, str) else str(packet_id)


def _company(output: dict | None, event_index: int | None, company_id: Any) -> dict | None:
    ev = _event(output, event_index)
    for c in (ev or {}).get("affected_companies") or []:
        if isinstance(c, dict) and str(c.get("company_id")) == str(company_id).split("#")[0]:
            return c
    return None


def _event(output: dict | None, event_index: int | None) -> dict | None:
    evs = output.get("events") if isinstance(output, dict) else None
    if isinstance(evs, list) and isinstance(event_index, int) and 0 <= event_index < len(evs) \
            and isinstance(evs[event_index], dict):
        return evs[event_index]
    return None


def observed_value(output: dict | None, event_index: int | None, company_id: Any, fld: str | None) -> Any:
    """The value the model gave for the affected field (never a proposed replacement)."""
    if fld is None:
        return None
    if fld == "confidence":
        return output.get("confidence") if isinstance(output, dict) else None
    comp = _company(output, event_index, company_id)
    if comp is not None and fld in comp:
        return comp.get(fld)
    if fld == "company_id":
        return company_id
    ev = _event(output, event_index)
    if ev is not None and fld in ev:
        return ev.get(fld)
    return None


def _result(rep: dict, g: str) -> dict:
    return next((r for r in rep.get("results") or [] if r.get("guardrail") == g), {})


def _blocking_guardrails(rep: dict, cfg: dict | None) -> set[str]:
    g4_blocks = bool(cfg and cfg["guardrails"]["G4_independent_signals"].get("conflict_blocks_pass"))
    return {r["guardrail"] for r in rep.get("results") or []
            if r.get("status") == "fail" and (r.get("mandatory") or (r["guardrail"] == "G4" and g4_blocks))}


def _narrow(code: str, entry: dict, rep: dict, envelope: dict | None) -> tuple[str, str, list, str, list[str]]:
    """-> (suspected origin, certainty, alternative origins, route, extra supporting evidence)."""
    causes = [c["origin"] for c in entry["possible_root_causes"]]
    first = causes[0] if causes else "unknown"
    alts = causes[1:]
    route = entry["default_route"]
    ev: list[str] = []
    if entry.get("unmapped"):
        return "unknown", "undetermined", [], tx.UPSTREAM, ["error code not in the taxonomy catalogue"]
    if code == "missing_model_output":
        err = (envelope or {}).get("run_error")
        if err:
            ev.append(f"run_error: {err}")
            ev.append(f"failure kind: {generation_failure_type(err)}")
            return "generation_infrastructure", "confirmed", [], tx.UPSTREAM, ev
        return "generation_infrastructure", "probable", [], tx.UPSTREAM, ["no output and no run_error recorded"]
    if code == "model_output_truncated":
        return "generation_infrastructure", "confirmed", ["originating_model"], tx.UPSTREAM, \
            ["done_reason == length"]
    g2 = _result(rep, "G2")
    mention = (g2.get("details") or {}).get("mention") or {}
    g2_flags = set(g2.get("flags") or [])
    if code == "company_not_in_candidates":
        st, loc = mention.get("status"), mention.get("location")
        if ((g2.get("details") or {}).get("checks") or {}).get("company_id_format") == "fail":
            ev.append("the company_id itself is not a canonical identifier: the candidate check fails as a consequence")
            return "originating_model", "confirmed", [], tx.LOOP1, ev
        ev.append(f"G2 mention status={st}, location={loc}, alias={mention.get('matched_alias')}")
        if st == "grounded" and "company_not_named_in_evidence" not in g2_flags:
            ev.append("the company is named in the cited evidence, but the Entity Layer did not propose it")
            return "entity_layer", "probable", ["originating_model", "reference_data", "attribution_policy"], \
                tx.UPSTREAM, ev
        if st == "grounded":
            ev.append("the company is named elsewhere in the article, not in the cited evidence")
            return "originating_model", "probable", ["entity_layer", "attribution_policy"], tx.LOOP1, ev
        if st == "not_found" and not mention.get("context_failed") and not mention.get("ambiguous_aliases") \
                and not mention.get("historical_invalid_aliases"):
            ev.append("the company is neither a candidate nor named in the article in any form")
            return "originating_model", "probable", ["reference_data"], tx.LOOP1, ev
        ev.append("whether the company belongs to this article is a candidate question: the Entity Layer resolves it")
        return "entity_layer", "undetermined", ["originating_model", "reference_data", "attribution_policy"], tx.UPSTREAM, ev
    if code == "company_not_mentioned":
        st = mention.get("status")
        ctx_failed = [c.get("alias") for c in mention.get("context_failed") or [] if isinstance(c, dict)]
        ev.append(f"G2 mention status={st}; ambiguous aliases={mention.get('ambiguous_aliases') or []}; "
                  f"aliases failing their context rule={ctx_failed}")
        if st == "not_found" and not ctx_failed and not mention.get("ambiguous_aliases") \
                and not mention.get("historical_invalid_aliases"):
            ev.append("no verified, ambiguous or context-dependent name of the company appears in the article")
            return "originating_model", "probable", ["reference_data"], tx.LOOP1, ev
        ev.append("a name of the company appears only in an ambiguous or context-dependent form: subsidiary, "
                  "brokerage arm, analyst affiliation or alias policy cannot be told apart by a rule; the extraction model "
                  "re-examines its attribution")
        return "originating_model", "undetermined", ["reference_data", "attribution_policy"], tx.LOOP1, ev
    if code in ("unknown_company_id", "company_id_ambiguous", "company_id_unknown", "company_id_invalid"):
        return "originating_model", "undetermined", alts, tx.LOOP1, ev
    if code == "evidence_names_other_company":
        r = (g2.get("details") or {}).get("evidence_attribution") or {}
        ev.append("named instead: " + ", ".join(f"{o['company_id']} ('{o['alias']}')"
                                                for o in r.get("other_companies") or []))
        return "originating_model", "probable", ["reference_data"], tx.LOOP1, ev
    if code == "evidence_target_unverified":
        return "originating_model", "possible", ["reference_data"], tx.LOOP1, ev
    if code == "company_reference_ambiguous":
        return "originating_model", "undetermined", ["attribution_policy", "reference_data"], tx.LOOP1, ev
    if code in ("generation_status_unverified", "generation_metadata_inconsistent"):
        return "record_integration", "undetermined", ["generation_infrastructure"], tx.UPSTREAM, ev
    if code == "material_sentiment_disagreement":
        return "originating_model", "undetermined", ["laya_model"], tx.LOOP1, \
            ["neither model is ground truth: the extraction model re-reads the article, it never copies Laya"]
    if code == "independent_signal_conflict":
        return "originating_model", "undetermined", ["laya_model"], tx.LOOP1, \
            ["LLM-Laya disagreement; Laya is not ground truth"]
    certainty = "confirmed" if entry["category"] in ("E1", "E5") or code == "low_confidence" else "probable"
    if entry["category"] == "E2" and route == tx.LOOP1:
        certainty = "probable"
    return first, certainty, alts, route, ev


def analyze_error(err: dict, rep: dict, *, output: dict | None = None, envelope: dict | None = None,
                  blocking_guardrails: set | None = None) -> dict:
    code = err.get("code")
    entry = tx.lookup(code)
    category = entry["category"] or (err.get("error_class") if err.get("error_class") in tx.CATEGORIES else None)
    related = list(entry["related_categories"])
    fld = err.get("field")
    if code in ("missing_required_field", "invalid_range") and fld != "confidence":
        related = [c for c in related if c != "E4"]
    origin, certainty, alts, route, extra = _narrow(code, entry, rep, envelope)
    if entry["category"] == "E1" and tx.is_laya_field(fld) and origin == "originating_model":
        laya = tx.CATALOGUE["missing_laya_record"]
        entry = {**entry, "possible_root_causes": laya["possible_root_causes"], "recoverability": "upstream_fix",
                 "systematic_pattern": "recurring_laya_failure"}
        origin, certainty, alts, route = "laya_model", "confirmed", [], tx.UPSTREAM
        extra = extra + [f"field {fld!r} belongs to the Laya record"]
    # what is established, apart from who owns the fix: confirmed error / uncertainty / missing information
    kind = err.get("finding_type") or "error"
    if kind == "error" and certainty == "undetermined":
        kind = UNCERTAIN
    blocking = err.get("guardrail") in (blocking_guardrails or set()) or (err.get("finding_type") or "error") != "error"
    # as decision.is_unrecoverable: an uncertainty is never terminal, whatever its category
    terminal = (err.get("finding_type") or "error") == "error" and (
        entry["blocking"] == "terminal" or not err.get("correctable", True) or category == "E5")
    if terminal:
        route = tx.TERMINAL
    elif not blocking:
        route = tx.INFO
    component = next((c["component"] for c in entry["possible_root_causes"] if c["origin"] == origin),
                     "undetermined (see alternative origins)")
    evidence = [err.get("message")] + extra
    if rep.get("evidence"):
        evidence.append(f"cited evidence: {str(rep['evidence'][0])[:300]}")
    return {
        "guardrail": err.get("guardrail"), "error_code": code, "taxonomy_category": category,
        "taxonomy_name": tx.CATEGORIES[category]["name"] if category else None,
        "related_categories": related, "emitted_error_class": err.get("error_class"),
        "severity": err.get("severity"), "blocking": blocking, "terminal": terminal, "finding_type": kind,
        "correction_eligible": route == tx.LOOP1,
        "verification_required": {tx.UPSTREAM: "upstream_owner"}.get(route),
        "affected_field": fld, "observed_value": observed_value(output, rep.get("event_index"),
                                                                rep.get("company_id"), fld),
        "expected_constraint": entry["expected_constraint"], "supporting_evidence": [e for e in evidence if e],
        "suspected_origin": origin, "root_cause_certainty": certainty, "alternative_origins": alts,
        "responsible_component": component,
        "recoverability": "unrecoverable" if terminal else entry["recoverability"],
        "recommended_action": ACTIONS[route], "recommended_route": route,
        "systematic_pattern": entry["systematic_pattern"], "unmapped": bool(entry.get("unmapped")),
    }


def generation_failure_type(run_error: Any) -> str:
    """Kind of a recorded generation failure (the 29 v0.8 failures: 28 GPU memory, 1 input cap)."""
    e = str(run_error or "").lower()
    if "out of memory" in e or "oom" in e.split():
        return "gpu_out_of_memory"
    if any(k in e for k in ("input cap", "exceed", "too long", "context length", "max_input", "token limit")):
        return "input_length_limit"
    return "other_infrastructure_failure"


# pipeline_completeness contract (optional, backward compatible; schemas/pipeline_completeness.schema.json).
# A dropped candidate is hidden event LOSS only when its reason is a pipeline failure. Legitimate filtering (the
# candidate does not concern a listed company, was merged as a duplicate, or is out of scope) is not loss.
COMPLETENESS_VERSION = "pipeline-completeness-v1"
FAILURE_DROP_REASONS = frozenset({"attribution_validation_failed", "generation_error", "parse_error", "timeout",
                                  "truncated", "stage_error"})
LEGITIMATE_DROP_REASONS = frozenset({"not_linked", "reconciliation_drop", "duplicate_merged", "out_of_scope",
                                     "no_company_evidence"})
COMPLETENESS_STATUSES = ("complete", "partial", "events_dropped")
COMPLETENESS_SOURCES = ("production", "offline_trace_derived")


def validate_pipeline_completeness(pc: Any) -> list[str]:
    if not isinstance(pc, dict):
        return ["pipeline_completeness must be an object"]
    errs = []
    if pc.get("status") not in COMPLETENESS_STATUSES:
        errs.append(f"status must be one of {COMPLETENESS_STATUSES}")
    for k in ("candidate_events", "emitted_events"):
        if not isinstance(pc.get(k), int) or isinstance(pc.get(k), bool) or pc.get(k) < 0:
            errs.append(f"{k} must be a non-negative integer")
    if not isinstance(pc.get("dropped", []), list):
        errs.append("dropped must be a list")
    elif any(not isinstance(d, dict) or not d.get("reason") or not d.get("stage") for d in pc.get("dropped", [])):
        errs.append("every dropped entry needs stage and reason")
    if pc.get("source", "production") not in COMPLETENESS_SOURCES:
        errs.append(f"source must be one of {COMPLETENESS_SOURCES}")
    return errs


def analyze_completeness(envelope: dict | None) -> dict:
    """Hidden event loss is NOT visible in the final events array. It is observable only when the extraction
    pipeline supplies pipeline_completeness metadata. Nothing is inferred when it is absent."""
    pc = (envelope or {}).get("pipeline_completeness")
    if pc is None:
        return {"available": False, "hidden_event_loss": None,
                "note": "no pipeline_completeness metadata: dropped candidate events cannot be detected"}
    problems = validate_pipeline_completeness(pc)
    if problems:
        return {"available": False, "hidden_event_loss": None, "invalid_metadata": problems,
                "note": "pipeline_completeness present but invalid: ignored (recorded)"}
    dropped = [d for d in pc.get("dropped") or [] if isinstance(d, dict)]
    failures = [d for d in dropped if d["reason"] in FAILURE_DROP_REASONS]
    legit = [d for d in dropped if d["reason"] in LEGITIMATE_DROP_REASONS]
    unknown = [d for d in dropped if d not in failures and d not in legit]
    return {"available": True, "contract": COMPLETENESS_VERSION, "metadata_source": pc.get("source", "production"),
            "hidden_event_loss": bool(failures), "status": pc.get("status"),
            "candidate_events": pc.get("candidate_events"), "emitted_events": pc.get("emitted_events"),
            "dropped": dropped, "failure_drops": len(failures), "legitimate_drops": len(legit),
            "undetermined_drops": len(unknown),
            "drop_reasons": sorted({str(d.get("reason")) for d in dropped}),
            "drop_stages": sorted({str(d.get("stage")) for d in failures or dropped}),
            "classification": "pipeline_failure" if failures else ("undetermined" if unknown else
                                                                    ("legitimately_filtered" if legit else "complete"))}


def analyze_report(report: Any, *, output: dict | None = None, envelope: dict | None = None,
                   cfg: dict | None = None) -> dict:
    rep = _d(report)
    bg = _blocking_guardrails(rep, cfg)
    errors = [analyze_error(e, rep, output=output, envelope=envelope, blocking_guardrails=bg)
              for e in rep.get("errors") or []]
    observations = []
    compatibility = [f for f in rep.get("conflict_flags") or [] if tx.is_compatibility_flag(f)]
    for f in rep.get("conflict_flags") or []:
        if f in compatibility:
            continue
        fl = tx.lookup_flag(f)
        observations.append({"flag": f, "taxonomy_category": fl["category"], "route": tx.INFO, "note": fl["note"],
                             "confirmed_error": False, "unmapped": bool(fl.get("unmapped"))})
    versions = rep.get("versions") or {}
    model = versions.get("model_name") if rep.get("record_kind") == "event_company" else \
        versions.get("laya_model_id") or versions.get("model_name")
    return {
        "analysis_id": _uid("ea", rep.get("evaluation_id"), rep.get("packet_id")),
        "analysis_version": ANALYSIS_VERSION, "taxonomy_version": tx.TAXONOMY_VERSION,
        "article_id": str(rep.get("article_id")), "packet_id": rep.get("packet_id"),
        "unit_key": unit_key(rep.get("packet_id")), "evaluation_id": rep.get("evaluation_id"),
        "record_kind": rep.get("record_kind"), "event_index": rep.get("event_index"),
        "company_id": rep.get("company_id"), "originating_model": model,
        "model_version": versions.get("model_version"), "decision": rep.get("decision"),
        "reason_type": rep.get("reason_type"),
        "correction_attempt_count": rep.get("attempt_count", 0),
        "inference_retry_limit": (envelope or {}).get("pipeline_stage_retry_limit"),
        "errors": errors, "observations": observations, "compatibility_notes": compatibility,
        "categories": sorted({e["taxonomy_category"] for e in errors if e["taxonomy_category"]}),
        "blocking_codes": sorted({e["error_code"] for e in errors if e["blocking"] or e["terminal"]}),
        "intensity_transform_status": (rep.get("intensity_transform") or {}).get("status"),
        "modifies_prediction": False,
    }


def analyze_article(reports: list, *, output: dict | None = None, envelope: dict | None = None,
                    cfg: dict | None = None) -> dict:
    units = [analyze_report(r, output=output, envelope=envelope, cfg=cfg) for r in reports]
    aid = units[0]["article_id"] if units else str((envelope or {}).get("article_id"))
    rel = next((r["article_release"] for r in map(_d, reports) if r.get("article_release")), None) or {}
    return {"article_id": aid, "units": units, "completeness": analyze_completeness(envelope),
            "generation": {"state": rel.get("generation_state"), "missing_metadata": rel.get("missing_metadata") or [],
                           "findings": [{**f, "responsible_component": PIPELINE_OWNER, "recommended_route": tx.UPSTREAM}
                                        for f in rel.get("article_findings") or []]}}


def detect_patterns(article_analyses: list[dict], min_occurrences: int = 3) -> list[dict]:
    """E6 systematic-pattern candidates: the same (pattern, suspected origin) in >= min_occurrences distinct
    articles, plus hidden event loss reported by pipeline_completeness. Candidates only: no Loop 2 execution."""
    groups: dict[tuple, dict] = defaultdict(lambda: {"articles": set(), "members": [], "codes": set(),
                                                     "categories": set()})
    for art in article_analyses:
        for u in art["units"]:
            for e in u["errors"]:
                if e["systematic_pattern"]:
                    g = groups[(e["systematic_pattern"], e["suspected_origin"])]
                    g["articles"].add(u["article_id"])
                    g["members"].append(u["packet_id"])
                    g["codes"].add(e["error_code"])
                    g["categories"].add(e["taxonomy_category"])
        comp = art.get("completeness") or {}
        if comp.get("hidden_event_loss"):
            g = groups[("hidden_event_loss", ",".join(comp.get("drop_stages") or []) or "unknown")]
            g["articles"].add(art["article_id"])
            g["members"].extend(u["packet_id"] for u in art["units"])
            g["codes"].add("hidden_event_loss")
            g["categories"].add("E2")
    out = []
    for (pat, origin), g in sorted(groups.items()):
        if len(g["articles"]) >= min_occurrences:
            out.append({"pattern_id": _uid("p", pat, origin, *sorted(g["articles"])), "pattern": pat,
                        "category": "E6", "base_categories": sorted(g["categories"]), "suspected_origin": origin,
                        "error_codes": sorted(g["codes"]), "n_articles": len(g["articles"]),
                        "articles": sorted(g["articles"], key=lambda x: (len(x), x)), "members": g["members"],
                        "route": tx.LOOP2, "status": "candidate (Loop 2 not implemented)"})
    return out


def correction_failure_patterns(outcomes: list[dict], min_occurrences: int = 3) -> list[dict]:
    """E6 'repeated unsuccessful correction': the same targeted error code left unresolved by Loop 1 (no progress,
    budget used up, integrity violation) in >= min_occurrences articles. Candidates only."""
    groups: dict[str, set] = defaultdict(set)
    for o in outcomes:
        if o.get("stop_reason") in ("no_progress", "budget_exhausted", "integrity_violation"):
            for c in o.get("targeted_codes") or []:
                groups[c].add(str(o["article_id"]))
    return [{"pattern_id": _uid("pc", c, *sorted(a)), "pattern": "repeated_unsuccessful_correction", "category": "E6",
             "base_categories": [tx.lookup(c)["category"]], "suspected_origin": "originating_model",
             "error_codes": [c], "n_articles": len(a), "articles": sorted(a), "members": [],
             "route": tx.LOOP2, "status": "candidate (Loop 2 not implemented)"}
            for c, a in sorted(groups.items()) if len(a) >= min_occurrences]
