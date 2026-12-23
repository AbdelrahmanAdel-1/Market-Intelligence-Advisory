"""G5 context-aware financial logic: synthetic and metamorphic tests.

Synthetic sentences test the rules as written; they say nothing about real-world accuracy.
"""
import pytest

from el_helpers import make_article, make_event, packets_for, without_mention_check
from egx_mi.nlp.evaluation_layer.contracts import Decision
from egx_mi.nlp.evaluation_layer.financial_logic import (AMBIGUOUS, CONSISTENT, CONTRADICTION, NOT_APPLICABLE,
                                                         RULES, evaluate_financial_logic as fl)
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets

PROFIT_UP = "ارتفع صافي أرباح الشركة بنسبة 20% خلال الربع الأول"
PROFIT_DOWN = "تراجعت أرباح الشركة بنسبة 15% خلال الربع الأول"
LOSS_UP = "ارتفاع خسائر الشركة خلال العام المالي"
LOSS_DOWN = "تراجع خسائر الشركة خلال العام المالي"


@pytest.mark.parametrize("text,pol,outcome,sev", [
    (PROFIT_UP, "positive", CONSISTENT, None),
    (PROFIT_UP, "negative", CONTRADICTION, "hard"),
    (PROFIT_DOWN, "negative", CONSISTENT, None),
    (PROFIT_DOWN, "positive", CONTRADICTION, "hard"),
    (LOSS_UP, "negative", CONSISTENT, None),
    (LOSS_UP, "positive", CONTRADICTION, "hard"),
    (LOSS_DOWN, "positive", CONSISTENT, None),               # losses narrowing is positive
    (LOSS_DOWN, "negative", CONTRADICTION, "hard"),
    ("الشركة تحولت إلى الربحية في الربع الثاني", "positive", CONSISTENT, None),
    ("الشركة تحولت إلى الربحية في الربع الثاني", "negative", CONTRADICTION, "hard"),
])
def test_profit_and_loss_rules(text, pol, outcome, sev):
    r = fl(text, pol)
    assert (r.outcome, r.severity) == (outcome, sev)


def test_revenue_is_not_profit_soft_only():
    r = fl("ارتفعت إيرادات الشركة بنسبة 30%", "negative")
    assert r.outcome == CONTRADICTION and r.severity == "soft"
    assert fl("ارتفعت إيرادات الشركة بنسبة 30%", "positive").outcome == CONSISTENT


def test_revenue_up_profit_down_follows_the_hard_rule():
    r = fl("ارتفعت الإيرادات بينما تراجع صافي الربح", "negative")
    assert r.outcome == CONSISTENT and "mixed_signals" in r.flags
    r = fl("ارتفعت الإيرادات بينما تراجع صافي الربح", "positive")
    assert r.outcome == CONTRADICTION and r.severity == "hard"


def test_costs_up_is_soft_negative():
    r = fl("ارتفاع تكاليف الإنتاج خلال الفترة", "positive")
    assert r.outcome == CONTRADICTION and r.severity == "soft"
    assert fl("انخفاض تكاليف التشغيل", "positive").outcome == CONSISTENT


def test_debt_is_not_automatically_negative():
    assert fl("زيادة مديونية الشركة لتمويل التوسعات", "positive").outcome == AMBIGUOUS
    assert fl("زيادة مديونية الشركة لتمويل التوسعات", "negative").outcome == AMBIGUOUS
    r = fl("سداد الشركة لقروض بقيمة مليار جنيه", "negative")
    assert r.outcome == CONTRADICTION and r.severity == "soft"


def test_dividends_are_soft():
    r = fl("قررت الشركة إلغاء توزيعات الأرباح", "positive")
    assert r.outcome == CONTRADICTION and r.severity == "soft"
    assert all(s["variable"] != "profit" for s in r.signals)   # "توزيعات الأرباح" is a dividend, not profit


@pytest.mark.parametrize("pol", ["positive", "negative"])
def test_negation_is_not_inversion(pol):
    r = fl("لم ترتفع أرباح الشركة خلال الربع", pol)
    assert r.outcome == AMBIGUOUS and "FL-11" in r.rules_fired


def test_expected_is_not_confirmed():
    r = fl("تتوقع الشركة ارتفاع أرباحها خلال العام المقبل", "negative")
    assert r.outcome == CONTRADICTION and r.severity == "soft" and "expected_not_confirmed" in r.flags
    r = fl(PROFIT_UP, "negative", event_type="financial_guidance")
    assert r.severity == "soft"


