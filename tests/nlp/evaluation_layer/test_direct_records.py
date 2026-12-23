"""Direct-only evaluation records (v0.6): company/entity grounding (G2), comparability, partial units,
metrics denominators, Level-2 output and config validation. Replaces the v0.3-v0.5 unified Direct + Indirect
tests; the removed Indirect path is covered only by test_direct_only_scope_boundary.py."""
import json

import pytest

from el_helpers import (ALIAS_CSV, CID, TEXT, make_article, make_company, make_event, make_laya, packets_for,
                        without_mention_check)
from egx_mi.nlp.evaluation_layer.adapters import build_packets
from egx_mi.nlp.evaluation_layer.company_identifiers import AliasRow, CompanyResolver
from egx_mi.nlp.evaluation_layer.config import ConfigError, load_config
from egx_mi.nlp.evaluation_layer.contracts import Decision
from egx_mi.nlp.evaluation_layer.metrics import label_free_metrics
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.run import evaluate_files

def run(cfg, ctx, packets, **extra):
    return evaluate_packets(packets, cfg, {**ctx, **extra})


def g(rep, name):
    return next(r for r in rep.results if r.guardrail == name)


def codes(rep):
    return {e.code for e in rep.errors}


@pytest.fixture
def resolver():
    return CompanyResolver({CID, "EGXCO_EGS00000X001", "EGXCO_EGS00000Y002"},
                           [AliasRow(CID, "ticker", "ABUK"),
                            AliasRow("EGXCO_EGS00000X001", "news_alias", "الشركة القابضة"),
                            AliasRow("EGXCO_EGS00000Y002", "news_alias", "الشركة القابضة")], source="test")


# ----------------------------------------------------------------- G2 company / entity grounding
def test_g2_direct_valid_company(cfg, ctx, resolver):
    [rep] = run(cfg, ctx, packets_for(), company_resolver=resolver)
    d = g(rep, "G2").details
    assert g(rep, "G2").status.value == "pass" and d["path"] == "company"
    assert d["checks"]["company_id_format"] == "pass" and d["checks"]["entity_layer_candidates"] == "pass"
    assert rep.canonical_company_id == CID and rep.decision == Decision.PASS


def test_g2_direct_missing_company_id(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(company=make_company(company_id=None)))
    assert "missing_required_field" in codes(rep) and rep.decision == Decision.REVIEW
    assert g(rep, "G2").status.value == "not_evaluated"


@pytest.mark.parametrize("cid", ["EGXCO_INVENTED", "ABUK", "egxco_egs38191c010"])
def test_g2_direct_invalid_company_id(cfg, ctx, cid):
    [rep] = run(cfg, ctx, packets_for(company=make_company(company_id=cid)))
    assert "company_id_not_canonical" in codes(rep) and rep.decision == Decision.REVIEW


def test_g2_direct_entity_grounded_and_not_grounded(cfg, ctx):
    [ok] = run(cfg, ctx, packets_for(), company_aliases={CID: ["ابوقير للاسمده"]})
    assert g(ok, "G2").details["checks"]["entity_mention"] == "pass" and ok.decision == Decision.PASS
    [bad] = run(cfg, ctx, packets_for(), company_aliases={CID: ["شركه غير مذكوره"]})
    assert "company_not_mentioned" in codes(bad) and bad.decision == Decision.REVIEW


@pytest.mark.parametrize("ident,code", [("XXXX", "company_id_unknown"), ("الشركة القابضة", "company_id_ambiguous")])
def test_g2_unknown_and_ambiguous_are_never_guessed(cfg, ctx, resolver, ident, code):
    [rep] = run(cfg, ctx, packets_for(company=make_company(company_id=ident)), company_resolver=resolver)
    assert code in codes(rep) and rep.canonical_company_id is None and rep.decision == Decision.REVIEW


def test_g2_grounding_information_unavailable_is_not_a_pass(cfg, ctx):
    # no Entity Layer candidates, no resolver/database, no master, no aliases: format alone is not grounding.
    # v0.7: the missing alias reference is an explicit G2 error (REVIEW), never a silent pass.
    [rep] = run(cfg, ctx, packets_for(article=make_article(company_ids=[])), company_aliases=None)
    assert g(rep, "G2").status.value == "fail" and rep.decision == Decision.REVIEW
    assert "company_mention_not_verifiable" in codes(rep)
    assert any(s.get("check") == "entity_layer_candidates" for s in rep.skipped_checks)
    assert any(s.get("check") == "entity_mention" for s in rep.skipped_checks)


def test_direct_missing_company_still_follows_error_policy(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(make_event(affected_companies=[])))
    assert "missing_affected_companies" in codes(rep) and rep.decision == Decision.REVIEW


def test_mixed_polarities_are_not_compared_with_one_article_label(cfg, ctx):
    without_mention_check(cfg)                      # the fixture text names only the first company
    ev = make_event(affected_companies=[make_company(), make_company(company_id="EGXCO_EGS00000X001",
                                                                     sentiment_polarity="negative",
                                                                     sentiment_intensity=0.4)])
    reps = run(cfg, ctx, packets_for(ev, article=make_article(company_ids=[CID, "EGXCO_EGS00000X001"])))
    assert all(r.diagnostics["llm_laya_comparison"].startswith("not_comparable") for r in reps)
    assert all(r.decision == Decision.PASS for r in reps)


