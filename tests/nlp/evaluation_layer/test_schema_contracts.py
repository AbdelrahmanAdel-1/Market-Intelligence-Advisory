"""Every report the pipeline emits (Direct, Indirect scope-level, Laya-only, failures) validates against the
published JSON Schema, and the schema version matches the code."""
import json
from pathlib import Path

import pytest

from el_helpers import make_article, make_event, packets_for
from egx_mi.nlp.evaluation_layer.contracts import SCHEMA_VERSION
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets

jsonschema = pytest.importorskip("jsonschema")
SCHEMAS = Path(__file__).resolve().parents[3] / "docs" / "nlp" / "evaluation_layer" / "schemas"


def _schema(name):
    return json.loads((SCHEMAS / name).read_text(encoding="utf-8"))


def test_schema_version_matches_code():
    assert _schema("guardrail_evaluation_report.schema.json")["properties"]["schema_version"]["const"] == SCHEMA_VERSION


def test_reports_validate(cfg, ctx):
    schema = _schema("guardrail_evaluation_report.schema.json")
    ups = {"relevance_score": 4, "scope": "market"}
    cbe = "قرر البنك المركزي المصري رفع سعر الفائدة بواقع 200 نقطة أساس"
    packets = (packets_for()
               + packets_for(make_event(confidence=7))
               + packets_for(output={"events": []})
               + packets_for(output='{"events": [')
               + packets_for(make_event(event_type="other", evidence_text=cbe, affected_companies=[]),
                             article=make_article(article_id="I9", article_text="خبر\n" + cbe, company_ids=[]),
                             news_origin="indirect", upstream=dict(ups, article_id="I9"))
               + packets_for(news_origin=None))
    reps = evaluate_packets(packets, cfg, ctx)
    assert {r.record_kind for r in reps} == {"event_company", "event_scope", "article_sentiment"}
    for r in reps:
        jsonschema.validate(json.loads(json.dumps(r.to_dict(), default=str)), schema)
        assert next(g for g in r.results if g.guardrail == "G5").status.value == "disabled"


def test_packets_validate(cfg):
    schema = _schema("prediction_packet.schema.json")
    registry_schema = _schema("guardrail_evaluation_report.schema.json")
    from referencing import Registry, Resource
    reg = Registry().with_resource(registry_schema["$id"].rsplit("/", 1)[-1],
                                   Resource.from_contents(registry_schema))
    reg = reg.with_resource(registry_schema["$id"], Resource.from_contents(registry_schema))
    validator = jsonschema.Draft202012Validator(schema, registry=reg)
    for p in packets_for() + packets_for(news_origin="indirect", upstream={"relevance_score": 3, "scope": "sector"}):
        validator.validate(json.loads(json.dumps(p.to_dict() if hasattr(p, "to_dict") else p.__dict__, default=str)))
