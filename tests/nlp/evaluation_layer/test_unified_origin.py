"""Unified Direct + Indirect evaluation: news origin, origin-aware G2, decisions and Level-2 output.

Replaces the v0.2 tests of the separate Indirect relevance/scope track (obsolete: Indirect news now goes
through NLP Level 1 and the same Record Integration, guardrails, decision engine and report)."""
import json

import pytest

from el_helpers import CID, EVIDENCE, TEXT, make_article, make_company, make_event, make_laya, packets_for
from egx_mi.nlp.evaluation_layer.adapters import build_packets
from egx_mi.nlp.evaluation_layer.company_identifiers import AliasRow, CompanyResolver
from egx_mi.nlp.evaluation_layer.config import ConfigError, load_config
from egx_mi.nlp.evaluation_layer.contracts import Decision
from egx_mi.nlp.evaluation_layer.metrics import label_free_metrics
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.run import evaluate_files

CBE = "قرر البنك المركزي المصري رفع سعر الفائدة بواقع 200 نقطة أساس في اجتماع لجنة السياسة النقدية"
SECTOR = "أصدرت الهيئة قرارا جديدا ينظم عمل جميع الشركات العاملة في قطاع التأمين اعتبارا من الشهر المقبل"
GAS = "ارتفعت أسعار الغاز الطبيعي عالميا بنسبة كبيرة خلال تعاملات الأسبوع الماضي وفق بيانات السوق"
NEUTRAL = "عقدت الجمعية العمومية اجتماعها السنوي في موعده المحدد بحضور عدد كبير من المساهمين"


def up(scope="market", score=4, **kw):
    r = {"article_id": "17407", "relevance_score": score, "scope": scope, "architecture_id": "qwen_independent_p7",
         "model_name": "qwen3.5:9b-q4_K_M", "prompt_version": "R_mix3+S_base"}
    r.update(kw)
    return r


def indirect(text=CBE, scope="market", companies=None, upstream="default", laya="default", event=None, **art):
    ev = event or make_event(event_type="other", event_status="announced", evidence_text=text,
                             affected_companies=companies if companies is not None else [])
    a = make_article(article_text="خبر\n" + text, company_ids=[], **art)
    u = up(scope) if upstream == "default" else upstream
    if isinstance(u, dict) and "article_id" in art:
        u = dict(u, article_id=art["article_id"])
    return packets_for(ev, article=a, laya=laya, news_origin="indirect", upstream=u)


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


# ----------------------------------------------------------------- origin metadata
def test_origin_is_assigned_by_integration_not_by_the_model(cfg, ctx):
    out = {"news_type": "indirect", "news_origin": "indirect", "events": [make_event()]}
    [rep] = run(cfg, ctx, packets_for(output=out))
    assert rep.news_origin == "direct" and rep.decision == Decision.PASS
    assert "model_supplied_news_origin_ignored" in rep.conflict_flags


@pytest.mark.parametrize("origin,code", [(None, "missing_news_origin"), ("sideways", "invalid_news_origin")])
def test_missing_or_invalid_origin_is_rejected(cfg, ctx, origin, code):
    [rep] = run(cfg, ctx, packets_for(news_origin=origin))
    assert code in codes(rep) and rep.decision == Decision.REJECT and rep.reason_type == "invalid_data"
    assert g(rep, "G2").status.value == "not_evaluated"          # no path can be chosen, never a pass


def test_indirect_keeps_upstream_provenance_and_is_not_a_company(cfg, ctx):
    [rep] = run(cfg, ctx, indirect())
    assert rep.upstream["relevance_score"] == 4 and rep.upstream["scope"] == "market"
    assert rep.upstream["architecture_id"] == "qwen_independent_p7"
    assert rep.company_id is None and rep.target_type == "scope" and rep.financial_scope == "market"
    assert rep.canonical_company_id is None
    assert rep.versions["upstream_model_name"] == "qwen3.5:9b-q4_K_M"


@pytest.mark.parametrize("upstream,code", [(None, "missing_upstream_classification"),
                                           ({"relevance_score": 7, "scope": "market"}, "invalid_range"),
                                           ({"relevance_score": 3, "scope": "galaxy"}, "invalid_scope"),
                                           ({"relevance_score": 3}, "missing_scope")])
