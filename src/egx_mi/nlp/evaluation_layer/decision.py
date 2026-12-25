"""
Deterministic decision engine: Guardrail results -> exactly one of PASS / REVIEW / REJECT.

Rules, applied in order (architecture Figure 3; parameters in config `decision:`):
1. REJECT (invalid_data)          a blocking error is unrecoverable: its class is in
                                  unrecoverable_error_classes (E5 data & temporal), its code is in
                                  unrecoverable_error_codes, or it is marked not correctable.
2. REJECT (unresolved_prediction) only recoverable blocking errors remain, but the packet has
                                  already used the correction budget (attempt_count >= max).
3. REVIEW (recoverable_error)     only recoverable blocking errors, budget not used up.
4. REVIEW (incomplete_evaluation) no errors, but a mandatory guardrail could not be evaluated
                                  (input missing). Not evaluated is never treated as passed.
5. PASS                           every mandatory guardrail passed, flagged or was not applicable.

Confidence never overrides a failed mandatory guardrail: G6 is just one more mandatory check.
NOT_APPLICABLE and DISABLED results (G5 while deferred) are never mandatory, never block and are never
counted as passed. G4 (LLM-Laya disagreement, Laya aggregation disagreement) only flags.
The evaluation unit is one packet (event x company): an error in one event or company does not change the
decision of another unit of the same article, except article-level input errors (invalid JSON, truncation,
article_id mismatch, a record outside the Direct-only scope) that every packet of the article carries.
Blocking = a FAIL in a mandatory guardrail, plus G4 when conflict_blocks_pass is true.
"""
from __future__ import annotations

from egx_mi.nlp.evaluation_layer.contracts import (MISSING_INFORMATION, UNCERTAIN, Decision, ErrorItem, GuardrailResult,
                                                   GuardrailStatus as S)

_SEV_ORDER = {"minor": 0, "major": 1, "critical": 2}


def blocking_errors(results: list[GuardrailResult], cfg: dict) -> list[ErrorItem]:
    g4_blocks = cfg["guardrails"]["G4_independent_signals"].get("conflict_blocks_pass", False)
    out = []
    for r in results:
        if r.status == S.FAIL and (r.mandatory or (r.guardrail == "G4" and g4_blocks)):
            out.extend(r.errors)
        else:            # an explicit uncertainty finding blocks whatever the guardrail (G4 itself never fails)
            out.extend(e for e in r.errors if e.finding_type != "error")
    return out


def is_unrecoverable(e: ErrorItem, cfg: dict) -> bool:
    d = cfg["decision"]
    return (not e.correctable) or e.error_class in (d.get("unrecoverable_error_classes") or []) \
        or e.code in (d.get("unrecoverable_error_codes") or [])


def max_severity(errors: list[ErrorItem]):
    return max((e.severity for e in errors), key=_SEV_ORDER.get) if errors else None


def decide(results: list[GuardrailResult], attempt_count: int, cfg: dict) -> tuple[Decision, str, str | None]:
    """Return (decision, human-readable reason, reason_type)."""
    d = cfg["decision"]
    blocking = blocking_errors(results, cfg)
    fatal = [e for e in blocking if is_unrecoverable(e, cfg)]
    if fatal:
        codes = sorted({e.code for e in fatal})
        return Decision.REJECT, f"unrecoverable: {', '.join(codes)}", "invalid_data"
    if blocking:
        codes = sorted({e.code for e in blocking})
        kinds = {e.finding_type for e in blocking}
        if "error" not in kinds:             # never a REJECT: nothing is confirmed wrong
            kind = UNCERTAIN if UNCERTAIN in kinds else MISSING_INFORMATION
            return Decision.REVIEW, f"{kind.replace('_', ' ')}: {', '.join(codes)}", kind
        if attempt_count >= d["max_correction_attempts"]:
            return (Decision.REJECT,
                    f"persistent errors after {attempt_count} correction attempts: {', '.join(codes)}",
                    "unresolved_prediction")
        return Decision.REVIEW, f"recoverable: {', '.join(codes)}", "recoverable_error"
    missing = [r.guardrail for r in results if r.mandatory and r.status == S.NOT_EVALUATED]
    if missing:
        return Decision.REVIEW, f"mandatory guardrail not evaluated: {', '.join(missing)}", "incomplete_evaluation"
    return Decision.PASS, "all mandatory guardrails satisfied", None


def enters_level2(decision: Decision, cfg: dict) -> bool:
    if decision == Decision.PASS:
        return True
    return decision == Decision.REVIEW and bool(cfg["decision"].get("allow_review_to_level2"))