def test_conditional_is_ambiguous():
    assert fl("إذا ارتفعت أرباح الشركة فستوزع كوبون", "negative").outcome == AMBIGUOUS


def test_interest_rate_needs_exposure():
    text = "رفع البنك المركزي سعر الفائدة بواقع 200 نقطة أساس"
    r = fl(text, "negative")
    assert r.outcome == AMBIGUOUS and "exposure_unknown" in r.flags
    assert fl(text, "negative", exposures={"interest_rate": "net_borrower"}).outcome == CONSISTENT
    r = fl(text, "positive", exposures={"interest_rate": "net_borrower"})
    assert r.outcome == CONTRADICTION and r.severity == "soft"
    assert fl(text, "positive", exposures={"interest_rate": "net_lender"}).outcome == CONSISTENT


def test_fx_and_commodities_need_exposure():
    fx = "ارتفاع سعر الدولار أمام الجنيه"
    assert fl(fx, "positive").outcome == AMBIGUOUS
    assert fl(fx, "positive", exposures={"fx": "exporter"}).outcome == CONSISTENT
    assert fl(fx, "negative", exposures={"fx": "importer"}).outcome == CONSISTENT
    com = "ارتفاع أسعار الأسمدة عالميا"
    assert fl(com, "positive").outcome == AMBIGUOUS
    assert fl(com, "positive", exposures={"commodity": "producer"}).outcome == CONSISTENT
    assert fl(com, "positive", exposures={"commodity": "consumer"}).severity == "soft"


def test_opposite_hard_signals_are_mixed():
    r = fl("ارتفاع أرباح الشركة وارتفاع خسائر الشركة التابعة", "positive")
    assert r.outcome == AMBIGUOUS and "mixed_signals" in r.flags


def test_neutral_with_directional_evidence_is_recorded_not_rejected():
    r = fl(PROFIT_UP, "neutral")
    assert r.outcome == AMBIGUOUS and "neutral_despite_directional_evidence" in r.flags


def test_company_impact_vs_article_sentiment():
    # A competitor's profit drop reported in the evidence: an indirect relation downgrades to soft.
    r = fl("تراجعت أرباح المنافس الرئيسي في السوق", "positive", relation="indirect")
    assert r.outcome == CONTRADICTION and r.severity == "soft"
    r = fl(PROFIT_DOWN, "positive", target_aliases=["ابوقير"])
    assert r.severity == "soft"                               # target not named in the evidence


def test_no_financial_variable_is_not_applicable():
    assert fl("عقد مجلس الإدارة اجتماعه الدوري لمناقشة جدول الأعمال", "positive").outcome == NOT_APPLICABLE


def test_rule_inventory_is_complete():
    ids = [r["id"] for r in RULES]
    assert ids == [f"FL-{i:02d}" for i in range(1, 17)]
    assert all({"principle", "variables", "severity", "exceptions", "ambiguity"} <= set(r) for r in RULES)


# --------------------------------------------------------------------------- metamorphic relations
BASES = [PROFIT_UP, PROFIT_DOWN, LOSS_UP, LOSS_DOWN, "ارتفعت إيرادات الشركة", "ارتفاع تكاليف الإنتاج"]


@pytest.mark.parametrize("text", BASES)
@pytest.mark.parametrize("pol", ["positive", "negative", "neutral"])
def test_mr_irrelevant_context_and_numbers_do_not_change_outcome(text, pol):
    base = fl(text, pol).outcome
    assert fl("وفقا للبيان الصادر اليوم " + text, pol).outcome == base
    assert fl(text.replace("20", "35").replace("15", "40").replace("30", "12"), pol).outcome == base
    assert fl(text.replace("أ", "ا").replace("إ", "ا"), pol).outcome == base


@pytest.mark.parametrize("up,down", [(PROFIT_UP, "تراجع صافي أرباح الشركة بنسبة 20% خلال الربع الأول"),
                                     (LOSS_UP, LOSS_DOWN)])
def test_mr_flipping_direction_flips_hard_outcome(up, down):
    for pol in ("positive", "negative"):
        a, b = fl(up, pol).outcome, fl(down, pol).outcome
        assert {a, b} == {CONSISTENT, CONTRADICTION}


def test_mr_swapping_profit_and_loss_flips_implication():
    assert fl("ارتفاع أرباح الشركة", "positive").outcome == CONSISTENT
    assert fl("ارتفاع خسائر الشركة", "positive").outcome == CONTRADICTION


