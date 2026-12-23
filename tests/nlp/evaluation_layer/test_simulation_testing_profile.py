"""Generic testing-profile mechanism and simulation isolation.

No simulation profile is defined in the official config (v0.5): a controlled test harness supplies its own
testing_only profile as an override. This file defines an inline profile with the shape of the approved temporary
Unified Output Schema (normalized record {article_id, news_type, events[..impact_scope..]}, the temporary
Indirect placeholder indirect_event_1) and checks that it can never be active, or leak, by accident.
"""
import copy
import json

import pytest

from el_helpers import CID, EVIDENCE, make_article, make_laya
from egx_mi.nlp.evaluation_layer.adapters import build_packets
from egx_mi.nlp.evaluation_layer.config import ConfigError, load_config
from egx_mi.nlp.evaluation_layer.contracts import Decision
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.run import evaluate_files

OFFICIAL_TYPES = ["earnings", "capital_increase", "capital_decrease", "dividends", "acquisition", "sale_of_stake",
                  "financing", "project", "board_decision", "regulatory_approval", "analysis_financial",
                  "stock_exchange_decision", "other"]
TESTING_PROFILE = {
    "testing_only": True, "normalized_input": True, "required_top_level_fields": ["article_id", "news_type", "events"],
    "event_types": OFFICIAL_TYPES + ["indirect_event_1"],
    "event_statuses": ["proposed", "announced", "approved", "completed", "cancelled", "rejected", "unclear"],
    "time_horizons": ["short", "medium", "long"], "impact_scopes": ["firm_level", "market_level"],
    "impact_subjects": None, "news_types": ["direct", "indirect"], "relations": None,
    "sentiment_polarities": ["positive", "negative", "neutral"], "sentiment_intensity_kind": "numeric",
    "sentiment_intensities": None, "neutral_intensity": 0.0,
    "required_event_fields": ["event_type", "event_status", "evidence_text", "impact_scope", "time_horizon",
                              "confidence", "affected_companies"],
    "required_company_fields": ["company_id", "sentiment_polarity", "sentiment_intensity"],
    "empty_companies_allowed_for": [], "intensity_numeric_map": None,
    "origin_values": {"direct": {"event_types": OFFICIAL_TYPES, "impact_scopes": ["firm_level"]},
                      "indirect": {"event_types": ["indirect_event_1"], "impact_scopes": ["market_level"],
                                   "require_empty_companies": True}},
}
PROFILE = {"schema_profiles": {"inline_testing_profile": TESTING_PROFILE}}
SIM = {**PROFILE, "active_schema_profile": "inline_testing_profile", "simulation_testing": {"enabled": True}}
UP = {"article_id": "17407", "relevance_score": 3, "scope": "market"}


@pytest.fixture(scope="module")
def sim_cfg():
    return load_config(overrides=SIM)


def direct_event(**kw):
    e = {"event_type": "dividends", "event_status": "proposed", "evidence_text": EVIDENCE, "impact_scope": "firm_level",
         "time_horizon": "short", "confidence": 0.9,
         "affected_companies": [{"company_id": CID, "sentiment_polarity": "positive", "sentiment_intensity": 0.6}]}
    e.update(kw)
    return e


def indirect_event(**kw):
    e = {"event_type": "indirect_event_1", "event_status": "announced", "evidence_text": EVIDENCE,
         "impact_scope": "market_level", "time_horizon": "short", "affected_companies": [], "confidence": 0.8}
    e.update(kw)
    return e


def evaluate(cfg, ev, origin="direct", header=None, versions=None, upstream="default"):
    out = {"article_id": "17407", "news_type": origin, "events": [ev]}
    out.update(header or {})
    up = (UP if origin == "indirect" else None) if upstream == "default" else upstream
    art = make_article(company_ids=[CID] if origin == "direct" else [])
    ps = build_packets(art, out, make_laya(), versions or {"model_name": "simulated-llm-fixture"}, 0,
                       news_origin=origin, upstream=up, normalized_input=True)
    return evaluate_packets(ps, cfg, {"now": __import__("el_helpers").NOW})


