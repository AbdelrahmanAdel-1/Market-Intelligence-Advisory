"""The two official EXTERNAL output contracts of the Evaluation & Feedback Layer (JSON Schema, single source).

  nlp_level1_feedback          one packet per REVIEW article, for NLP Level 1        (serializer: feedback_export.py)
  nlp_level2_approved_output   one record per released event-company unit, Level 2   (serializer: level2_export.py)

They are deliberately apart from the internal schemas 01-04 (unified_schemas.py), which keep the ids, attempts, versions
and timestamps. In the feedback packet error_categories / error_category hold the category NAMES (STRUCTURAL, ENTITY, ...),
the values of the internal feedback_buckets / feedback_bucket; the internal error_categories hold the codes E1-E6. docs/nlp/evaluation_layer/schemas/external/v1.0/*.schema.json are written from here (python -m
egx_mi.nlp.evaluation_layer.external_schemas <dir>); a test keeps both equal."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .unified_schemas import (
    ANY,
    BUCKET,
    BUCKETS,
    GUARD,
    INT0,
    NUL,
    STRS,
    TXT,
    _arr,
    _obj,
    _s,
    validate,
)

CONTRACT_VERSION = "1.0"
COMPONENTS = ("jais", "laya", "data_temporal_alignment", "evaluation_layer")
CLOSED = {"additionalProperties": False}
LABEL, UNIT = {"enum": ["positive", "negative", "neutral"]}, {"type": "number", "minimum": 0, "maximum": 1}

FEEDBACK_ITEM = _obj({
    "error_category": BUCKET, "guardrail": GUARD, "error_code": TXT, "event_index": {"type": ["integer", "null"], "minimum": 0},
    "company_id": NUL, "company_name": NUL, "affected_fields": STRS, "problem": TXT, "evidence": STRS,
    "required_action": TXT}, **CLOSED)

NLP_LEVEL1_FEEDBACK = _obj({
    "article_id": TXT, "article_text": _s(),
    "article_context": _obj({k: NUL for k in ("published_at", "effective_trade_date", "source", "url")}, **CLOSED),
    "prediction_to_correct": ANY, "error_categories": _arr(BUCKET, minItems=1),
    "feedback": _arr(FEEDBACK_ITEM, minItems=1),
    # one component: its name. Several: {component: [positions in feedback]}, so every finding has exactly one owner.
    "responsible_component": {"anyOf": [{"enum": list(COMPONENTS)}, {
        "type": "object", "properties": {c: _arr(INT0, minItems=1) for c in COMPONENTS}, **CLOSED}]}}, **CLOSED)

NLP_LEVEL2_APPROVED = _obj({
    **{k: TXT for k in ("article_id", "article_text", "source", "published_at", "effective_trade_date", "company_id",
                        "company_name", "ticker", "event_id", "event_type", "event_status", "time_horizon",
                        "impact_scope")},
    "event_sentiment": LABEL, "event_intensity": UNIT, "event_confidence": UNIT, "evidence": TXT,
    "article_sentiment": LABEL,
    "article_sentiment_probabilities": _obj({s: UNIT for s in LABEL["enum"]}, **CLOSED),
    "disagreement_flag": {"type": "boolean"},
    "disagreement_type": {"enum": ["none", "neutral_vs_directional", "opposite_direction"]},
    "evaluation_decision": {"const": "PASS"}}, **CLOSED)

EXTERNAL_SCHEMAS = {"nlp_level1_feedback": NLP_LEVEL1_FEEDBACK, "nlp_level2_approved_output": NLP_LEVEL2_APPROVED}
BUCKET_ORDER = tuple(BUCKETS.values())


def problems(value: dict, name: str) -> list[str]:
    return validate(value, EXTERNAL_SCHEMAS[name])


def document(name: str) -> dict:
    return {"$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": f"egx-evaluation-layer/external/v{CONTRACT_VERSION}/{name}", "title": name.replace("_", " "),
            **EXTERNAL_SCHEMAS[name]}


def write_documents(directory: str | Path) -> list[str]:
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    for name in EXTERNAL_SCHEMAS:
        (out / f"{name}.schema.json").write_text(json.dumps(document(name), indent=2) + "\n", encoding="utf-8",
                                                 newline="\n")
    return sorted(EXTERNAL_SCHEMAS)


if __name__ == "__main__":
    print(write_documents(sys.argv[1]))