def test_invalid_upstream_classification_is_a_g1_error(cfg, ctx, upstream, code):
    [rep] = run(cfg, ctx, indirect(upstream=upstream))
    assert code in codes(rep) and g(rep, "G1").status.value == "fail" and rep.decision != Decision.PASS


# ----------------------------------------------------------------- G2 Direct path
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
    # no Entity Layer candidates, no resolver/database, no master, no aliases: format alone is not grounding
    [rep] = run(cfg, ctx, packets_for(article=make_article(company_ids=[])))
    assert g(rep, "G2").status.value == "not_evaluated" and rep.decision == Decision.REVIEW
    assert rep.reason_type == "incomplete_evaluation"
    assert any(s.get("check") == "entity_layer_candidates" for s in rep.skipped_checks)


def test_g2_database_unavailable_does_not_block_company_independent_indirect(cfg, ctx):
    [rep] = run(cfg, ctx, indirect())          # no resolver / database at all: no company to resolve
    assert g(rep, "G2").status.value == "not_applicable" and rep.decision == Decision.PASS


# ----------------------------------------------------------------- G2 company-independent Indirect
COMPANY_CHECKS = ("company_id_format", "company_resolution", "entity_layer_candidates", "company_master",
                  "entity_mention")


@pytest.mark.parametrize("text,scope", [(CBE, "market"), (SECTOR, "sector"), (GAS, "exposure"),
                                        (NEUTRAL, "exposure"), (SECTOR, "market")])
def test_g2_company_independent_indirect_is_not_applicable_never_pass(cfg, ctx, text, scope):
    # Scope grounding is not an approved requirement: whether or not the text "supports" the scope,
    # G2 only records that the company checks do not apply. Never pass, never blocking.
    [rep] = run(cfg, ctx, indirect(text, scope))
    g2 = g(rep, "G2")
    assert rep.record_kind == "event_scope" and g2.details["path"] == "company_independent"
    assert g2.status.value == "not_applicable" and not g2.mandatory and not g2.errors
    assert all(g2.details["checks"][k] == "not_applicable" for k in COMPANY_CHECKS)
    assert g2.details["checks"]["scope_grounding"].startswith("disabled")
    assert "scope_cues_in_evidence" not in g2.details              # the lexical check is not executed
    assert rep.decision == Decision.PASS and rep.enters_level2
    assert not {c for c in codes(rep) if "company" in c}
    skipped = {s["check"] for s in rep.skipped_checks if s.get("guardrail") == "G2" and "check" in s}
    assert set(COMPANY_CHECKS) <= skipped                            # recorded as skipped, not verified
    for other in ("G1", "G3", "G6", "G7"):
        assert g(rep, other).status.value in ("pass", "flag")        # other guardrails still run


def test_invalid_and_missing_scope_are_g1_errors_not_g2(cfg, ctx):
    [rep] = run(cfg, ctx, indirect(upstream=up("galaxy")))
    assert "invalid_scope" in codes(rep) and g(rep, "G1").status.value == "fail"
    assert g(rep, "G2").status.value == "not_applicable" and not g(rep, "G2").errors
    [rep] = run(cfg, ctx, indirect(upstream={"relevance_score": 3}))
    assert "missing_scope" in codes(rep) and g(rep, "G1").status.value == "fail"


def test_scope_none_and_company_scope_without_company_are_informational(cfg, ctx):
    [rep] = run(cfg, ctx, indirect(scope="none", upstream=up("none", 1)))
    assert "upstream_scope_none_but_event_extracted" in rep.conflict_flags and rep.decision == Decision.PASS
    [rep] = run(cfg, ctx, indirect(scope="company", upstream=up("company")))
    assert "upstream_scope_company_without_company_id" in rep.conflict_flags and rep.decision == Decision.PASS
    assert "company_scope_without_company_id" not in codes(rep)


def test_config_refuses_enabling_deferred_scope_grounding():
    with pytest.raises(ConfigError):
        load_config(overrides={"guardrails": {"G2_target_grounding": {"scope_grounding": {"enabled": True}}}})


# preserved v0.3 lexical scope check: research mode only (no decision effect in the production config)
RESEARCH_SCOPE = {"enabled": True, "status": "research"}


def research(cfg, **kw):
    cfg["guardrails"]["G2_target_grounding"]["scope_grounding"].update(RESEARCH_SCOPE, **kw)
    return cfg


