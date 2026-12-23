import math

import pytest

from el_helpers import (CID, EVIDENCE, make_article, make_company, make_event, make_laya, packets_for,
                        without_mention_check)
from egx_mi.nlp.evaluation_layer.contracts import Decision
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets


def run(cfg, ctx, packets, **ctx_extra):
    return evaluate_packets(packets, cfg, {**ctx, **ctx_extra})


def status(rep, g):
    return next(r.status.value for r in rep.results if r.guardrail == g)


def codes(rep):
    return {e.code for e in rep.errors}


def test_valid_packet_passes_with_9d_vector(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for())
    assert rep.decision == Decision.PASS and rep.enters_level2
    assert [status(rep, g) for g in ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8")] == \
        ["pass", "pass", "pass", "pass", "disabled", "pass", "flag", "logged"]
    # G5: financial logic is deferred -> disabled, never executed and never counted as a pass.
    # G7: no trading calendar supplied -> calendar-free lower bound, flagged.
    assert "no_trading_calendar" in rep.conflict_flags
    v = rep.vector_9d
    assert v["D1_sentiment_polarity"] == "positive" and v["D2_sentiment_intensity"] == 0.6
    assert v["D3_event_type"] == "dividends" and v["D5_time_horizon"] == "short" and v["D6_confidence"] == 0.9
    assert (v["D7_positive_probability"], v["D8_negative_probability"], v["D9_neutral_probability"]) == (0.7, 0.1, 0.2)


@pytest.mark.parametrize("bad", [-1, 6, 2.5, True, float("nan"), float("inf"), "0.7"])
def test_invalid_confidence_is_schema_failure(cfg, ctx, bad):
    [rep] = run(cfg, ctx, packets_for(make_event(confidence=bad)))
    assert status(rep, "G1") == "fail" and "invalid_range" in codes(rep)
    assert status(rep, "G6") == "not_evaluated"          # never silently passed
    assert rep.decision == Decision.REVIEW and not rep.enters_level2
    assert rep.vector_9d["D6_confidence"] is None


@pytest.mark.parametrize("field,value", [("time_horizon", "forever"), ("event_status", "maybe"),
                                         ("event_type", "lottery"), ("time_horizon", "unclear")])
def test_invalid_category(cfg, ctx, field, value):
    [rep] = run(cfg, ctx, packets_for(make_event(**{field: value})))
    assert "invalid_category" in codes(rep) and rep.decision == Decision.REVIEW


def test_normalized_record_and_extra_metadata_are_accepted_but_recorded(cfg, ctx):
    # normalized record {article_id, events[impact_scope firm_level]}; a legacy news_type "direct" is no longer part
    # of the schema: recorded, never trusted. Unknown top-level fields are flagged.
    out = {"article_id": "17407", "news_type": "direct", "note": "x", "events": [make_event(impact_scope="firm_level")]}
    [rep] = run(cfg, ctx, packets_for(output=out))
    assert rep.decision == Decision.PASS and rep.event["impact_scope"] == "firm_level"
    assert "legacy_news_type_field_ignored:model output" in rep.conflict_flags
    assert any(f.startswith("output_extra_top_level_fields:note") for f in rep.conflict_flags)


def test_python_normalization_sets_firm_level_without_a_news_origin(cfg, ctx):
    from egx_mi.nlp.evaluation_layer.adapters import normalized_record
    [p] = packets_for()
    assert p.normalized_event["impact_scope"] == "firm_level" and "impact_scope" not in p.event
    rec = normalized_record("17407", {"events": [make_event()]})
    assert set(rec) == {"article_id", "events"} and rec["events"][0]["impact_scope"] == "firm_level"


def test_invalid_model_json_is_recoverable(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(output='{"events": [ {"event_type": '))
    assert "invalid_model_json" in codes(rep) and rep.decision == Decision.REVIEW


def test_missing_article_id_is_rejected_as_invalid_data(cfg, ctx):
    art = make_article()
    del art["article_id"]
    [rep] = run(cfg, ctx, packets_for(article=art))
    assert rep.decision == Decision.REJECT and rep.reason_type == "invalid_data"


def test_duplicate_article_rejected_first_kept(cfg, ctx):
    # v0.5 policy: a repeated article occurrence is rejected as duplicate_article (G7); the first is evaluated.
    reps = run(cfg, ctx, packets_for() + packets_for())
    assert [r.decision for r in reps] == [Decision.PASS, Decision.REJECT]
    assert codes(reps[1]) == {"duplicate_article"}


def test_same_company_twice_in_event(cfg, ctx):
    # v0.7 policy: an identical repeat is rejected, the first occurrence is evaluated normally
    ev = make_event(affected_companies=[make_company(), make_company()])
    reps = run(cfg, ctx, packets_for(ev))
    assert reps[0].decision == Decision.PASS and not codes(reps[0])
    assert codes(reps[1]) == {"duplicate_company_record"} and reps[1].decision == Decision.REJECT


@pytest.mark.parametrize("pol,inten", [("neutral", 0.4), ("positive", 0.0), ("negative", 0)])
def test_polarity_intensity_contradiction(cfg, ctx, pol, inten):
    [rep] = run(cfg, ctx, packets_for(company=make_company(sentiment_polarity=pol, sentiment_intensity=inten)))
    assert "polarity_intensity_mismatch" in codes(rep)


@pytest.mark.parametrize("inten", [1.2, -0.1, "strong", float("nan"), True])
def test_intensity_range_official_contract(cfg, ctx, inten):
    [rep] = run(cfg, ctx, packets_for(company=make_company(sentiment_intensity=inten)))
    assert "invalid_range" in codes(rep) and rep.decision == Decision.REVIEW


def test_numeric_intensity_profile(cfg, ctx):
    cfg["active_schema_profile"] = "llm_poc_numeric"
    ev = {"event_type": "dividends", "event_status": "proposed", "evidence_text": EVIDENCE, "time_horizon": "short",
          "confidence": 0.7, "affected_companies": [{"company_id": CID, "sentiment_polarity": "neutral",
                                                     "sentiment_intensity": 0.0}]}
    [ok] = run(cfg, ctx, packets_for(ev, laya=None))
    assert ok.decision == Decision.PASS
    [bad] = run(cfg, ctx, packets_for(dict(ev, affected_companies=[{"company_id": CID, "sentiment_polarity": "positive",
                                                                    "sentiment_intensity": 0.0}]), laya=None))
    assert "polarity_intensity_mismatch" in codes(bad)


def test_laya_probability_errors(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(laya=make_laya(0.7, 0.3, 0.2)))
    assert "probabilities_do_not_sum_to_one" in codes(rep)
    [rep] = run(cfg, ctx, packets_for(laya=make_laya(0.1, 0.8, 0.1)))      # label says positive
    assert "label_probability_mismatch" in codes(rep)
    [rep] = run(cfg, ctx, packets_for(laya=make_laya(float("nan"), 0.5, 0.5)))
    assert "invalid_probability" in codes(rep)


def test_laya_qwen_conflict_is_flag_not_rejection(cfg, ctx):
    lay = make_laya(0.1, 0.8, 0.1, predicted_sentiment="negative")
    [rep] = run(cfg, ctx, packets_for(laya=lay))
    assert status(rep, "G4") == "flag" and "laya_llm_opposite_direction" in rep.conflict_flags
    assert rep.decision == Decision.PASS
    assert rep.vector_9d["D1_sentiment_polarity"] == "positive"     # no cross-model correction


def test_missing_laya_means_g4_not_evaluated(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(laya=None))
    assert status(rep, "G4") == "not_evaluated" and rep.decision == Decision.PASS
    assert rep.vector_9d["D7_positive_probability"] is None


def test_evidence_not_in_article(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(make_event(evidence_text="هذه الجملة غير موجودة في نص الخبر الأصلي")))
    assert "evidence_not_in_article" in codes(rep) and rep.decision == Decision.REVIEW


def test_previous_g5_contradiction_case_no_longer_affects_the_decision(cfg, ctx):
    without_mention_check(cfg)              # fixture text does not name the target company
    # v0.2 rejected "profit fell" + positive polarity as a hard contradiction (REVIEW). G5 is deferred:
    # the engine is not executed and cannot influence the decision; G1/G3 stay active.
    ev_text = "تراجع صافي أرباح الشركة خلال الربع الأول"
    art = make_article(article_text="خبر\n" + ev_text + " مقارنة بالعام الماضي")
    [rep] = run(cfg, ctx, packets_for(make_event(evidence_text=ev_text, event_type="earnings",
                                                 event_status="completed"), article=art))
    assert status(rep, "G5") == "disabled" and rep.decision == Decision.PASS
    assert "financial_direction_contradiction" not in codes(rep)
    g5 = next(r for r in rep.results if r.guardrail == "G5")
    assert g5.details["executed"] is False and g5.details["affects_decision"] is False and not g5.mandatory


def test_previous_g5_ambiguity_case_is_not_flagged(cfg, ctx):
    without_mention_check(cfg)              # fixture text does not name the target company
    ev_text = "لم ترتفع خسائر الشركة خلال الربع الأول من العام"
    art = make_article(article_text="خبر\n" + ev_text)
    [rep] = run(cfg, ctx, packets_for(make_event(evidence_text=ev_text), article=art))
    assert "financial_logic_ambiguous" not in rep.conflict_flags and rep.decision == Decision.PASS


def test_disabling_g5_does_not_disable_other_guardrails(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(make_event(confidence=0.2, evidence_text="نص غير موجود في المقال إطلاقا"),
                                      company=make_company(sentiment_polarity="neutral", sentiment_intensity=0.3)))
    assert {"low_confidence", "evidence_not_in_article", "polarity_intensity_mismatch"} <= codes(rep)
    assert status(rep, "G5") == "disabled" and rep.decision == Decision.REVIEW


def test_company_not_in_candidates_is_recoverable(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(company=make_company(company_id="EGXCO_INVENTED")))
    assert "company_not_in_candidates" in codes(rep) and rep.decision == Decision.REVIEW


def test_alias_check(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(), company_aliases={CID: ["شركه لا تظهر"]})
    assert "company_not_mentioned" in codes(rep)


def test_low_confidence_never_overridden_and_high_confidence_does_not_rescue(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(make_event(confidence=0.2)))
    assert "low_confidence" in codes(rep) and rep.decision == Decision.REVIEW
    [rep] = run(cfg, ctx, packets_for(make_event(confidence=1.0, evidence_text="نص غير موجود في المقال إطلاقا")))
    assert rep.decision == Decision.REVIEW


def test_budget_exhausted_becomes_unresolved_reject(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(make_event(confidence=0.2), attempt=2))
    assert rep.decision == Decision.REJECT and rep.reason_type == "unresolved_prediction"


def test_temporal_rules(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(article=make_article(published_at="2027-01-01T10:00:00+02:00",
                                                           effective_trade_date="2027-01-01")))
    assert "published_in_future" in codes(rep) and rep.decision == Decision.REJECT
    # 15:00 Cairo is after the 14:30 cutoff, so the same day is look-ahead
    [rep] = run(cfg, ctx, packets_for(article=make_article(published_at="2021-09-01T15:00:00+02:00")))
    assert "effective_date_lookahead" in codes(rep) and rep.reason_type == "invalid_data"
    [rep] = run(cfg, ctx, packets_for(article=make_article(published_at="not a date")))
    assert "invalid_published_at" in codes(rep)
    [rep] = run(cfg, ctx, packets_for(), decision_cutoff=make_dt("2021-08-31T00:00:00+02:00"))
    assert "after_decision_cutoff" in codes(rep)


def make_dt(s):
    from datetime import datetime
    return datetime.fromisoformat(s)


def test_missing_mandatory_input_is_not_a_pass(cfg, ctx):
    without_mention_check(cfg)              # fixture text does not name the target company
    [rep] = run(cfg, ctx, packets_for(article=make_article(company_ids=[])))
    assert status(rep, "G2") == "not_evaluated" and rep.decision == Decision.REVIEW
    assert rep.reason_type == "incomplete_evaluation"


def test_empty_events_with_laya_gives_sentiment_packet(cfg, ctx):
    pk = packets_for(output={"events": []})
    assert len(pk) == 1 and pk[0].record_kind == "article_sentiment"
    [rep] = run(cfg, ctx, pk)
    assert rep.decision == Decision.PASS and status(rep, "G3") == "not_applicable"
    # v0.7 (G4-06): without Laya the article still yields one auditable REVIEW record, nothing fabricated
    [p] = packets_for(output={"events": []}, laya=None)
    [rep] = run(cfg, ctx, [p])
    assert p.record_kind == "article_sentiment" and codes(rep) == {"missing_laya_record"}
    assert rep.decision == Decision.REVIEW and not rep.enters_level2 and rep.vector_9d is None


def test_direct_event_without_company_is_an_error_in_official_profile(cfg, ctx):
    [rep] = run(cfg, ctx, packets_for(make_event(affected_companies=[])))
    assert "missing_affected_companies" in codes(rep) and rep.decision == Decision.REVIEW


def test_disabled_guardrail_reports_disabled_never_pass(cfg, ctx):
    cfg["guardrails"]["G4_independent_signals"]["enabled"] = False
    [rep] = run(cfg, ctx, packets_for())
    assert status(rep, "G4") == "disabled" and status(rep, "G5") == "disabled"


def test_empty_input(cfg, ctx):
    assert run(cfg, ctx, []) == []


def test_nan_is_not_finite():
    from egx_mi.nlp.evaluation_layer.guardrails import in_unit_interval, is_finite_number
    assert not is_finite_number(math.nan) and not is_finite_number(True)
    assert in_unit_interval(0) and in_unit_interval(1.0)


def test_truncated_generation_is_a_g1_error_even_if_json_parses(cfg, ctx):
    from egx_mi.nlp.evaluation_layer.adapters import build_packets
    out = {"article_id": "17407", "news_type": "direct", "events": [make_event()]}
    [p] = build_packets(make_article(), out, make_laya(), generation={"done_reason": "length", "eval_count": 900,
                                                                       "num_predict": 900})
    [rep] = run(cfg, ctx, [p])
    assert "model_output_truncated" in codes(rep) and rep.decision == Decision.REVIEW
    [p] = build_packets(make_article(), '{"events": [', make_laya(), generation={"done_reason": "length"})
    assert {"model_output_truncated", "invalid_model_json"} <= {e.code for e in p.input_errors}
    ps = build_packets(make_article(), out, make_laya(), generation={"done_reason": "stop"})
    assert all(not p.input_errors for p in ps)
