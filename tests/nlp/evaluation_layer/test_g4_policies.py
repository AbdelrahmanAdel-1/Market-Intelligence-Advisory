"""G4 v1.5: cross-scope policies (strict / context / advisory) and the self-consistency rules. Synthetic records only."""
import copy

import pytest
from el_helpers import ALIASES, CID, base_cfg, cfg, ctx, make_article, packets_for  # noqa: F401
from test_evaluation_layer import agreeing_laya, full_laya
from test_g4_cross_signal import BOTH, CODE, E1, E2, E3, PALM, codes, ev, evaluate, g4

from egx_mi.nlp.evaluation_layer.adapters import build_packets
from egx_mi.nlp.evaluation_layer.config import ConfigError, load_config
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets

WARN = "cross_scope_disagreement_warning"
FLAT = "وتعاقدت ابوقير للاسمدة مع شركة استشارات لتقديم خدمات هندسية"       # no financial variable with a direction
DOWN = "تراجعت أرباح شركة ابوقير للاسمدة بنسبة 20% خلال العام المالي"


def policy(cfg, name, negative="off"):
    cfg["guardrails"]["G4_independent_signals"].update(unexplained_disagreement=name,
                                                       unsupported_negative_article_label=negative)
    return cfg


def run(cfg, ctx, *articles):
    """[(article fields, events, laya)] -> reports of one evaluation run."""
    packets = []
    for fields, events, laya in articles:
        art = make_article(company_ids=[CID, PALM], **fields)
        packets += build_packets(art, {"events": events, "confidence": 0.9}, laya, {"model_name": "jais"})
    return evaluate_packets(packets, cfg, {**ctx, "company_aliases": {**ALIASES, PALM: ["بالم هيلز للتعمير"]}})


def one(cfg, ctx, quote, pol, laya):
    [r] = run(cfg, ctx, ({"article_text": f"ابوقير للاسمدة\n\n{quote}"}, [ev(quote, (CID, pol))], laya))
    return r


@pytest.mark.parametrize("quote,pol,lab,basis,passes", [
    (FLAT, "neutral", "positive", "no_stated_financial_direction", True),
    (FLAT, "neutral", "negative", "no_stated_financial_direction", True),
    (E1, "neutral", "positive", "neutral_label_ignores_stated_direction", False),        # profits rose
    (E1, "positive", "neutral", "quote_supports_event_sentiment", True),
    (E1, "positive", "negative", "quote_supports_event_sentiment", True),
    (FLAT, "positive", "negative", "direction_not_supported_by_quote_rules", False),
    (FLAT, "negative", "positive", "direction_not_supported_by_quote_rules", False),
    (E1, "negative", "positive", "quote_contradicts_event_sentiment", False),
    (E1, "negative", "neutral", "quote_contradicts_event_sentiment", False),
    (DOWN, "negative", "positive", "quote_supports_event_sentiment", True)])
def test_context_policy_decides_from_the_quote(cfg, ctx, quote, pol, lab, basis, passes):
    r = one(policy(cfg, "context"), ctx, quote, pol, agreeing_laya(lab))
    d = g4(r).details["disagreement"]
    assert d["basis"] == basis and d["status"] == ("warning" if passes else "material")
    assert r.decision.value == ("PASS" if passes else "REVIEW") and r.enters_level2 is passes
    assert (WARN in r.conflict_flags) is passes and (CODE in codes(r)) is not passes
    assert r.vector_9d["D1_sentiment_polarity"] == pol                              # never rewritten


@pytest.mark.parametrize("pos,neg,passes", [(0.3, 0.1, True), (0.1, 0.3, False), (0.2, 0.2, False)])
def test_context_policy_reads_the_article_probabilities(cfg, ctx, pos, neg, passes):
    lay = dict(agreeing_laya("neutral"), sentiment_positive_probability=pos, sentiment_negative_probability=neg,
               sentiment_neutral_probability=round(1 - pos - neg, 6))
    for k in ("aggregation_results", "aggregation"):
        lay.pop(k, None)
    d = g4(one(policy(cfg, "context"), ctx, FLAT, "positive", lay)).details["disagreement"]
    assert (d["status"] == "warning") is passes