def test_one_bad_event_does_not_invalidate_other_events(cfg, ctx):
    good = make_event()
    bad = make_event(event_type="earnings", event_status="completed", evidence_text="جملة غير موجودة في الخبر إطلاقا")
    reps = run(cfg, ctx, packets_for(output={"events": [good, bad]}))
    assert [r.decision for r in reps] == [Decision.PASS, Decision.REVIEW]


def test_duplicate_event_inside_one_output(cfg, ctx):
    reps = run(cfg, ctx, packets_for(output={"events": [make_event(), make_event()]}))
    assert "duplicate_event" not in codes(reps[0]) and "duplicate_event" in codes(reps[1])


# ----------------------------------------------------------------- metrics, report, Level-2 file
def test_metrics_use_applicable_denominators(cfg, ctx, resolver):
    reps = run(cfg, ctx, packets_for() + packets_for(output={"events": []}, article=make_article(article_id="X2"),
                                                    laya=dict(make_laya(), article_id="X2")),
               company_resolver=resolver)
    m = label_free_metrics(reps, n_input_articles=2)
    assert m["n_event_company_units"] == 1 and m["n_article_level_units"] == 1 and m["n_events"] == 1
    assert m["company_id_resolution"] == {"attempted": 1, "resolved": 1, "rate": 1.0}
    assert m["per_guardrail"]["G2"]["passed"] == 1 and m["per_guardrail"]["G2"]["not_applicable"] == 1
    assert m["llm_laya_agreement"]["comparable"] == 1           # the article-level record is not comparable
    assert m["per_guardrail"]["G5"]["disabled"] == 2 and m["per_guardrail"]["G5"]["passed"] == 0
    eg = m["entity_grounding"]
    assert eg["entity_layer_candidates"] == {"eligible": 1, "evaluated": 1, "passed": 1, "failed": 0,
                                             "not_evaluated": 0, "rate": 1.0}
    assert eg["entity_mention"]["evaluated"] == 1 and eg["entity_mention"]["passed"] == 1
    assert m["per_guardrail"]["G8"]["evaluated"] == 2          # logged counts as executed
    assert m["units_by_input_provenance"] == {"real": 2} and m["out_of_scope_units"] == 0
    assert set(m["breakdowns"]) >= {"by_company", "by_event_type", "by_event_status", "by_time_horizon",
                                    "by_model_version", "by_input_provenance", "by_error_class"}
    assert "by_origin" not in m["breakdowns"] and "packets_by_origin" not in m


def test_entity_grounding_is_reported_separately_from_id_validation(cfg, ctx, resolver):
    # ticker instead of canonical ID: G2 fails on the ID rule, but the company IS named in the article
    reps = run(cfg, ctx, packets_for(company=make_company(company_id="ABUK")), company_resolver=resolver,
               company_aliases={CID: ["ابوقير للاسمده"]})
    m = label_free_metrics(reps, n_input_articles=1)
    assert m["company_target_validation"]["failed"] == 1
    assert m["entity_grounding"]["entity_mention"]["passed"] == 1
    assert m["entity_grounding"]["company_id_format"]["failed"] == 1


def test_direct_files_end_to_end(tmp_path):
    def wj(name, rows):
        p = tmp_path / name
        p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
        return p
    arts = wj("a.jsonl", [
        {"article_id": "D1", "article_text": TEXT, "published_at": "2021-09-01T10:00:00+02:00",
         "effective_trade_date": "2021-09-01", "company_ids": [CID]},
        {"article_id": "D2", "article_text": TEXT, "published_at": "2021-09-01T10:00:00+02:00",
         "effective_trade_date": "2021-09-01", "company_ids": [CID]}])
    exts = wj("e.jsonl", [{"article_id": "D1", "model_name": "any-llm", "output": {"events": [make_event()]}},
                          {"article_id": "D2", "output": {"events": [make_event(confidence=0.1)]}}])
    res = evaluate_files(arts, exts, tmp_path / "out", aliases_path=[ALIAS_CSV])
    assert [r.decision.value for r in res["reports"]] == ["PASS", "REVIEW"]
    l2 = [json.loads(x) for x in (tmp_path / "out" / "level2_input.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(l2) == 1 and l2[0]["article_id"] == "D1" and l2[0]["company_id"] == CID
    assert l2[0]["event"]["impact_scope"] == "firm_level"
    assert not {"news_origin", "target_type", "financial_scope", "upstream"} & set(l2[0])
    md = (tmp_path / "out" / "evaluation_report.md").read_text(encoding="utf-8")
    assert "G5 Financial Logic is DISABLED" in md and "Direct-only" in md and "By news origin" not in md


def test_config_validation():
    with pytest.raises(ConfigError):
        load_config(overrides={"guardrail_applicability": {"event_scope": {"G4": "optional"}}})
    with pytest.raises(ConfigError):
        load_config(overrides={"guardrail_applicability": {"event_company": {"G4": "mandatory"}}})
    with pytest.raises(ConfigError):
        load_config(overrides={"guardrails": {"G3_evidence_grounding": {"pass_levels": ["approximate"]}}})


def test_build_packets_never_fabricates_a_company_for_an_event_without_targets():
    [p] = build_packets(make_article(company_ids=[]), {"events": [make_event(affected_companies=[])]}, None)
    assert p.record_kind == "event_company" and p.company_id is None and p.company is None
    assert p.packet_id == "17407|e0|-|a0"
