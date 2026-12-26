"""G4 v1.4: event-company sentiment (JAIS) against article-level sentiment (Laya). Software tests on synthetic records.

A disagreement is explained only by another grounded target of the same article; anything else is REVIEW, the whole
article is held, and neither model's prediction is changed."""
import copy

import pytest
from el_helpers import ALIASES, CID, base_cfg, cfg, ctx, make_article  # noqa: F401
from test_evaluation_layer import agreeing_laya, full_laya

from egx_mi.nlp.evaluation_layer.adapters import build_packets
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets

PALM = "EGXCO_EGS655L1C012"
E1 = "ارتفعت أرباح شركة ابوقير للاسمدة بنسبة 20% خلال العام المالي"
E2 = "وقررت ابوقير للاسمدة عقد الجمعية العامة العادية يوم 25 سبتمبر"
E3 = "وتراجعت مبيعات ابوقير للاسمدة خلال الربع الأخير من العام"
BOTH = "وقعت ابوقير للاسمدة عقدا مع بالم هيلز للتعمير لبيع قطعة أرض"
CODE = "material_sentiment_disagreement"


def ev(text, *targets, **kw):
    sign = {"positive": 0.6, "negative": -0.6, "neutral": 0}
    return {"event_type": "other", "event_status": "announced", "evidence_text": text, "time_horizon": "short",
            "affected_companies": [{"company_id": c, "sentiment_polarity": p, "sentiment_intensity": sign[p]}
                                   for c, p in targets], **kw}


def evaluate(cfg, ctx, events, laya):
    art = make_article(article_text=f"ابوقير للاسمدة\n\n{E1}\n\n{E2}\n\n{E3}\n\n{BOTH}", company_ids=[CID, PALM])
    ctx = {**ctx, "company_aliases": {**ALIASES, PALM: ["بالم هيلز للتعمير"]}, "laya_supplied": True}
    before = copy.deepcopy((events, laya))
    reps = evaluate_packets(build_packets(art, {"events": events, "confidence": 0.9}, laya, {"model_name": "jais"}),
                            cfg, ctx)
    assert (events, laya) == before                                     # inputs untouched
    for r in reps:                                                      # both models' values are carried as given
        if laya and r.vector_9d and r.vector_9d["D7_positive_probability"] is not None:
            assert r.vector_9d["D7_positive_probability"] == laya["sentiment_positive_probability"]
    return reps


@pytest.fixture
def strict(cfg):
    """Policy A (v1.4): every disagreement that the article's other targets do not explain is REVIEW."""
    cfg["guardrails"]["G4_independent_signals"]["unexplained_disagreement"] = "review"
    return cfg


def g4(rep):
    return next(r for r in rep.results if r.guardrail == "G4")


def codes(rep):
    return {e.code for e in rep.errors}


def outcome(reps):
    return [(r.decision.value, (g4(r).details.get("disagreement") or {}).get("status")) for r in reps]


def test_1_laya_label_against_its_own_distribution(cfg, ctx):
    lay = dict(agreeing_laya("positive"), predicted_sentiment="negative")
    [r] = evaluate(cfg, ctx, [ev(E1, (CID, "positive"))], lay)
    assert "label_probability_mismatch" in codes(r) and r.decision.value == "REVIEW" and not r.enters_level2
    assert r.diagnostics["llm_laya_comparison"].startswith("not_evaluated")      # an invalid label is never compared


def test_2_polarity_against_its_evidence_is_held_when_laya_disagrees(strict, ctx):
    [r] = evaluate(strict, ctx, [ev(E1, (CID, "negative"))], agreeing_laya("positive"))      # profits rose
    assert outcome([r]) == [("REVIEW", "unexplained")] and codes(r) == {CODE}
    assert r.vector_9d["D1_sentiment_polarity"] == "negative"                    # reported, never rewritten


def test_2_known_limit_both_models_wrong_together_is_not_detected(strict, ctx):
    """G4 compares signals; it does not read the evidence. Semantic support needs G5 (deferred) or a person."""
    [r] = evaluate(strict, ctx, [ev(E1, (CID, "negative"))], agreeing_laya("negative"))
    assert r.decision.value == "PASS"