@pytest.mark.parametrize("pol,lab", [("neutral", "positive"), ("positive", "negative"), ("negative", "neutral")])
def test_advisory_policy_blocks_only_a_contradicted_quote(cfg, ctx, pol, lab):
    policy(cfg, "advisory")
    r = one(cfg, ctx, FLAT, pol, agreeing_laya(lab))
    assert r.decision.value == "PASS" and WARN in r.conflict_flags
    assert one(cfg, ctx, E1, "negative", agreeing_laya("positive")).decision.value == "REVIEW"


@pytest.mark.parametrize("name", ["review", "context", "advisory"])
def test_every_policy_passes_agreement_and_blocks_bad_laya_records(cfg, ctx, name):
    policy(cfg, name)
    e = [ev(E1, (CID, "positive"))]
    [r] = evaluate(cfg, ctx, e, agreeing_laya("positive"))
    assert r.decision.value == "PASS" and WARN not in r.conflict_flags
    assert codes(evaluate(cfg, ctx, e, None)[0]) == {"missing_laya_record"}
    assert codes(evaluate(cfg, ctx, e, dict(agreeing_laya(), article_id="9"))[0]) == {"article_id_mismatch"}
    assert not evaluate(cfg, ctx, e, dict(agreeing_laya(), sentiment_positive_probability=0.9))[0].enters_level2


def test_negative_article_label_needs_a_negative_event(cfg, ctx):
    policy(cfg, "context", negative="review")
    r = one(cfg, ctx, FLAT, "neutral", agreeing_laya("negative"))
    assert g4(r).details["disagreement"]["basis"] == "negative_article_label_without_negative_event"
    assert r.decision.value == "REVIEW"
    assert one(cfg, ctx, FLAT, "neutral", agreeing_laya("positive")).decision.value == "PASS"
    assert one(cfg, ctx, DOWN, "negative", agreeing_laya("negative")).decision.value == "PASS"
    reps = evaluate(cfg, ctx, [ev(E1, (CID, "positive")), ev(E3, (CID, "negative"))], agreeing_laya("negative"))
    assert [x.decision.value for x in reps] == ["PASS", "PASS"]                     # E3 carries the label


def test_article_with_all_three_sentiments_and_two_companies(cfg, ctx):
    policy(cfg, "context", negative="review")
    events = [ev(E1, (CID, "positive")), ev(E3, (CID, "negative")), ev(E2, (CID, "neutral")),
              ev(BOTH, (CID, "neutral"), (PALM, "positive"))]
    for lab in ("positive", "negative", "neutral"):
        reps = evaluate(cfg, ctx, copy.deepcopy(events), agreeing_laya(lab))
        assert len(reps) == 5 and all(r.enters_level2 for r in reps), lab


def test_one_material_unit_holds_the_whole_article(cfg, ctx):
    reps = evaluate(policy(cfg, "context"), ctx, [ev(E1, (CID, "neutral")), ev(E2, (CID, "neutral"))],
                    agreeing_laya("positive"))
    assert [r.decision.value for r in reps] == ["REVIEW", "PASS"] and not any(r.enters_level2 for r in reps)


def test_unstable_laya_label_is_a_warning_when_the_models_agree(cfg, ctx):
    lay = full_laya()
    r = one(policy(cfg, "context"), ctx, FLAT, lay["predicted_sentiment"], lay)
    assert "laya_aggregation_methods_disagree" in r.conflict_flags and r.decision.value == "PASS"


