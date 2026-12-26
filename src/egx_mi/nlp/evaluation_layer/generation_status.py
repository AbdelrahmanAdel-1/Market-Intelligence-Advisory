"""Generation status and completeness of one extraction output (v1.2).

An empty events array may mean "the article has no event", "generation failed" or "every event was dropped inside the
extraction pipeline". The three are told apart only by metadata the pipeline supplies; nothing is inferred from its
absence. Envelope fields read: run_error, generation_status (success | failed | unknown), pipeline_completeness,
model_version, prompt_version. Contract: docs/nlp/evaluation_layer/INTEGRATION.md.

States
  success_with_events | success_with_events_completeness_unknown | success_empty | partial_event_loss |
  complete_event_loss | failed_generation | missing_prediction | empty_unverified | inconsistent_metadata
Findings of an EMPTY output belong to its article-level unit (G1). Findings of a NON-EMPTY output concern events that
are not there: they never change the decision of an emitted event, they hold the article's release.
"""
from __future__ import annotations

from typing import Any

from .contracts import MISSING_INFORMATION, UNCERTAIN
from .error_analysis import analyze_completeness

GENERATION_STATUSES = ("success", "failed", "unknown")
EMPTY_STATES = ("success_empty", "complete_event_loss", "failed_generation", "empty_unverified")
METADATA_FIELDS = ("generation_status", "model_version", "prompt_version", "pipeline_completeness")


def _finding(code: str, finding_type: str, message: str) -> dict[str, str]:
    return {"code": code, "finding_type": finding_type, "message": message}


def generation_state(envelope: dict | None, events: list | None) -> dict[str, Any]:
    """``events``: the parsed events array, None when the output is missing or unusable (G1 reports that itself)."""
    env = envelope if isinstance(envelope, dict) else {}
    comp = analyze_completeness(env)
    status = env.get("generation_status") if env.get("generation_status") in GENERATION_STATUSES else "unknown"
    run_error = env.get("run_error")
    failed = status == "failed" or bool(run_error)
    out: dict[str, Any] = {
        "state": None, "generation_status": "failed" if failed else status, "findings": [],
        "completeness": comp.get("classification") if comp["available"] else "unknown",
        "missing_metadata": [f for f in METADATA_FIELDS if env.get(f) in (None, "", "unknown")]}
    if events is None:
        return {**out, "state": "failed_generation" if failed else "missing_prediction"}
    n = len(events)
    corrected = env.get("correction_attempt") is not None        # a Loop 1 response: events removed on request
    find = out["findings"]
    if failed:
        why = f"run_error: {run_error}" if run_error else "generation_status = failed"
        if n:
            find.append(_finding("generation_metadata_inconsistent", MISSING_INFORMATION,
                                 f"generation is recorded as failed ({why}) but {n} event(s) were delivered"))
            return {**out, "state": "inconsistent_metadata"}
        find.append(_finding("generation_failed_empty_output", "error",
                             f"generation failed ({why}): the empty events array is not a 'no event' result"))
        return {**out, "state": "failed_generation"}
    if comp.get("failure_drops") or comp.get("undetermined_drops"):
        lost = comp["failure_drops"] or comp["undetermined_drops"]
        sure = bool(comp["failure_drops"]) and comp["metadata_source"] == "production"
        find.append(_finding("event_extraction_loss", "error" if sure else UNCERTAIN,
                             f"{lost} candidate event(s) dropped inside the extraction pipeline "
                             f"({', '.join(comp['drop_reasons'])}; metadata: {comp['metadata_source']})"))
        return {**out, "state": "partial_event_loss" if n else "complete_event_loss"}
    problem = None
    if comp.get("invalid_metadata"):
        problem = f"invalid pipeline_completeness: {'; '.join(comp['invalid_metadata'])}"
    elif comp["available"] and not corrected:
        unaccounted = comp["candidate_events"] - comp["emitted_events"] - len(comp["dropped"])
        if comp["emitted_events"] != n:
            problem = f"pipeline_completeness reports {comp['emitted_events']} emitted event(s), the output has {n}"
        elif unaccounted > 0:
            problem = f"{unaccounted} candidate event(s) are neither emitted nor listed as dropped"
        elif not n and comp["metadata_source"] != "production":
            problem = "completeness was rebuilt offline: it cannot certify an empty result"
    if n:
        if problem:
            find.append(_finding("generation_metadata_inconsistent", MISSING_INFORMATION, problem))
            return {**out, "state": "inconsistent_metadata"}
        return {**out, "state": "success_with_events" if comp["available"] else
                "success_with_events_completeness_unknown"}
    if corrected or (comp["available"] and not problem):
        return {**out, "state": "success_empty"}
    find.append(_finding("generation_status_unverified", MISSING_INFORMATION, "empty events array: " + (
        problem or "no pipeline_completeness metadata shows whether the article has no event, generation failed or "
                   "events were dropped")))
    return {**out, "state": "empty_unverified"}
