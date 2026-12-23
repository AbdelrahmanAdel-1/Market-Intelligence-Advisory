"""Input provenance (permanent protection, v0.7).

The temporary simulation-testing mode was removed. Only genuine model outputs are evaluated: an input whose model id
carries a rejected marker (input_provenance.rejected_model_markers) or whose envelope provenance.kind is not "real"
is REJECT (simulated_input_in_production) and never reaches Level 2. No configuration can accept such inputs.
"""
import json

import pytest

from el_helpers import ALIAS_CSV, ALIASES, CID, EVIDENCE, make_article, make_laya, packets_for
from egx_mi.nlp.evaluation_layer.adapters import build_packets
from egx_mi.nlp.evaluation_layer.config import ConfigError, load_config
from egx_mi.nlp.evaluation_layer.contracts import Decision
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.run import RUN_OUTPUT_FILES, evaluate_files

CTX = {"company_aliases": ALIASES}


def direct_event(**kw):
    e = {"event_type": "dividends", "event_status": "proposed", "evidence_text": EVIDENCE, "time_horizon": "short",
         "confidence": 0.9,
         "affected_companies": [{"company_id": CID, "sentiment_polarity": "positive", "sentiment_intensity": 0.6}]}
    e.update(kw)
    return e


def codes(rep, g="G1"):
    return {e.code for e in rep.errors if e.guardrail == g}


# ---------------------------------------------------------------- no simulation mode remains
def test_official_config_has_one_profile_and_no_simulation_mode(base_cfg):
    assert list(base_cfg["schema_profiles"]) == ["llm_poc_numeric"]
    assert base_cfg["active_schema_profile"] == "llm_poc_numeric"
    assert "simulation_testing" not in base_cfg
    assert base_cfg["input_provenance"]["rejected_model_markers"] == ["simulated"]


@pytest.mark.parametrize("override,match", [
    ({"simulation_testing": {"enabled": True}}, "removed simulation-testing mode"),
    ({"simulation_testing": {"enabled": False}}, "removed simulation-testing mode"),
    ({"schema_profiles": {"t": {**load_config()["schema_profiles"]["llm_poc_numeric"], "testing_only": True}},
      "active_schema_profile": "t"}, "removed schema options"),
    ({"input_provenance": {"rejected_model_markers": []}}, "rejected_model_markers"),
])
def test_simulation_settings_are_refused_not_ignored(override, match):
    with pytest.raises(ConfigError, match=match):
        load_config(overrides=override)


def test_run_writes_only_the_production_level2_file_name():
    assert "level2_input.jsonl" in RUN_OUTPUT_FILES
    assert not [n for n in RUN_OUTPUT_FILES if "SIMULATION" in n.upper()]


# ---------------------------------------------------------------- rejection of non-genuine inputs
def test_simulated_extraction_model_is_rejected(base_cfg):
    ps = build_packets(make_article(), {"events": [direct_event()]}, make_laya(), {"model_name": "simulated-llm-fixture"})
    rep = evaluate_packets(ps, base_cfg, CTX)[0]
    assert "simulated_input_in_production" in codes(rep) and rep.decision == Decision.REJECT and not rep.enters_level2


def test_simulated_laya_record_is_rejected(base_cfg):
    rep = evaluate_packets(packets_for(laya=make_laya(model_id="simulated-laya-fixture")), base_cfg, CTX)[0]
    assert "simulated_input_in_production" in codes(rep) and rep.decision == Decision.REJECT


@pytest.mark.parametrize("kind", ["simulated", "transformed_pilot", "synthetic"])
def test_provenance_kind_other_than_real_is_rejected(base_cfg, kind):
    ps = packets_for()
    ps[0].versions["input_provenance"] = {"kind": kind}
    rep = evaluate_packets(ps, base_cfg, CTX)[0]
    assert "simulated_input_in_production" in codes(rep) and rep.decision == Decision.REJECT


def test_real_provenance_is_evaluated_normally(base_cfg):
    ps = packets_for()
    ps[0].versions["input_provenance"] = {"kind": "real"}
    assert evaluate_packets(ps, base_cfg, CTX)[0].decision == Decision.PASS


def test_simulated_input_never_reaches_level2_and_is_audited(tmp_path):
    arts = tmp_path / "a.jsonl"
    arts.write_text(json.dumps(make_article(), ensure_ascii=False) + "\n", encoding="utf-8")
    ext = tmp_path / "x.jsonl"
    ext.write_text(json.dumps({"article_id": "17407", "model_name": "simulated-llm-fixture",
                               "provenance": {"kind": "simulated", "seed": 1},
                               "output": {"events": [direct_event()]}}, ensure_ascii=False) + "\n", encoding="utf-8")
    res = evaluate_files(arts, ext, tmp_path / "out", aliases_path=[ALIAS_CSV])
    assert res["reports"][0].decision == Decision.REJECT
    assert (tmp_path / "out" / "level2_input.jsonl").read_text(encoding="utf-8") == ""
    assert "simulation_test" not in res["run_meta"] and res["manifest"]["level2_file"] == "level2_input.jsonl"
    audit = [json.loads(x) for x in (tmp_path / "out" / "audit_log.jsonl").read_text(encoding="utf-8").splitlines()]
    ev = [a for a in audit if a.get("event") == "packet_evaluated"]
    assert ev and any(e["code"] == "simulated_input_in_production" for e in ev[0]["errors"])
    assert ev[0]["input_provenance"]["kind"] == "simulated"
