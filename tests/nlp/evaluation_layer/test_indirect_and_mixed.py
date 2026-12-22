"""Indirect news (relevance score + scope), guardrail applicability and mixed Direct/Indirect articles (P10)."""
import json

import pytest

from el_helpers import CID, TEXT, make_article, make_event, packets_for
from egx_mi.nlp.evaluation_layer.adapters import build_indirect_packet
from egx_mi.nlp.evaluation_layer.config import ConfigError, load_config
from egx_mi.nlp.evaluation_layer.contracts import Decision
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.run import evaluate_files


def ind(**kw):
    r = {"article_id": "17407", "relevance_score": 4, "scope": "sector", "architecture_id": "qwen_independent_p7",
         "p7_applied": True, "review_triggered": False, "model_name": "qwen3.5:9b-q4_K_M"}
    r.update(kw)
    return r


def run_ind(cfg, ctx, rec, **art):
    return evaluate_packets([build_indirect_packet(make_article(**art), rec)], cfg, ctx)[0]


def statuses(rep):
    return {r.guardrail: r.status.value for r in rep.results}


def test_valid_indirect_record_passes_with_applicability(cfg, ctx):
    rep = run_ind(cfg, ctx, ind())
    st = statuses(rep)
    assert rep.decision == Decision.PASS and rep.news_track == "indirect" and rep.vector_9d is None
    assert st["G1"] == "pass" and st["G7"] in ("pass", "flag")
    assert all(st[g] == "not_applicable" for g in ("G2", "G3", "G4", "G6"))
    assert rep.indirect_output == {"relevance_score": 4, "scope": "sector", "architecture_id": "qwen_independent_p7",
                                   "p7_applied": True, "review_triggered": False}
    assert rep.packet_id == "17407|indirect|a0"


@pytest.mark.parametrize("bad", [6, -1, 2.5, True, "3", None])
def test_invalid_relevance_score(cfg, ctx, bad):
    rep = run_ind(cfg, ctx, ind(relevance_score=bad))
    assert statuses(rep)["G1"] == "fail" and rep.decision == Decision.REVIEW


def test_invalid_scope_architecture_and_p7(cfg, ctx):
    assert run_ind(cfg, ctx, ind(scope="global")).decision == Decision.REVIEW
    rep = run_ind(cfg, ctx, ind(architecture_id="some_new_hybrid"))
    assert "unknown_architecture" in {e.code for e in rep.errors}
    rep = run_ind(cfg, ctx, ind(relevance_score=1, scope="market"))
    assert "p7_postcondition_violated" in {e.code for e in rep.errors} and rep.decision == Decision.REVIEW
    assert run_ind(cfg, ctx, ind(relevance_score=1, scope="company")).decision == Decision.PASS   # P7 keeps company


def test_consistency_is_flag_only(cfg, ctx):
    rep = run_ind(cfg, ctx, ind(relevance_score=3, scope="none", p7_applied=False))
    assert "relevant_without_scope" in rep.conflict_flags and rep.decision == Decision.PASS
    rep = run_ind(cfg, ctx, ind(relevance_score=2, scope="company"))
    assert "company_scope_without_company_id" in rep.conflict_flags and rep.decision == Decision.PASS


def test_indirect_temporal_rules_still_apply(cfg, ctx):
    rep = run_ind(cfg, ctx, ind(), published_at=None)
    assert rep.decision == Decision.REJECT and "invalid_published_at" in {e.code for e in rep.errors}


def test_not_applicable_never_blocks_but_mandatory_not_evaluated_never_passes(cfg, ctx):
    cfg["guardrails"]["G2_target_grounding"]["mandatory"] = True
    assert run_ind(cfg, ctx, ind()).decision == Decision.PASS             # G2 not applicable to indirect
    rep = evaluate_packets(packets_for(), cfg, ctx)[0]                    # direct, no candidates/master -> ...
    rep2 = evaluate_packets(packets_for(article=make_article(company_ids=[])), cfg, ctx)[0]
    assert rep.decision == Decision.PASS
    assert rep2.decision == Decision.REVIEW and rep2.decision_reason.startswith("mandatory guardrail not evaluated")


def test_applicability_config_is_validated():
    with pytest.raises(ConfigError):
        load_config(overrides={"guardrail_applicability": {"indirect_relevance": {"G4": "mandatory"}}})
    with pytest.raises(ConfigError):
        load_config(overrides={"guardrail_applicability": {"indirect_relevance": {"G2": "maybe"}}})
    with pytest.raises(ConfigError):
        load_config(overrides={"guardrail_applicability": {"unknown_kind": {}}})


def test_mixed_article_produces_separate_outputs(tmp_path):
    arts = [{"article_id": "M1", "article_text": TEXT, "published_at": "2021-09-01T10:00:00+02:00",
             "effective_trade_date": "2021-09-01", "company_ids": [CID]}]
    (tmp_path / "a.jsonl").write_text(json.dumps(arts[0], ensure_ascii=False) + "\n", encoding="utf-8")
    ext = {"article_id": "M1", "output": {"events": [make_event()]}, "model_name": "qwen"}
    (tmp_path / "e.jsonl").write_text(json.dumps(ext, ensure_ascii=False) + "\n", encoding="utf-8")
    (tmp_path / "i.jsonl").write_text(json.dumps(ind(article_id="M1")) + "\n", encoding="utf-8")
    res = evaluate_files(tmp_path / "a.jsonl", tmp_path / "e.jsonl", tmp_path / "out",
                         indirect_path=tmp_path / "i.jsonl")
    by_track = {r.news_track: r for r in res["reports"]}
    assert set(by_track) == {"direct", "indirect"}
    assert by_track["direct"].packet_id != by_track["indirect"].packet_id
    assert not any("duplicate" in e.code for r in res["reports"] for e in r.errors)
    l2 = [json.loads(x) for x in (tmp_path / "out" / "level2_input.jsonl").read_text(encoding="utf-8").splitlines()]
    l2i = [json.loads(x) for x in
           (tmp_path / "out" / "level2_indirect_input.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(l2) == 1 and "vector_9d" in l2[0] and "indirect_output" not in l2[0]
    assert len(l2i) == 1 and l2i[0]["indirect_output"]["scope"] == "sector" and "vector_9d" not in l2i[0]


def test_indirect_only_run(tmp_path):
    a = {"article_id": "I1", "article_text": "خبر اقتصادي", "published_at": "2021-09-01T10:00:00+02:00",
         "effective_trade_date": "2021-09-01"}
    (tmp_path / "a.jsonl").write_text(json.dumps(a, ensure_ascii=False) + "\n", encoding="utf-8")
    (tmp_path / "i.jsonl").write_text(json.dumps(ind(article_id="I1", scope="market")) + "\n", encoding="utf-8")
    res = evaluate_files(tmp_path / "a.jsonl", None, tmp_path / "out", indirect_path=tmp_path / "i.jsonl")
    assert [r.news_track for r in res["reports"]] == ["indirect"]