def test_3_other_event_explains_the_article_label(strict, ctx):
    reps = evaluate(strict, ctx, [ev(E1, (CID, "positive")), ev(E2, (CID, "neutral"))], agreeing_laya("positive"))
    assert outcome(reps) == [("PASS", None), ("PASS", "explained")] and all(r.enters_level2 for r in reps)
    d = g4(reps[1]).details["disagreement"]
    assert d["reason"] == "article_label_matches_other_target" and d["supported_by"] == [reps[0].packet_id]


@pytest.mark.parametrize("pol,lab", [("neutral", "positive"), ("neutral", "negative"), ("positive", "neutral"),
                                     ("negative", "neutral"), ("positive", "negative"), ("negative", "positive")])
def test_4_comparable_disagreement_is_review(strict, ctx, pol, lab):
    [r] = evaluate(strict, ctx, [ev(E1, (CID, pol))], agreeing_laya(lab))
    assert outcome([r]) == [("REVIEW", "unexplained")] and codes(r) == {CODE} and not r.enters_level2


@pytest.mark.parametrize("lab,want", [
    ("positive", [("PASS", None), ("PASS", "explained")]),
    ("negative", [("PASS", "explained"), ("PASS", None)]),
    ("neutral", [("PASS", "explained"), ("PASS", "explained")])])
def test_5_mixed_positive_and_negative_events(strict, ctx, lab, want):
    assert outcome(evaluate(strict, ctx, [ev(E1, (CID, "positive")), ev(E3, (CID, "negative"))],
                            agreeing_laya(lab))) == want


def test_6_companies_affected_differently_by_one_event(strict, ctx):
    reps = evaluate(strict, ctx, [ev(BOTH, (CID, "positive"), (PALM, "neutral"))], agreeing_laya("positive"))
    assert outcome(reps) == [("PASS", None), ("PASS", "explained")]


def test_7_invalid_or_untraceable_probabilities(cfg, ctx):
    e = [ev(E1, (CID, "positive"))]
    [r] = evaluate(cfg, ctx, e, dict(agreeing_laya(), sentiment_positive_probability=0.9))
    assert "probabilities_do_not_sum_to_one" in codes(r) and not r.enters_level2
    [r] = evaluate(cfg, ctx, e, None)                                   # Laya ran, but not for this article
    assert codes(r) == {"missing_laya_record"} and r.decision.value == "REVIEW"
    [r] = evaluate(cfg, ctx, e, dict(agreeing_laya(), article_id="99999"))           # another article's record
    assert codes(r) == {"article_id_mismatch"} and not r.enters_level2


def test_8_mixed_article_does_not_explain_a_label_no_target_carries(strict, ctx):
    """v1.3 released both units as "not comparable"; nothing in the article supports a negative label."""
    reps = evaluate(strict, ctx, [ev(E1, (CID, "positive")), ev(E2, (CID, "neutral"))], agreeing_laya("negative"))
    assert outcome(reps) == [("REVIEW", "unexplained")] * 2


def test_8_unstable_laya_label_explains_nothing(strict, ctx):
    reps = evaluate(strict, ctx, [ev(E1, (CID, "positive")), ev(E2, (CID, "neutral"))], full_laya())
    assert outcome(reps) == [("PASS", None), ("REVIEW", "unexplained")]
    assert not any(r.enters_level2 for r in reps)                       # the PASS unit is held with its article


def test_8_one_passage_with_two_polarities_for_one_company_explains_nothing(cfg, ctx):
    reps = evaluate(cfg, ctx, [ev(E1, (CID, "positive")), ev(E1, (CID, "neutral"), event_type="earnings")],
                    agreeing_laya("positive"))
    assert reps[1].decision.value == "REVIEW" and not any(r.enters_level2 for r in reps)


def test_8_an_ungrounded_target_explains_nothing(strict, ctx):
    reps = evaluate(strict, ctx, [ev("نص غير موجود في المقال عن ابوقير للاسمدة", (CID, "positive")),
                               ev(E2, (CID, "neutral"))], agreeing_laya("positive"))
    assert "evidence_not_in_article" in codes(reps[0]) and outcome(reps)[1] == ("REVIEW", "unexplained")


def test_policy_flag_is_the_v13_behaviour(cfg, ctx):
    cfg["guardrails"]["G4_independent_signals"]["unexplained_disagreement"] = "flag"
    [r] = evaluate(cfg, ctx, [ev(E1, (CID, "neutral"))], agreeing_laya("positive"))
    assert r.decision.value == "PASS" and "laya_llm_neutral_vs_directional" in r.conflict_flags
