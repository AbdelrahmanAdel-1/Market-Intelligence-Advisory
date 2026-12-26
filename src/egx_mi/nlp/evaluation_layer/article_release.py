"""Article-level release protection (v1.2). Three separate concepts:

  unit decision      PASS / REVIEW / REJECT of one evaluation unit (decision.py); never changed here
  article decision   REVIEW while any unit or article-level finding is unresolved; otherwise PASS when at least one
                     unit passed, else REJECT. An article that is still not resolved after the allowed correction
                     attempts is REJECT as a whole
  Level 2 release    released | held | none. A PASS unit is held while its article is in REVIEW

A REJECT unit with a fatal integrity error (duplicate, look-ahead) is terminal: it is never released and does not hold
the other units. A unit rejected because its corrections were used up rejects the article: nothing of it is released. Used by the pipeline and, after corrections, by Loop 1.
"""
from __future__ import annotations

from typing import Any

RELEASED, HELD, NONE = "released", "held", "none"


def article_release(units: list[dict], generation: dict | None, cfg: dict, attempts_used: int = 0) -> dict[str, Any]:
    """``units``: [{unit_key, decision, codes, reason, unresolved}] of ONE article output. ``unresolved``: a REJECT that
    comes from unsuccessful corrections, not from a fatal error."""
    policy = cfg["decision"]
    findings = list((generation or {}).get("findings") or [])
    g1 = cfg["guardrails"]["G1_schema"].get("generation_completeness") or {}
    if g1.get("event_loss_policy", "hold") != "hold" or (generation or {}).get("state") in (
            "failed_generation", "complete_event_loss", "empty_unverified"):
        findings = []                       # an empty output: the finding is an error of its article-level unit
    open_units = [u for u in units if u["decision"] == "REVIEW" or u.get("unresolved")]
    rejected = any(u.get("unresolved") for u in units) or (
        bool(open_units or findings) and attempts_used >= int(policy["max_correction_attempts"]))
    passed = [u["unit_key"] for u in units if u["decision"] == "PASS"]
    decision = "REJECT" if rejected else "REVIEW" if open_units or findings else "PASS" if passed else "REJECT"
    protect = policy.get("article_release_protection", True) and not policy.get("allow_review_to_level2")
    held = passed if rejected or (protect and decision == "REVIEW") else []     # never released after a rejection
    reasons = [{"unit_key": u["unit_key"], "codes": u["codes"], "reason": u["reason"]} for u in open_units] + \
              [{"unit_key": None, "codes": [f["code"]], "reason": f["message"]} for f in findings]
    return {"article_decision": decision, "level2_status": NONE if rejected else HELD if held else RELEASED if passed else NONE,
            "held_units": held, "hold_reasons": reasons, "article_findings": findings,
            "rejected_after_corrections": rejected, "generation_state": (generation or {}).get("state"),
            "missing_metadata": (generation or {}).get("missing_metadata") or []}
