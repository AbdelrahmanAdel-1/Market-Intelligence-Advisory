"""
Component D - Feedback Decision Engine (architecture Figure 3, Feedback Layer section 3: confidence-based and
error-aware routing).

decision.py gives every evaluation unit exactly one evaluation status (PASS / REVIEW / REJECT). This module gives
every unit one PRIMARY ROUTE (where the work goes next) and any number of SECONDARY ROUTES (records that do not
change the current prediction, e.g. a Loop 2 pattern record). Routing never changes the evaluation status: a
REVIEW or REJECT unit is never promoted here; only a corrected prediction that passes G1-G8 again can PASS.

Primary-route priority (first rule that applies wins; documented in docs/nlp/evaluation_layer/README.md):
  P1 terminal_reject      decision REJECT, or a blocking terminal / unrecoverable error (E5, not correctable), or
                          any blocking finding (error or uncertainty) with the correction budget used up
  P2 upstream_component   a blocking finding whose origin is upstream (generation infrastructure, Entity Layer,
                          reference data, Laya, data and temporal alignment): that component corrects first
  P3 upstream_component   an incomplete evaluation without errors, or no article text to correct from: the owner of the
                          missing input supplies it
  P4 loop1_correction     every remaining blocking finding is for the originating model, the evidence is available, the
                          budget is not used up and the model supports correction
     upstream_component   ... same, but the model has no correction interface: pending with its owner
  No route needs a person (v1.7).
  P5 approved_deterministic  PASS unit to which an approved deterministic transformation was applied (v0.8 abs())
  P6 informational_log    PASS unit (observations only)
Secondary routes: loop1_correction (deferred) behind P2/P3, loop2_pattern_record for E6 pattern members and hidden
event loss, informational_log for non-blocking observations.
"""
from __future__ import annotations

from typing import Any

from egx_mi.nlp.evaluation_layer import taxonomy as tx
from egx_mi.nlp.evaluation_layer.error_analysis import _uid, detect_patterns

ROUTING_VERSION = "routing-policy-v1.3.0"

PRIORITY = [
    {"rule": "P1", "route": tx.TERMINAL, "condition": "decision REJECT, or blocking terminal/unrecoverable error, or "
                                                      "blocking errors with the correction budget used up"},
    {"rule": "P2", "route": tx.UPSTREAM, "condition": "blocking error with an upstream origin (prerequisite)"},
    {"rule": "P3", "route": tx.UPSTREAM, "condition": "incomplete evaluation, or the article text is missing"},
    {"rule": "P4", "route": tx.LOOP1, "condition": "all blocking errors model-correctable, evidence available, budget "
                                                   "left, originating model supports correction"},
    {"rule": "P4b", "route": tx.UPSTREAM, "condition": "as P4 but the originating model has no correction capability"},
    {"rule": "P5", "route": tx.DETERMINISTIC, "condition": "PASS with an approved deterministic transformation"},
    {"rule": "P6", "route": tx.INFO, "condition": "PASS, observations only"},
]
APPROVED_TRANSFORMS = {"normalized": "v0.8 signed-to-unsigned sentiment intensity (abs) after validation"}


def capability(cfg: dict | None, model: str | None) -> dict[str, Any]:
    caps = ((cfg or {}).get("feedback_layer") or {}).get("correction_capabilities") or {}
    c = caps.get(model) if model else None
    if c is None:
        return {"model": model, "supports_correction": False, "reason": "no declared correction capability"}
    return {"model": model, **c}