@pytest.mark.parametrize("text,scope", [(CBE, "market"), (SECTOR, "sector"), (GAS, "exposure")])
def test_research_mode_lexical_scope_check_preserved(cfg, ctx, text, scope):
    [rep] = run(research(cfg), ctx, indirect(text, scope))
    g2 = g(rep, "G2")
    assert g2.details["path"] == "scope_research" and g2.details["checks"]["scope_grounding"] == "pass"


def test_research_mode_unverified_scope_and_other_cues(cfg, ctx):
    [rep] = run(research(cfg), ctx, indirect(NEUTRAL, "exposure"))
    assert g(rep, "G2").status.value == "not_evaluated" and "scope_grounding_unverified" in g(rep, "G2").flags
    [rep] = run(research(cfg, unverified_policy="flag"), ctx, indirect(SECTOR, "exposure"))
    assert g(rep, "G2").status.value == "flag" and "sector" in g(rep, "G2").details["other_scope_cues_in_evidence"]


def test_g2_indirect_with_valid_optional_company(cfg, ctx, resolver):
    [rep] = run(cfg, ctx, indirect(companies=[make_company()]), company_resolver=resolver)
    g2 = g(rep, "G2")
    assert rep.record_kind == "event_company" and rep.news_origin == "indirect"
    assert g2.details["path"] == "company" and g2.details["checks"]["company_resolution"] == "pass"
    assert rep.canonical_company_id == CID and rep.financial_scope == "market"


def test_g2_indirect_with_invalid_optional_company_is_not_ignored(cfg, ctx, resolver):
    [rep] = run(cfg, ctx, indirect(companies=[make_company(company_id="XXXX")]), company_resolver=resolver)
    assert "company_id_unknown" in codes(rep) and rep.decision == Decision.REVIEW


# ----------------------------------------------------------------- decision rules
def test_missing_company_never_reviews_company_independent_indirect(cfg, ctx):
    [rep] = run(cfg, ctx, indirect())
    assert rep.decision == Decision.PASS
    assert "missing_affected_companies" not in codes(rep) and g(rep, "G1").status.value == "pass"


def test_direct_missing_company_still_follows_error_policy(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(make_event(affected_companies=[])))
    assert "missing_affected_companies" in codes(rep) and rep.decision == Decision.REVIEW


def test_g4_scope_event_has_no_llm_laya_comparison(cfg, ctx):
    [rep] = run(cfg, ctx, indirect(laya=make_laya(0.1, 0.8, 0.1, predicted_sentiment="negative")))
    assert rep.diagnostics["llm_laya_comparison"].startswith("not_applicable")
    assert rep.vector_9d["D1_sentiment_polarity"] is None and rep.vector_9d["D7_positive_probability"] == 0.1


def test_mixed_polarities_are_not_compared_with_one_article_label(cfg, ctx):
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


def test_both_origins_are_flagged_not_merged(cfg, ctx):
    ps = packets_for() + indirect(EVIDENCE, "sector", companies=[make_company()])
    reps = run(cfg, ctx, ps)
    assert len({r.packet_id for r in reps}) == 2 and {r.news_origin for r in reps} == {"direct", "indirect"}
    assert all("processed_in_both_origins" in r.conflict_flags for r in reps)
    assert all(r.decision != Decision.REJECT for r in reps)


def test_scope_level_duplicates_without_company_ids(cfg, ctx):
    reps = run(cfg, ctx, indirect() + indirect())
    assert [r.decision for r in reps] == [Decision.PASS, Decision.REJECT]
    assert "duplicate_article" in codes(reps[1])


def test_duplicate_event_inside_one_output(cfg, ctx):
    reps = run(cfg, ctx, packets_for(output={"events": [make_event(), make_event()]}))
    assert "duplicate_event" not in codes(reps[0]) and "duplicate_event" in codes(reps[1])


