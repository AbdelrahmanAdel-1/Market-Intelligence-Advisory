"""The four feedback schemas and the NLP Level 1 response contract (JSON Schema, single source).

  01 Unified Guardrail Output        every guardrail G1-G8, one object per guardrail and evaluation unit
  02 Evaluation Feedback             one per REVIEW article, after the taxonomy and before routing
  03 Immediate Correction Feedback   one ticket per REVIEW article, sent to NLP Level 1
  04 Long-term Improvement Feedback  one record per REVIEW article (append-only revisions), input of Components G and H
  NLP correction response            what NLP Level 1 returns for a ticket

docs/nlp/evaluation_layer/schemas/v1.4/*.schema.json are written from here (python -m
egx_mi.nlp.evaluation_layer.unified_schemas <dir>); a test keeps both equal. ``validate`` needs no dependency and
supports exactly the JSON Schema keywords used below.

evaluation_id, feedback_id, ticket_id and lineage_id connect the schemas: 01 -(evaluation_id)-> 02 -(feedback_id)-> 03
and 04; lineage_id = one article output of one model, the scope of the correction budget.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.4"
GUARDRAIL_STATUSES = ("PASSED", "FAILED", "WARNING", "SKIPPED", "NOT_APPLICABLE", "ERROR")
CATEGORIES = ("E1", "E2", "E3", "E4", "E5", "E6")
BUCKETS = {"E1": "STRUCTURAL", "E2": "ENTITY", "E3": "SEMANTIC", "E4": "RELIABILITY", "E5": "DATA_TEMPORAL",
           "E6": "SYSTEMATIC"}
IMMEDIATE, LONG_TERM = "immediate_correction", "long_term_improvement"
PATHS = (IMMEDIATE, LONG_TERM)                      # exactly two; they are not mutually exclusive

# Ticket processing status = resolution status of the REVIEW article. Only RESOLVED can reach Level 2.
# v1.7 removed Human Review. The schemas are unchanged, so records written up to v1.6 stay readable, but the values
# PENDING_HUMAN_VERIFICATION, human_verification, HUMAN_VERIFICATION_REQUESTED, requested_ and
# recorded_human_verification are legacy: never produced, and refused in a new response (tickets.LEGACY_HUMAN).
PENDING, PENDING_HUMAN, RESOLVED, CLOSED_REJECTED, SUPERSEDED = (
    "PENDING", "PENDING_HUMAN_VERIFICATION", "RESOLVED", "CLOSED_REJECTED", "SUPERSEDED")
TICKET_STATUSES = (PENDING, PENDING_HUMAN, RESOLVED, CLOSED_REJECTED, SUPERSEDED)
OPEN_STATUSES = (PENDING, PENDING_HUMAN)
VERIFICATION_STATUSES = ("unverified", "human_verified", "human_rejected")

# Internal action types (what a finding needs). They replace the v1.2 routes R1-R7 inside the immediate path.
ACTION_TYPES = ("recover_generation_metadata", "reprocess_failed_generation", "recover_lost_events",
                "resolve_reference_data", "refresh_upstream_record",
                "same_model_correction", "human_verification")
RESPONSE_STATUSES = ("RESOLVED", "PARTIALLY_RESOLVED", "UNRESOLVED", "FAILED", "HUMAN_VERIFICATION_REQUESTED")
RESPONSE_ACTIONS = ("recovered_generation_metadata", "inspected_generation_logs", "recovered_events",
                    "resolved_reference_data", "deterministic_correction",
                    "reassessed_prediction", "same_model_inference", "requested_human_verification",
                    "recorded_human_verification", "no_action")


def _s(**kw) -> dict:
    return {"type": "string", **kw}


def _arr(items: dict | None = None, **kw) -> dict:
    return {"type": "array", "items": items or {}, **kw}


def _obj(props: dict, required: tuple | list | None = None, **kw) -> dict:
    return {"type": "object", "properties": props, "required": list(props if required is None else required), **kw}


TXT, NUL, ANY = _s(minLength=1), {"type": ["string", "null"]}, {}
STRS, INT0 = _arr(_s()), {"type": "integer", "minimum": 0}
VER = {"const": SCHEMA_VERSION}
CAT, BUCKET = {"enum": list(CATEGORIES)}, {"enum": list(BUCKETS.values())}
GUARD = {"enum": [f"G{i}" for i in range(1, 9)]}

GUARDRAIL_OUTPUT = _obj({
    "article_id": TXT, "evaluation_id": TXT, "evaluation_unit_id": TXT, "guardrail_id": GUARD,
    "status": {"enum": list(GUARDRAIL_STATUSES)}, "reason": TXT, "evidence": STRS, "blocking": {"type": "boolean"},
    "findings": _arr(_obj({
        "finding_type": {"enum": ["error", "material_uncertainty", "missing_information", "observation",
                                  "not_evaluated"]},
        "code": TXT, "error_category": {"enum": [*CATEGORIES, None]}, "severity": NUL, "affected_field": NUL,
        "message": _s(), "blocking": {"type": "boolean"}, "correctable": {"type": ["boolean", "null"]}})),
    "metrics": {"type": "object"}, "schema_version": VER}, additionalProperties=False)

FINDING = _obj({
    "finding_id": TXT, "error_code": TXT, "error_category": CAT, "feedback_bucket": BUCKET, "guardrail_id": GUARD,
    "evaluation_unit_ids": STRS, "finding_type": TXT, "error_origin": TXT, "severity": TXT, "certainty": TXT,
    "recoverability": TXT, "affected_fields": STRS, "evidence": STRS, "reason": TXT, "required_action": TXT,
    "action_type": {"enum": list(ACTION_TYPES)}, "resolution_status": {"enum": [PENDING, PENDING_HUMAN]},
    "constraints": STRS})

_FEEDBACK_CORE = {
    "feedback_id": TXT, "evaluation_id": TXT, "lineage_id": TXT, "article_id": TXT}

EVALUATION_FEEDBACK = _obj({
    **_FEEDBACK_CORE, "evaluation_unit_ids": _arr(_s()),
    "evaluation_units": _arr(_obj({"evaluation_unit_id": TXT, "decision": {"enum": ["PASS", "REVIEW", "REJECT"]}})),
    "original_prediction_id": TXT, "decision": {"const": "REVIEW"},
    "error_categories": _arr(CAT, minItems=1), "error_codes": _arr(_s(), minItems=1),
    "feedback_buckets": _arr(BUCKET, minItems=1), "failed_guardrails": _arr(GUARD, minItems=1),
    "warning_guardrails": _arr(GUARD), "error_origins": STRS, "severity": TXT, "certainty": TXT, "recoverability": STRS,
    "findings": _arr(FINDING, minItems=1), "evidence": STRS, "reasons": _arr(_s(), minItems=1),
    "required_actions": _arr(_s(), minItems=1), "constraints": STRS, "timestamp": TXT, "schema_version": VER})

IMMEDIATE_CORRECTION = _obj({
    **_FEEDBACK_CORE, "ticket_id": TXT, "article_text": _s(), "article_context": {"type": "object"},
    "poc_company_universe": _arr(TXT, minItems=1), "original_prediction": ANY, "current_prediction": ANY,
    "original_generation_metadata": {"type": "object"}, "error_categories": _arr(CAT, minItems=1),
    "error_codes": _arr(_s(), minItems=1), "feedback_buckets": _arr(BUCKET, minItems=1),
    "failed_guardrails": _arr(GUARD, minItems=1), "findings": _arr(FINDING, minItems=1), "evidence": STRS,
    "reasons": _arr(_s(), minItems=1), "required_actions": _arr(_s(), minItems=1), "constraints": STRS,
    "action_types": _arr({"enum": list(ACTION_TYPES)}, minItems=1), "attempt_count": INT0, "max_attempts": INT0,
    "upstream_resolution_count": INT0, "processing_status": {"enum": list(TICKET_STATUSES)}, "revision": INT0,
    "model_name": NUL, "model_version": NUL, "prompt_version": NUL, "timestamp": TXT, "schema_version": VER})

LONG_TERM_IMPROVEMENT = _obj({
    **_FEEDBACK_CORE, "ticket_id": TXT, "error_categories": _arr(CAT, minItems=1),
    "error_codes": _arr(_s(), minItems=1), "feedback_buckets": _arr(BUCKET, minItems=1),
    "responsible_guardrails": _arr(GUARD, minItems=1), "error_origins": STRS, "findings": _arr(FINDING, minItems=1),
    "original_prediction": ANY, "original_evaluation_results": _arr({"type": "object"}, minItems=1), "evidence": STRS,
    "reasons": STRS, "severity": TXT, "certainty": TXT, "correction_history": _arr({"type": "object"}),
    "corrected_prediction": ANY, "reevaluation_results": {"type": ["object", "null"]},
    "final_decision": {"enum": ["PASS", "REVIEW", "REJECT"]}, "resolution_status": {"enum": list(TICKET_STATUSES)},
    "verification_status": {"enum": list(VERIFICATION_STATUSES)}, "model_name": NUL, "model_version": NUL,
    "prompt_version": NUL, "pipeline_version": TXT, "revision": INT0, "timestamp": TXT, "schema_version": VER})

NLP_RESPONSE = _obj({
    "feedback_id": TXT, "ticket_id": TXT, "article_id": TXT, "lineage_id": TXT,
    "processing_status": {"enum": list(RESPONSE_STATUSES)}, "inference_performed": {"type": "boolean"},
    "actions_performed": _arr({"enum": list(RESPONSE_ACTIONS)}, minItems=1),
    "updated_prediction": ANY, "updated_generation_metadata": {"type": ["object", "null"]},
    "resolved_findings": STRS, "unresolved_findings": STRS,
    "resolution_evidence": _arr(_obj({"source": TXT, "detail": TXT})),
    "attempt_history": _arr({"type": "object"}), "model_name": NUL, "model_version": NUL, "prompt_version": NUL,
    "context_max_published_at": NUL, "human_verification": {
        "type": ["object", "null"], "required": ["verified_by", "verdict"], "properties": {
            "verified_by": TXT, "verdict": {"enum": ["confirmed", "rejected", "uncertain"]}, "note": _s()}},
    "provenance": {"type": ["object", "null"]}, "timestamp": TXT, "schema_version": VER},
    required=("feedback_id", "ticket_id", "article_id", "lineage_id", "processing_status", "inference_performed",
              "actions_performed", "resolved_findings", "unresolved_findings", "resolution_evidence", "schema_version"),
    additionalProperties=False)

SCHEMAS = {"01_unified_guardrail_output": GUARDRAIL_OUTPUT, "02_evaluation_feedback": EVALUATION_FEEDBACK,
           "03_immediate_correction_feedback": IMMEDIATE_CORRECTION,
           "04_long_term_improvement_feedback": LONG_TERM_IMPROVEMENT, "nlp_correction_response": NLP_RESPONSE}
_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None), "integer": int,
          "number": (int, float)}


def _is(value: Any, name: str) -> bool:
    return isinstance(value, _TYPES[name]) and not (name in ("integer", "number") and isinstance(value, bool))


def validate(value: Any, schema: dict, path: str = "$") -> list[str]:
    """Problems of ``value`` against one of the schemas above ([] = valid)."""
    if "const" in schema and value != schema["const"]:
        return [f"{path}: {value!r} is not {schema['const']!r}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{path}: {value!r} is not one of {schema['enum']}"]
    types = schema.get("type")
    if types is not None and not any(_is(value, t) for t in ([types] if isinstance(types, str) else types)):
        return [f"{path}: expected {types}, got {type(value).__name__}"]
    if "anyOf" in schema and all(validate(value, s, path) for s in schema["anyOf"]):
        return [f"{path}: matches none of the allowed forms"]
    out = []
    if isinstance(value, dict):
        props = schema.get("properties") or {}
        out += [f"{path}: missing {k!r}" for k in schema.get("required") or [] if k not in value]
        if schema.get("additionalProperties") is False:
            out += [f"{path}: unknown field {k!r}" for k in value if k not in props]
        for k, s in props.items():
            if k in value:
                out += validate(value[k], s, f"{path}.{k}")
    elif isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            out.append(f"{path}: fewer than {schema['minItems']} item(s)")
        if schema.get("items"):
            for i, v in enumerate(value):
                out += validate(v, schema["items"], f"{path}[{i}]")
    elif isinstance(value, str) and len(value) < schema.get("minLength", 0):
        out.append(f"{path}: empty")
    elif _is(value, "number") and value < schema.get("minimum", value):
        out.append(f"{path}: {value} below {schema['minimum']}")
    elif _is(value, "number") and value > schema.get("maximum", value):
        out.append(f"{path}: {value} above {schema['maximum']}")
    return out


def check(value: dict, name: str) -> dict:
    """Return ``value``, or raise: the layer never stores or delivers an object that breaks its own schema."""
    problems = validate(value, SCHEMAS[name])
    if problems:
        raise ValueError(f"{name}: {'; '.join(problems[:5])}")
    return value


def document(name: str) -> dict:
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": f"egx-evaluation-layer/v1.4/{name}",
            "title": name.replace("_", " "), **SCHEMAS[name]}


def write_documents(directory: str | Path) -> list[str]:
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    for name in SCHEMAS:
        (out / f"{name}.schema.json").write_text(json.dumps(document(name), indent=2) + "\n", encoding="utf-8",
                                                 newline="\n")
    return sorted(SCHEMAS)


if __name__ == "__main__":
    print(write_documents(sys.argv[1]))