def codes(rep, g="G1"):
    return {e.code for e in rep.errors if e.guardrail == g}


# ---------------------------------------------------------------- isolation
def test_testing_profile_refused_without_explicit_enable():
    with pytest.raises(ConfigError, match="testing_only"):
        load_config(overrides={**PROFILE, "active_schema_profile": "inline_testing_profile"})


def test_default_config_stays_on_the_official_raw_contract(base_cfg):
    assert base_cfg["active_schema_profile"] == "llm_poc_numeric"
    assert base_cfg["simulation_testing"]["enabled"] is False


def test_official_config_defines_no_testing_profile_and_no_temporary_value(base_cfg):
    assert not [n for n, p in base_cfg["schema_profiles"].items() if p.get("testing_only")]
    reserved = set(base_cfg["simulation_testing"]["reserved_temporary_values"]["event_types"])
    assert "indirect_event_1" in reserved
    for prof in base_cfg["schema_profiles"].values():
        assert not reserved & set(prof["event_types"])


@pytest.mark.parametrize("where", ["event_types", "origin_values"])
def test_temporary_value_cannot_become_a_production_value(base_cfg, where):
    prof = copy.deepcopy(base_cfg["schema_profiles"]["llm_poc_numeric"])
    prof["event_types"] = prof["event_types"] + ["indirect_event_1"]
    if where == "origin_values":
        prof["origin_values"] = {"indirect": {"event_types": ["indirect_event_1"]}}
    with pytest.raises(ConfigError, match="reserved temporary"):
        load_config(overrides={"schema_profiles": {"llm_poc_numeric": prof}})


def test_enabling_simulation_alone_does_not_activate_a_testing_profile():
    cfg = load_config(overrides={"simulation_testing": {"enabled": True}})
    from egx_mi.nlp.evaluation_layer.config import is_simulation_run
    assert cfg["active_schema_profile"] == "llm_poc_numeric" and not is_simulation_run(cfg)


def test_simulated_inputs_are_rejected_under_the_production_profile(base_cfg):
    ps = build_packets(make_article(), {"events": [{k: v for k, v in direct_event().items() if k != "impact_scope"}]},
                       make_laya(), {"model_name": "simulated-llm-fixture"}, 0, news_origin="direct")
    rep = evaluate_packets(ps, base_cfg, {})[0]
    assert "simulated_input_in_production" in codes(rep) and rep.decision == Decision.REJECT


def test_simulated_laya_record_is_rejected_under_the_production_profile(base_cfg):
    from el_helpers import packets_for
    ps = packets_for(laya=make_laya(model_id="simulated-laya-fixture"))
    rep = evaluate_packets(ps, base_cfg, {})[0]
    assert "simulated_input_in_production" in codes(rep) and rep.decision == Decision.REJECT


def test_provenance_kind_other_than_real_counts_as_simulated(base_cfg):
    from el_helpers import packets_for
    ps = packets_for()
    ps[0].versions["input_provenance"] = {"kind": "transformed_pilot"}
    assert "simulated_input_in_production" in codes(evaluate_packets(ps, base_cfg, {})[0])


def test_simulation_run_writes_a_separately_named_marked_level2_file(tmp_path):
    arts = tmp_path / "a.jsonl"
    arts.write_text(json.dumps(make_article(news_origin="direct")) + "\n", encoding="utf-8")
    ext = tmp_path / "x.jsonl"
    ext.write_text(json.dumps({"article_id": "17407", "model_name": "simulated-llm-fixture",
                               "provenance": {"kind": "simulated", "seed": 1},
                               "output": {"article_id": "17407", "news_type": "direct",
                                          "events": [direct_event()]}}, ensure_ascii=False) + "\n", encoding="utf-8")
    res = evaluate_files(arts, ext, tmp_path / "out", overrides=SIM)
    assert not (tmp_path / "out" / "level2_input.jsonl").exists()
    rows = [json.loads(x) for x in open(tmp_path / "out" / "level2_input.SIMULATION_TEST_ONLY.jsonl", encoding="utf-8")]
    assert rows and all(r["simulation_test"] is True for r in rows)
    assert res["run_meta"]["simulation_test"] is True
    assert res["reports"][0].versions["input_provenance"]["kind"] == "simulated"
    assert "simulated_upstream_output" in res["reports"][0].conflict_flags


