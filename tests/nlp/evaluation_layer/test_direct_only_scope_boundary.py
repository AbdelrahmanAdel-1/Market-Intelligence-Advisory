"""Direct-only scope boundary (v0.6): the removed Indirect News path cannot enter the active PoC.

These are boundary tests only: unsupported records are rejected explicitly (G1 unsupported_news_scope, REJECT,
audited, never in Level 2) and legacy Indirect configuration fails to load. No Indirect pipeline exists."""
import json

import pytest

from el_helpers import ALIAS_CSV, EVIDENCE, make_article, make_event, packets_for
from egx_mi.nlp.evaluation_layer.config import ConfigError, load_config
from egx_mi.nlp.evaluation_layer.contracts import Decision
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.run import evaluate_files

CBE = "قرر البنك المركزي المصري رفع سعر الفائدة بواقع 200 نقطة أساس في اجتماع لجنة السياسة النقدية"


def run(cfg, ctx, packets):
    return evaluate_packets(packets, cfg, ctx)


def out_of_scope(rep):
    return any(e.code == "unsupported_news_scope" and e.guardrail == "G1" for e in rep.errors)


@pytest.mark.parametrize("where", ["article", "envelope", "output"])
def test_news_type_indirect_is_rejected_wherever_it_appears(cfg, ctx, where):
    kw = {"article": {"article": make_article(news_type="indirect")},
          "envelope": {"envelope": {"article_id": "17407", "news_origin": "indirect"}},
          "output": {"output": {"news_type": "indirect", "events": [make_event()]}}}[where]
    reps = run(cfg, ctx, packets_for(**kw))
    assert reps and all(out_of_scope(r) and r.decision == Decision.REJECT and not r.enters_level2 for r in reps)


def test_legacy_indirect_event_type_is_rejected_other_events_kept(cfg, ctx):
    reps = run(cfg, ctx, packets_for(output={"events": [make_event(), make_event(event_type="indirect_event_1",
                                                                                 event_status="announced")]}))
    assert [r.decision for r in reps] == [Decision.PASS, Decision.REJECT]
    assert out_of_scope(reps[1]) and not out_of_scope(reps[0])


@pytest.mark.parametrize("scope", ["market_level", "sector_level", "exposure_level", "industry_level"])
def test_non_firm_impact_scope_is_rejected_not_normalized(cfg, ctx, scope):
    [rep] = run(cfg, ctx, packets_for(make_event(impact_scope=scope)))
    assert out_of_scope(rep) and rep.decision == Decision.REJECT and not rep.enters_level2


def test_extracted_event_without_company_targets_never_passes(cfg, ctx):
    # preserved policy: a Direct event without companies is a G1 error (recoverable -> REVIEW), never Level 2
    [rep] = run(cfg, ctx, packets_for(make_event(affected_companies=[])))
    assert "missing_affected_companies" in {e.code for e in rep.errors}
    assert rep.decision == Decision.REVIEW and not rep.enters_level2 and rep.company_id is None


def test_empty_events_array_is_not_an_event_without_targets(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(output={"events": []}))
    assert rep.record_kind == "article_sentiment" and rep.decision == Decision.PASS
    assert "missing_affected_companies" not in {e.code for e in rep.errors}


def test_indirect_scope_level_record_is_rejected(cfg, ctx):
    ev = make_event(event_type="other", event_status="announced", evidence_text=CBE, affected_companies=[])
    art = make_article(article_text="خبر\n" + CBE, company_ids=[])
    reps = run(cfg, ctx, packets_for(ev, article=art, envelope={"article_id": "17407", "relevance_score": 4,
                                                               "scope": "market"}))
    assert len(reps) == 1 and out_of_scope(reps[0]) and reps[0].decision == Decision.REJECT
    assert reps[0].record_kind == "event_company" and reps[0].company_id is None


def test_unsupported_record_without_events_or_laya_is_still_audited(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(output={"events": []}, laya=None,
                                      article=make_article(news_origin="indirect")))
    assert out_of_scope(rep) and rep.decision == Decision.REJECT


def test_direct_news_type_value_is_accepted_and_recorded(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(article=make_article(news_type="direct")))
    assert rep.decision == Decision.PASS and "legacy_news_type_field_ignored:article" in rep.conflict_flags


@pytest.mark.parametrize("override,match", [
    ({"news_origins": {"indirect": {"requires_upstream": True}}}, "removed Indirect"),
    ({"indirect_upstream": {"scopes": ["market"]}}, "removed Indirect"),
    ({"guardrails": {"G2_target_grounding": {"scope_grounding": {"enabled": False}}}}, "scope_grounding"),
    ({"schema_profiles": {"llm_poc_numeric": {"origin_values": {"indirect": {}}}}}, "removed schema options"),
    ({"schema_profiles": {"llm_poc_numeric": {"news_types": ["direct", "indirect"]}}}, "removed schema options"),
    ({"schema_profiles": {"llm_poc_numeric": {"impact_scopes": ["firm_level", "market_level"]}}}, "firm_level"),
    ({"schema_profiles": {"llm_poc_numeric": {"event_types": ["earnings", "indirect_event_1"]}}}, "Indirect"),
    ({"simulation_testing": {"reserved_temporary_values": {"event_types": ["indirect_event_1"]}}}, "removed"),
    ({"guardrail_applicability": {"event_scope": {}}}, "unknown record kind"),
])
def test_legacy_indirect_configuration_fails_to_load(override, match):
    with pytest.raises(ConfigError, match=match):
        load_config(overrides=override)


def test_unsupported_records_never_reach_level2_and_are_audited(tmp_path):
    arts = [make_article(article_id="D1"), make_article(article_id="I1", news_type="indirect"),
            make_article(article_id="I2")]
    exts = [{"article_id": "D1", "output": {"events": [make_event()]}},
            {"article_id": "I1", "output": {"events": [make_event()]}},
            {"article_id": "I2", "relevance_score": 3, "scope": "sector",
             "output": {"events": [make_event(evidence_text=EVIDENCE, affected_companies=[])]}}]
    (tmp_path / "a.jsonl").write_text("\n".join(json.dumps(a, ensure_ascii=False) for a in arts), encoding="utf-8")
    (tmp_path / "e.jsonl").write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in exts), encoding="utf-8")
    res = evaluate_files(tmp_path / "a.jsonl", tmp_path / "e.jsonl", tmp_path / "out", aliases_path=[ALIAS_CSV])
    assert {r.article_id: r.decision.value for r in res["reports"]} == {"D1": "PASS", "I1": "REJECT", "I2": "REJECT"}
    l2 = [json.loads(x) for x in (tmp_path / "out" / "level2_input.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [r["article_id"] for r in l2] == ["D1"]
    audit = [json.loads(x) for x in (tmp_path / "out" / "audit_log.jsonl").read_text(encoding="utf-8").splitlines()]
    rejected = [a for a in audit if a.get("event") == "packet_evaluated" and a.get("article_id") in ("I1", "I2")]
    assert len(rejected) == 2 and all(any(e["code"] == "unsupported_news_scope" for e in a["errors"])
                                      for a in rejected)
    assert res["metrics"]["label_free"]["out_of_scope_units"] == 2