def route_unit(analysis: dict, *, cfg: dict | None = None, attempts_used: int = 0,
               evidence_available: bool = True, patterns: list[dict] | None = None,
               completeness: dict | None = None, article_findings: list[dict] | None = None) -> dict[str, Any]:
    max_att = int(((cfg or {}).get("decision") or {}).get("max_correction_attempts", 2))
    blocking = [e for e in analysis["errors"] if e["blocking"] or e["terminal"]]
    dec = analysis["decision"]
    cap = capability(cfg, analysis.get("originating_model"))
    checks = {"decision_review": dec == "REVIEW", "no_terminal_error": not any(e["terminal"] for e in blocking),
              "budget_left": attempts_used < max_att, "evidence_available": bool(evidence_available),
              "model_supports_correction": bool(cap.get("supports_correction")),
              "all_blocking_model_correctable": bool(blocking) and all(e["recommended_route"] == tx.LOOP1
                                                                       for e in blocking)}
    secondary: list[dict] = []
    deferred_loop1 = [e["error_code"] for e in blocking if e["recommended_route"] == tx.LOOP1]

    def out(route, rule, reason):
        for o in analysis["observations"]:
            secondary.append({"route": tx.INFO, "reason": f"observation {o['flag']}", "flag": o["flag"]})
        for p in patterns or []:
            if analysis["packet_id"] in p["members"]:
                secondary.append({"route": tx.LOOP2, "reason": f"E6 pattern {p['pattern']}",
                                  "pattern_id": p["pattern_id"]})
        for f in article_findings or []:         # events that are missing from the output: not this unit's error
            secondary.append({"route": tx.UPSTREAM, "reason": f["message"], "codes": [f["code"]],
                              "article_level": True})
        if completeness and completeness.get("hidden_event_loss"):
            secondary.append({"route": tx.LOOP2, "reason": "hidden event loss reported by pipeline_completeness",
                              "pattern": "hidden_event_loss"})
        return {"routing_id": _uid("rt", analysis["analysis_id"], attempts_used), "routing_version": ROUTING_VERSION,
                "article_id": analysis["article_id"], "packet_id": analysis["packet_id"],
                "unit_key": analysis["unit_key"], "evaluation_id": analysis["evaluation_id"], "decision": dec,
                "decision_unchanged": True, "primary_route": route, "route_label": tx.ROUTES[route],
                "priority_rule": rule, "reason": reason, "secondary_routes": secondary,
                "loop1_eligible": route == tx.LOOP1, "eligibility_checks": checks,
                "correction_targets": [e["error_code"] for e in blocking] if route == tx.LOOP1 else [],
                "blocking_codes": sorted({e["error_code"] for e in blocking}),
                "finding_types": sorted({e["finding_type"] for e in blocking}),
                "evidence": [{"error_code": e["error_code"], "why": e["supporting_evidence"][:2]} for e in blocking],
                "originating_model": analysis.get("originating_model"), "correction_capability": cap,
                "attempts_used": attempts_used, "max_attempts": max_att}

    if dec == "REJECT" or any(e["terminal"] for e in blocking):
        codes = sorted({e["error_code"] for e in blocking if e["terminal"]}) or [analysis.get("reason_type")]
        return out(tx.TERMINAL, "P1", f"terminal: {', '.join(str(c) for c in codes)}")
    if dec != "PASS" and attempts_used >= max_att:
        return out(tx.TERMINAL, "P1", f"correction budget used up ({attempts_used}/{max_att})")
    if dec == "PASS" and not blocking:
        if analysis.get("intensity_transform_status") in APPROVED_TRANSFORMS:
            return out(tx.DETERMINISTIC, "P5", APPROVED_TRANSFORMS[analysis["intensity_transform_status"]])
        return out(tx.INFO, "P6", "PASS: released to Level 2; observations recorded")
    up = [e for e in blocking if e["recommended_route"] == tx.UPSTREAM]
    if up:
        if deferred_loop1:
            secondary.append({"route": tx.LOOP1, "reason": "deferred until the upstream prerequisite is resolved",
                              "codes": deferred_loop1})
        comps = sorted({e["responsible_component"] for e in up})
        return out(tx.UPSTREAM, "P2", f"upstream prerequisite: {', '.join(comps)}")
    if not blocking:      # REVIEW without errors: a mandatory guardrail could not be evaluated
        return out(tx.UPSTREAM, "P3", "incomplete evaluation: " + str(analysis.get("reason_type")))
    if not evidence_available:
        return out(tx.UPSTREAM, "P3", "the evidence needed for a correction is not available")
    if not cap.get("supports_correction"):
        return out(tx.UPSTREAM, "P4b", f"originating model {analysis.get('originating_model')!r} has no correction "
                                       f"capability ({cap.get('reason') or cap.get('interface')})")
    return out(tx.LOOP1, "P4", "model-correctable: " + ", ".join(sorted({e["error_code"] for e in blocking})))


def route_article(article_analysis: dict, *, cfg: dict | None = None, attempts_used: int = 0,
                  evidence_available: bool = True, patterns: list[dict] | None = None) -> list[dict]:
    comp = article_analysis.get("completeness")
    return [route_unit(u, cfg=cfg, attempts_used=attempts_used, evidence_available=evidence_available,
                       patterns=patterns, completeness=comp if i == 0 else None,
                       article_findings=(article_analysis.get("generation") or {}).get("findings") if i == 0 else None)
            for i, u in enumerate(article_analysis["units"])]


def route_batch(article_analyses: list[dict], *, cfg: dict | None = None,
                attempts_used: dict | None = None, evidence_available: dict | None = None
                ) -> tuple[list[dict], list[dict]]:
    """Route many articles at once: E6 pattern candidates are detected over the whole batch first and attached
    to their member units as secondary loop2_pattern_record routes (the primary route is unchanged)."""
    n = int(((cfg or {}).get("feedback_layer") or {}).get("min_pattern_occurrences", 3))
    patterns = detect_patterns(article_analyses, n)
    routes = []
    for a in article_analyses:
        routes += route_article(a, cfg=cfg, attempts_used=(attempts_used or {}).get(a["article_id"], 0),
                                evidence_available=(evidence_available or {}).get(a["article_id"], True),
                                patterns=patterns)
    return routes, patterns


def policy_document() -> dict[str, Any]:
    """routing_policy.json (deliverable)."""
    return {"routing_version": ROUTING_VERSION, "taxonomy_version": tx.TAXONOMY_VERSION,
            "routes": {r: {"label": lbl, "action": None} for r, lbl in tx.ROUTES.items()},
            "priority": PRIORITY, "approved_deterministic_transforms": APPROVED_TRANSFORMS,
            "evaluation_status_is_never_changed_by_routing": True,
            "notes": ["E6 is secondary only (pattern records); Loop 2 is not executed",
                      ("a G4 disagreement is advisory: it never causes REVIEW, REJECT or a correction request (v1.6)"),
                      ("a unit that is still REVIEW after decision.max_correction_attempts completed attempts is REJECT, "
                       "and its article is not released; an answer that brings no correction is not an attempt"),
                      "no route waits for a person (v1.7)",
                      "legacy_* compatibility notes are kept in the analysis and create no route",
                      "G5 is disabled", "G6 threshold is provisional and uncalibrated"]}