# ---------------------------------------------------------------- origin-aware G1
def test_valid_direct_and_indirect_records_pass(sim_cfg):
    d = evaluate(sim_cfg, direct_event())[0]
    i = evaluate(sim_cfg, indirect_event(), "indirect")[0]
    assert d.decision == Decision.PASS and i.decision == Decision.PASS
    assert i.guardrail_status["G2"] == "not_applicable" and i.record_kind == "event_scope"


@pytest.mark.parametrize("origin,ev", [
    ("indirect", indirect_event(event_type="earnings")),          # Direct type in the Indirect profile
    ("direct", direct_event(event_type="indirect_event_1")),      # Indirect placeholder in Direct news
    ("direct", direct_event(impact_scope="market_level")),
    ("indirect", indirect_event(impact_scope="firm_level")),
])
def test_origin_specific_values(sim_cfg, origin, ev):
    rep = evaluate(sim_cfg, ev, origin)[0]
    assert "invalid_category" in codes(rep) and rep.decision == Decision.REVIEW


def test_impact_scope_is_required_and_not_reassigned(sim_cfg):
    ev = direct_event()
    ev.pop("impact_scope")
    rep = evaluate(sim_cfg, ev)[0]
    assert "missing_required_field" in codes(rep)


@pytest.mark.parametrize("header,code", [({"news_type": "direkt"}, "invalid_category"),
                                         ({"news_type": "indirect"}, "news_type_origin_mismatch"),
                                         ({"article_id": None}, "missing_required_field")])
def test_normalized_header_is_validated(sim_cfg, header, code):
    rep = evaluate(sim_cfg, direct_event(), header=header)[0]
    assert code in codes(rep) and rep.decision == Decision.REVIEW


def test_indirect_companies_must_be_empty_in_the_testing_profile(sim_cfg):
    ev = indirect_event(affected_companies=[{"company_id": CID, "sentiment_polarity": "positive",
                                             "sentiment_intensity": 0.5}])
    rep = evaluate(sim_cfg, ev, "indirect")[0]
    assert "companies_not_allowed_for_origin" in codes(rep)


def test_empty_companies_do_not_review_indirect_but_do_review_direct(sim_cfg):
    assert evaluate(sim_cfg, indirect_event(), "indirect")[0].decision == Decision.PASS
    rep = evaluate(sim_cfg, direct_event(affected_companies=[]))[0]
    assert "missing_affected_companies" in codes(rep) and rep.decision == Decision.REVIEW


def test_upstream_contract_still_validated_in_testing_profile(sim_cfg):
    rep = evaluate(sim_cfg, indirect_event(), "indirect", upstream={"article_id": "17407", "relevance_score": 9,
                                                                    "scope": "market"})[0]
    assert "invalid_range" in codes(rep) and rep.decision == Decision.REJECT


def test_g5_disabled_and_9d_vector_uses_origin_values(sim_cfg):
    rep = evaluate(sim_cfg, indirect_event(), "indirect")[0]
    assert rep.guardrail_status["G5"] == "disabled"
    assert rep.vector_9d["D3_event_type"] == "indirect_event_1"


def test_raw_contract_profile_still_flags_model_supplied_impact_scope(base_cfg):
    cfg = copy.deepcopy(base_cfg)
    ps = build_packets(make_article(), {"events": [direct_event(impact_scope="market_level")]}, make_laya(),
                       {"model_name": "qwen3.5:9b"}, 0, news_origin="direct")
    rep = evaluate_packets(ps, cfg, {})[0]
    assert "invalid_category" not in codes(rep)          # raw contract: Python assigns firm_level, never an error
    assert ps[0].normalized_event["impact_scope"] == "firm_level"