# ----------------------------------------------------------------- metrics, report, Level-2 file
def test_metrics_use_applicable_denominators(cfg, ctx, resolver):
    reps = run(cfg, ctx, packets_for() + indirect() + indirect(NEUTRAL, "sector", article_id="X2"),
               company_resolver=resolver)
    m = label_free_metrics(reps, n_input_articles=3)
    assert m["direct_company_id_resolution"] == {"attempted": 1, "resolved": 1, "rate": 1.0}
    ci = m["indirect_company_independent"]
    assert ci["units"] == 2 and ci["g2_status"] == {"not_applicable": 2} and ci["decisions"] == {"PASS": 2}
    assert m["per_guardrail"]["G2"]["passed"] == 1           # only the Direct company; NA never counted as pass
    assert m["llm_laya_agreement"]["comparable"] == 1           # only the Direct company target
    assert m["per_guardrail"]["G5"]["disabled"] == 3 and m["per_guardrail"]["G5"]["passed"] == 0
    assert m["breakdowns"]["by_origin"]["indirect"] == {"PASS": 2}
    eg = m["direct_entity_grounding"]
    assert eg["entity_layer_candidates"] == {"eligible": 1, "evaluated": 1, "passed": 1, "failed": 0,
                                             "not_evaluated": 0, "rate": 1.0}
    assert eg["entity_mention"]["evaluated"] == 0 and eg["entity_mention"]["not_evaluated"] == 1   # no aliases
    assert m["per_guardrail"]["G8"]["evaluated"] == 3          # logged counts as executed


def test_entity_grounding_is_reported_separately_from_id_validation(cfg, ctx, resolver):
    # ticker instead of canonical ID: G2 fails on the ID rule, but the company IS named in the article
    reps = run(cfg, ctx, packets_for(company=make_company(company_id="ABUK")), company_resolver=resolver,
               company_aliases={CID: ["ابوقير للاسمده"]})
    m = label_free_metrics(reps, n_input_articles=1)
    assert m["direct_target_validation"]["failed"] == 1
    assert m["direct_entity_grounding"]["entity_mention"]["passed"] == 1
    assert m["direct_entity_grounding"]["company_id_format"]["failed"] == 1


def test_unified_files_end_to_end(tmp_path):
    def wj(name, rows):
        p = tmp_path / name
        p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
        return p
    arts = wj("a.jsonl", [
        {"article_id": "D1", "article_text": TEXT, "published_at": "2021-09-01T10:00:00+02:00",
         "effective_trade_date": "2021-09-01", "company_ids": [CID]},
        {"article_id": "I1", "article_text": "خبر\n" + CBE, "published_at": "2021-09-01T10:00:00+02:00",
         "effective_trade_date": "2021-09-01", "company_ids": []}])
    exts = wj("e.jsonl", [{"article_id": "D1", "output": {"events": [make_event()]}},
                          {"article_id": "I1", "output": {"events": [make_event(event_type="other", evidence_text=CBE,
                                                                                event_status="announced",
                                                                                affected_companies=[])]}}])
    upst = wj("u.jsonl", [{"article_id": "I1", "relevance_score": 4, "scope": "market"}])
    res = evaluate_files(arts, exts, tmp_path / "out", indirect_upstream_path=upst)
    assert {r.news_origin: r.decision.value for r in res["reports"]} == {"direct": "PASS", "indirect": "PASS"}
    l2 = [json.loads(x) for x in (tmp_path / "out" / "level2_input.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {r["news_origin"] for r in l2} == {"direct", "indirect"} and len(l2) == 2
    ind = next(r for r in l2 if r["news_origin"] == "indirect")
    assert ind["target_type"] == "scope" and ind["company_id"] is None and ind["upstream"]["scope"] == "market"
    assert not (tmp_path / "out" / "level2_indirect_input.jsonl").exists()     # obsolete separate file
    md = (tmp_path / "out" / "evaluation_report.md").read_text(encoding="utf-8")
    assert "G5 Financial Logic is DISABLED" in md and "By news origin" in md


def test_config_validation():
    with pytest.raises(ConfigError):
        load_config(overrides={"guardrail_applicability": {"event_scope": {"G4": "mandatory"}}})
    with pytest.raises(ConfigError):
        load_config(overrides={"guardrail_applicability": {"indirect_relevance": {"G2": "mandatory"}}})
    with pytest.raises(ConfigError):
        load_config(overrides={"guardrails": {"G3_evidence_grounding": {"pass_levels": ["approximate"]}}})
    with pytest.raises(ConfigError):
        load_config(overrides={"guardrails": {"G2_target_grounding": {"scope_grounding": {"unverified_policy": "x"}}}})


def test_build_packets_never_fabricates_company_for_scope_events():
    [p] = build_packets(make_article(company_ids=[]), {"events": [make_event(affected_companies=[])]}, None,
                        news_origin="indirect", upstream=up("sector"))
    assert p.record_kind == "event_scope" and p.company_id is None and p.company is None
    assert p.packet_id == "17407|indirect|e0|scope:sector|a0"