@pytest.mark.parametrize("text", BASES)
@pytest.mark.parametrize("pol", ["positive", "negative"])
def test_mr_negation_and_modality_never_create_a_hard_contradiction(text, pol):
    assert fl("لم " + text, pol).severity != "hard"
    assert fl("من المتوقع " + text, pol).severity != "hard"
    assert fl("في حال " + text, pol).outcome in (AMBIGUOUS, NOT_APPLICABLE)


# --------------------------------------------------------------------------- integration (research mode only)
# G5 is DEFERRED in the production config: the engine is not executed and cannot affect decisions (tested in
# test_guardrails_and_decisions.py). The preserved v0.2 integration is exercised here only with an explicit
# research override, so the code stays tested for the future financial-reasoning phase.
RESEARCH_G5 = {"enabled": True, "mandatory": True, "status": "research", "affects_decision": True}


def _run(cfg, ctx, text, pol, relation="direct"):
    cfg["guardrails"]["G5_financial_logic"].update(RESEARCH_G5)    # official Direct contract (v0.6)
    art = make_article(article_text="خبر\n" + text)
    comp = {"company_id": "EGXCO_EGS38191C010", "relation": relation, "sentiment_polarity": pol,
            "sentiment_intensity": 0.0 if pol == "neutral" else 0.6}
    ev = make_event(event_type="earnings", evidence_text=text, event_description="results",
                    event_status="announced", affected_companies=[comp])
    # the research engine uses target aliases to scope a contradiction to the company; these unit texts name no
    # company, so they run without an alias reference (G2 mention check switched off by the tests below)
    ctx = {k: v for k, v in ctx.items() if k != "company_aliases"}
    return evaluate_packets(packets_for(ev, article=art), cfg, ctx)[0]


def test_production_config_never_executes_the_engine(cfg, ctx):
    without_mention_check(cfg)              # fixture text does not name the target company
    rep = evaluate_packets(packets_for(make_event(evidence_text=PROFIT_UP),
                                       article=make_article(article_text="خبر\n" + PROFIT_UP),
                                       company={"company_id": "EGXCO_EGS38191C010", "sentiment_polarity": "negative",
                                                "sentiment_intensity": 0.5}), cfg, ctx)[0]
    g5 = next(r for r in rep.results if r.guardrail == "G5")
    assert g5.status.value == "disabled" and "logic_outcome" not in g5.details and rep.decision == Decision.PASS


def test_config_refuses_enabling_g5_while_deferred():
    from egx_mi.nlp.evaluation_layer.config import ConfigError, load_config
    with pytest.raises(ConfigError):
        load_config(overrides={"guardrails": {"G5_financial_logic": {"enabled": True}}})


def test_hard_contradiction_goes_to_review_and_prediction_is_unchanged(cfg, ctx):
    without_mention_check(cfg)              # fixture text does not name the target company
    rep = _run(cfg, ctx, PROFIT_UP, "negative")
    assert rep.decision == Decision.REVIEW and "financial_direction_contradiction" in {e.code for e in rep.errors}
    assert rep.vector_9d["D1_sentiment_polarity"] == "negative"          # validated, not rewritten
    g5 = next(r for r in rep.results if r.guardrail == "G5")
    assert g5.details["logic_outcome"] == CONTRADICTION and "FL-01" in g5.details["rules_fired"]


def test_soft_contradiction_and_ambiguity_do_not_block(cfg, ctx):
    without_mention_check(cfg)              # fixture text does not name the target company
    rep = _run(cfg, ctx, "ارتفعت إيرادات الشركة بنسبة 30%", "negative")
    assert rep.decision == Decision.PASS and "soft_financial_contradiction" in rep.conflict_flags
    rep = _run(cfg, ctx, "رفع البنك المركزي سعر الفائدة", "negative")
    assert rep.decision == Decision.PASS and "financial_logic_ambiguous" in rep.conflict_flags


def test_exposure_context_is_used_when_supplied(cfg, ctx):
    without_mention_check(cfg)              # fixture text does not name the target company
    rep = _run(cfg, {**ctx, "company_exposures": {"EGXCO_EGS38191C010": {"interest_rate": "net_borrower"}}},
               "رفع البنك المركزي سعر الفائدة", "positive")
    assert "soft_financial_contradiction" in rep.conflict_flags and rep.decision == Decision.PASS