@pytest.mark.parametrize("old_key", [None, "review"])
def test_article_label_that_depends_on_the_weighting_never_blocks(cfg, ctx, old_key):
    lay = full_laya()
    if old_key:                                                       # a v1.7.0 config cannot bring the rule back
        cfg["guardrails"]["G4_independent_signals"]["weighting_changes_label"] = old_key
    lay["aggregation_results"]["equal_weighted_mean"].update(
        sentiment_positive_probability=0.4, sentiment_negative_probability=0.5, predicted_sentiment="negative")
    r = one(cfg, ctx, FLAT, "positive", lay)
    assert not codes(r) and r.enters_level2 and "laya_aggregation_methods_disagree" in r.conflict_flags


def test_one_passage_with_two_sentiments_is_review(cfg, ctx):
    events = [ev(E1, (CID, "positive")), ev(E1, (CID, "neutral"), event_type="earnings")]
    reps = evaluate(policy(cfg, "context"), ctx, events, agreeing_laya("positive"))
    assert all("inconsistent_event_sentiment" in codes(r) and r.decision.value == "REVIEW" for r in reps)
    reps = evaluate(cfg, ctx, [ev(BOTH, (CID, "positive"), (PALM, "neutral"))], agreeing_laya("positive"))
    assert not any("inconsistent_event_sentiment" in codes(r) for r in reps)        # two companies may differ


@pytest.mark.parametrize("day,number,pol,conflict", [
    ("2021-09-01", "126.2", "negative", True), ("2021-09-05", "126.2", "negative", False),
    ("2021-09-01", "50", "negative", False), ("2021-09-01", "126.2", "neutral", False)])
def test_one_transaction_with_opposite_sentiments_across_articles(cfg, ctx, day, number, pol, conflict):
    a, b = (f"باعت ابوقير للاسمدة حصة تبلغ {n} مليون سهم في صفقة واحدة {x}" for n, x in (("126.2", "أمس"), (number, "اليوم")))
    pub = day + "T10:00:00+02:00"
    reps = run(policy(cfg, "context"), ctx,
               ({"article_id": "1", "article_text": "ابوقير للاسمدة\n\n" + a}, [ev(a, (CID, "positive"))],
                dict(agreeing_laya("positive"), article_id="1")),
               ({"article_id": "2", "article_text": "ابوقير للاسمدة\n\n" + b, "published_at": pub,
                 "effective_trade_date": day}, [ev(b, (CID, pol))], dict(agreeing_laya(pol), article_id="2")))
    assert [("inconsistent_event_sentiment" in codes(r)) for r in reps] == [conflict] * 2
    assert [r.enters_level2 for r in reps] == [not conflict] * 2


@pytest.mark.parametrize("etype,quote,supported", [
    ("capital_increase", "وافقت ابوقير للاسمدة على زيادة رأسمال الشركة إلى مليار جنيه", True),
    ("capital_increase", "نجحت ابوقير للاسمدة في إتمام طرح أسهم شركة أخرى في السوق", False),
    ("stock_exchange_decision", "تراجع سهم ابوقير للاسمدة 3% خلال تعاملات اليوم في السوق", False),
    ("stock_exchange_decision", "قررت البورصة إيقاف التداول على سهم ابوقير للاسمدة", True),
    ("other", "تراجع سهم ابوقير للاسمدة 3% خلال تعاملات اليوم في السوق", True)])
def test_event_label_needs_support_in_the_quote(cfg, ctx, etype, quote, supported):
    [r] = run(cfg, ctx, ({"article_text": "ابوقير للاسمدة\n\n" + quote},
                         [ev(quote, (CID, "neutral"), event_type=etype)], agreeing_laya("neutral")))
    assert ("event_label_unsupported" in codes(r)) is not supported
    assert r.decision.value == ("PASS" if supported else "REVIEW")


@pytest.mark.parametrize("key,sub", [("unexplained_disagreement", "loose"), ("same_passage_conflict", "maybe"),
                                     ("unsupported_negative_article_label", True)])
def test_invalid_policy_values_are_refused(key, sub):
    with pytest.raises(ConfigError):
        load_config(overrides={"guardrails": {"G4_independent_signals": {key: sub}}})
