"""v0.5 policy corrections: duplicate articles and events, historical company IDs, G4 sub-check applicability,
G7 temporal routing and look-ahead, upstream-architecture independence, and simulation isolation.

All fixtures are inline (no dependency on any research workspace)."""
import json
from datetime import date, datetime, timedelta

import pytest

from el_helpers import CID, TEXT, make_article, make_company, make_event, make_laya, packets_for
from egx_mi.nlp.evaluation_layer.company_identifiers import AliasRow, CompanyResolver
from egx_mi.nlp.evaluation_layer.contracts import Decision
from egx_mi.nlp.evaluation_layer.metrics import label_free_metrics
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.run import evaluate_files
from egx_mi.nlp.evaluation_layer.trading_calendar import TradingCalendar

GB = "EGXCO_EGS673T1C012"
NEWCO = "EGXCO_EGS11111A011"
EVIDENCE2 = "عن العام المالي 2020-2021 بواقع كوبون 1.2 جنيه للسهم"
CBE = "قرر البنك المركزي المصري رفع سعر الفائدة بواقع 200 نقطة أساس في اجتماع لجنة السياسة النقدية"


def codes(rep, g=None):
    return {e.code for e in rep.errors if g is None or e.guardrail == g}


def res(rep, g):
    return next(r for r in rep.results if r.guardrail == g)


def run(cfg, ctx, packets, **extra):
    return evaluate_packets(packets, cfg, {**ctx, **extra})


# ============================================================== Issue 1: duplicate articles and events
def test_two_identical_article_records_first_evaluated_second_rejected(cfg, ctx):
    reps = run(cfg, ctx, packets_for() + packets_for())
    assert [r.decision for r in reps] == [Decision.PASS, Decision.REJECT]
    assert codes(reps[1]) == {"duplicate_article"} and res(reps[1], "G7").status.value == "fail"
    assert res(reps[1], "G7").details["duplicate_article"]["occurrence"] == 2
    assert reps[1].enters_level2 is False and reps[0].enters_level2 is True


def test_three_identical_article_records(cfg, ctx):
    reps = run(cfg, ctx, packets_for() + packets_for() + packets_for())
    assert [r.decision for r in reps] == [Decision.PASS, Decision.REJECT, Decision.REJECT]
    assert [res(r, "G7").details.get("duplicate_article", {}).get("occurrence") for r in reps] == [None, 2, 3]


def test_same_article_id_with_conflicting_content(cfg, ctx):
    other = make_article(article_text=TEXT + " نص مختلف تماما", published_at="2021-09-01T11:00:00+02:00")
    reps = run(cfg, ctx, packets_for() + packets_for(article=other))
    assert reps[0].decision == Decision.PASS and "article_id_reused_with_different_content" in reps[0].conflict_flags
    assert reps[1].decision == Decision.REJECT and "duplicate_article" in codes(reps[1], "G7")
    assert "duplicate_article_content_conflict" in reps[1].conflict_flags
    assert res(reps[1], "G7").details["duplicate_article"]["content_conflict"] is True


def test_multiple_distinct_events_of_one_article_are_not_duplicates(cfg, ctx):
    out = {"events": [make_event(), make_event(evidence_text=EVIDENCE2, event_type="earnings")]}
    reps = run(cfg, ctx, packets_for(output=out))
    assert [r.decision for r in reps] == [Decision.PASS, Decision.PASS]
    assert not any(c in codes(r) for r in reps for c in ("duplicate_article", "duplicate_event", "duplicate_packet"))


def test_one_event_with_several_companies_is_not_a_duplicate(cfg, ctx):
    ev = make_event(affected_companies=[make_company(), make_company(company_id=GB)])
    reps = run(cfg, ctx, packets_for(ev, article=make_article(company_ids=[CID, GB])))
    assert [r.decision for r in reps] == [Decision.PASS, Decision.PASS]


def test_duplicate_event_inside_one_article_is_rejected_other_events_kept(cfg, ctx):
    out = {"events": [make_event(), make_event(), make_event(evidence_text=EVIDENCE2, event_type="earnings")]}
    reps = run(cfg, ctx, packets_for(output=out))
    assert [r.decision for r in reps] == [Decision.PASS, Decision.REJECT, Decision.PASS]
    assert codes(reps[1]) == {"duplicate_event"} and not reps[1].enters_level2


def test_same_evidence_split_by_company_is_not_a_duplicate_event(cfg, ctx):
    out = {"events": [make_event(), make_event(affected_companies=[make_company(company_id=GB)])]}
    reps = run(cfg, ctx, packets_for(output=out, article=make_article(company_ids=[CID, GB])))
    assert "duplicate_event" not in codes(reps[1]) and reps[1].decision == Decision.PASS


def test_same_article_in_independent_runs_is_not_a_duplicate(cfg, ctx):
    first = run(cfg, ctx, packets_for())
    second = run(cfg, ctx, packets_for())
    assert first[0].decision == second[0].decision == Decision.PASS


def test_repeated_input_in_one_run_gives_one_level2_record_and_audited_rejection(cfg, tmp_path):
    art = make_article()
    (tmp_path / "a.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in (art, art)),
                                      encoding="utf-8")
    (tmp_path / "e.jsonl").write_text(json.dumps({"article_id": "17407", "output": {"events": [make_event()]}},
                                                 ensure_ascii=False), encoding="utf-8")
    r = evaluate_files(tmp_path / "a.jsonl", tmp_path / "e.jsonl", tmp_path / "out")
    assert [x.decision for x in r["reports"]] == [Decision.PASS, Decision.REJECT]
    l2 = (tmp_path / "out" / "level2_input.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(l2) == 1
    log = [json.loads(x) for x in (tmp_path / "out" / "audit_log.jsonl").read_text(encoding="utf-8").splitlines()]
    ev = [x for x in log if x.get("event") == "packet_evaluated" or x.get("type") == "packet_evaluated"]
    assert any(e["code"] == "duplicate_article" and e["guardrail"] == "G7" for x in ev for e in x["errors"])
    assert r["metrics"]["label_free"]["duplicate_signals"]["duplicate_article"] == 1


# ============================================================== Issue 2: historical company identifiers
@pytest.fixture
def resolver():
    rows = [AliasRow(CID, "ticker", "ABUK"), AliasRow(CID, "name_ar", "ابوقير للاسمدة"),
            AliasRow(GB, "ticker", "AUTO", None, date(2022, 9, 30)),
            AliasRow(GB, "ticker", "GBCO", date(2022, 10, 1), None),
            AliasRow(NEWCO, "ticker", "NEWC", date(2023, 1, 1), None),
            AliasRow("EGXCO_EGS00000X001", "ticker", "HOLD", None, None),
            AliasRow("EGXCO_EGS00000Y002", "ticker", "HOLD", None, None)]
    return CompanyResolver({CID, GB, NEWCO, "EGXCO_EGS00000X001", "EGXCO_EGS00000Y002"}, rows, source="test")


def g2_rep(cfg, ctx, resolver, cid, cands, **extra):
    art = make_article(company_ids=cands)
    return run(cfg, ctx, packets_for(company=make_company(company_id=cid), article=art),
               company_resolver=resolver, **extra)[0]


def test_valid_canonical_id_needs_no_ticker_resolution(cfg, ctx, resolver):
    rep = g2_rep(cfg, ctx, resolver, CID, [CID])
    assert rep.decision == Decision.PASS and rep.canonical_company_id == CID
    assert res(rep, "G2").details["checks"]["historical_alias_resolution"].startswith("not_applicable")


def test_canonical_id_is_not_subject_to_ticker_validity_windows(cfg, ctx, resolver):
    # NEWCO's only ticker is valid from 2023; the article is from 2021 and supplies the canonical ID.
    rep = g2_rep(cfg, ctx, resolver, NEWCO, [NEWCO])
    assert rep.decision == Decision.PASS and codes(rep, "G2") == set()


def test_unknown_canonical_id(cfg, ctx, resolver):
    rep = g2_rep(cfg, ctx, resolver, "EGXCO_EGS99999Z999", [CID])
    assert "company_id_unknown" in codes(rep, "G2") and rep.decision == Decision.REVIEW


def test_valid_historical_ticker_resolves_but_contract_requires_canonical(cfg, ctx, resolver):
    rep = g2_rep(cfg, ctx, resolver, "AUTO", [GB])            # AUTO valid until 2022-09-30; article 2021-09-01
    g2 = res(rep, "G2")
    assert g2.details["checks"]["historical_alias_resolution"] == "pass" and rep.canonical_company_id == GB
    assert codes(rep, "G2") == {"company_id_not_canonical"} and rep.decision == Decision.REVIEW


def test_ticker_outside_its_validity_window_is_reported_not_guessed(cfg, ctx, resolver):
    rep = g2_rep(cfg, ctx, resolver, "GBCO", [GB])            # GBCO valid from 2022-10-01
    g2 = res(rep, "G2")
    assert codes(rep, "G2") == {"company_id_not_valid_as_of"} and rep.decision == Decision.REVIEW
    assert g2.details["historical_uncertainty"]["validity_windows"][0]["valid_from"] == "2022-10-01"
    assert rep.canonical_company_id is None


def test_ambiguous_historical_ticker(cfg, ctx, resolver):
    rep = g2_rep(cfg, ctx, resolver, "HOLD", [CID])
    assert "company_id_ambiguous" in codes(rep, "G2") and rep.decision == Decision.REVIEW


def test_company_id_unrelated_to_the_article(cfg, ctx, resolver):
    rep = g2_rep(cfg, ctx, resolver, GB, [CID], company_aliases={GB: ["جي بي اوتو"], CID: ["ابوقير للاسمدة"]})
    assert {"company_not_in_candidates", "company_not_mentioned"} <= codes(rep, "G2")
    assert rep.decision == Decision.REVIEW


def test_company_independent_indirect_needs_no_company_id(cfg, ctx, resolver):
    ev = make_event(event_type="other", event_status="announced", evidence_text=CBE, affected_companies=[])
    art = make_article(article_text="خبر\n" + CBE, company_ids=[])
    up = {"article_id": "17407", "relevance_score": 4, "scope": "market"}
    rep = run(cfg, ctx, packets_for(ev, article=art, news_origin="indirect", upstream=up), company_resolver=resolver)[0]
    assert res(rep, "G2").status.value == "not_applicable" and rep.decision == Decision.PASS


# ============================================================== Issue 3: G4 sub-check applicability
def agreeing_laya(label="positive"):
    p = {"positive": (0.7, 0.1, 0.2), "negative": (0.1, 0.7, 0.2), "neutral": (0.1, 0.2, 0.7)}[label]
    probs = dict(zip(("sentiment_positive_probability", "sentiment_negative_probability",
                      "sentiment_neutral_probability"), p))
    m = lambda name: {**probs, "predicted_sentiment": label, "aggregation_method": name}  # noqa: E731
    votes = {"positive": 0, "negative": 0, "neutral": 0}
    votes[label] = 1
    return make_laya(*p, predicted_sentiment=label, aggregation_method="token_count_weighted_mean", chunk_count=1,
                     methods_agree=True, aggregation_results={
                         "equal_weighted_mean": m("equal_weighted_mean"),
                         "token_count_weighted_mean": m("token_count_weighted_mean"),
                         "majority_vote": {**{k: float(v) for k, v in zip(probs, [votes["positive"], votes["negative"],
                                                                                 votes["neutral"]])},
                                           "predicted_sentiment": label, "aggregation_method": "majority_vote",
                                           "vote_counts": votes}})


def disagreeing_laya():
    from test_evidence_and_reliability import full_laya
    return full_laya()


def sub(rep):
    return res(rep, "G4").details["subchecks"]


def test_direct_comparable_agreement_passes(cfg, ctx):
    rep = run(cfg, ctx, packets_for(laya=agreeing_laya()))[0]
    assert codes(rep) == set() and sub(rep) == {"cross_model_agreement": "pass", "laya_aggregation_agreement": "pass"}
    assert res(rep, "G4").status.value == "pass"


def test_direct_comparable_disagreement_only_flags(cfg, ctx):
    rep = run(cfg, ctx, packets_for(laya=agreeing_laya("negative")))[0]
    assert sub(rep)["cross_model_agreement"] == "flag" and rep.decision == Decision.PASS
    assert "laya_llm_opposite_direction" in rep.conflict_flags


def test_indirect_company_independent_cross_model_not_applicable(cfg, ctx):
    ev = make_event(event_type="other", event_status="announced", evidence_text=CBE, affected_companies=[])
    art = make_article(article_text="خبر\n" + CBE, company_ids=[])
    up = {"article_id": "17407", "relevance_score": 4, "scope": "market"}
    rep = run(cfg, ctx, packets_for(ev, article=art, laya=agreeing_laya(), news_origin="indirect", upstream=up))[0]
    assert sub(rep)["cross_model_agreement"].startswith("not_applicable")
    assert sub(rep)["laya_aggregation_agreement"] == "pass"        # still executed
    noLaya = run(cfg, ctx, packets_for(ev, article=art, laya=None, news_origin="indirect", upstream=up))[0]
    assert sub(noLaya)["cross_model_agreement"].startswith("not_applicable")
    assert sub(noLaya)["laya_aggregation_agreement"].startswith("not_evaluated")


def test_mixed_target_article_is_not_comparable(cfg, ctx):
    ev = make_event(affected_companies=[make_company(), make_company(company_id=GB, sentiment_polarity="negative",
                                                                     sentiment_intensity=0.5)])
    reps = run(cfg, ctx, packets_for(ev, article=make_article(company_ids=[CID, GB]), laya=agreeing_laya()))
    assert all(sub(r)["cross_model_agreement"].startswith("not_applicable") for r in reps)
    assert all(r.decision == Decision.PASS for r in reps)


def test_missing_laya_output_is_not_evaluated(cfg, ctx):
    rep = run(cfg, ctx, packets_for(laya=None))[0]
    assert all(v.startswith("not_evaluated") for v in sub(rep).values())
    assert res(rep, "G4").status.value == "not_evaluated" and rep.decision == Decision.PASS


def test_laya_aggregation_disagreement_flags_without_affecting_the_decision(cfg, ctx):
    rep = run(cfg, ctx, packets_for(laya=disagreeing_laya()))[0]
    assert sub(rep)["laya_aggregation_agreement"] == "flag" and rep.decision == Decision.PASS


def test_g4_subcheck_metrics_never_count_not_applicable_as_agreement(cfg, ctx):
    ev = make_event(event_type="other", event_status="announced", evidence_text=CBE, affected_companies=[])
    art = make_article(article_id="X9", article_text="خبر\n" + CBE, company_ids=[])
    up = {"article_id": "X9", "relevance_score": 4, "scope": "market"}
    reps = run(cfg, ctx, packets_for(laya=agreeing_laya()) +
               packets_for(ev, article=art, laya=dict(agreeing_laya(), article_id="X9"), news_origin="indirect",
                           upstream=up))
    m = label_free_metrics(reps)["g4_subchecks"]
    assert m["cross_model_agreement"] == {"executed": 1, "pass": 1, "flag": 0, "not_applicable": 1,
                                          "not_evaluated": 0, "absent": 0, "agreement_rate": 1.0}
    assert m["laya_aggregation_agreement"]["executed"] == 2


# ============================================================== Issue 4: G7 temporal routing and look-ahead
def _sessions(start, end, skip=()):
    d, out = start, []
    while d <= end:
        if d.weekday() in (6, 0, 1, 2, 3) and d not in skip:
            out.append(d)
        d += timedelta(days=1)
    return out


GAP = date(2022, 7, 12)            # weekday without an observed session: unverified, never a holiday
HOLIDAY = date(2023, 1, 26)        # verified (supplied) official holiday


@pytest.fixture
def cal():
    s = _sessions(date(2022, 6, 1), date(2023, 8, 31), skip={GAP, HOLIDAY})
    return TradingCalendar(s, holidays=[HOLIDAY], source="synthetic")


def g7(cfg, ctx, cal, published_at, etd, cutoff="2023-08-31T14:30:00+02:00", **art):
    a = make_article(published_at=published_at, effective_trade_date=etd, **art)
    extra = {"trading_calendar": cal}
    if cutoff:
        extra["decision_cutoff"] = datetime.fromisoformat(cutoff)
    rep = run(cfg, ctx, packets_for(article=a), **extra)[0]
    return rep, res(rep, "G7")


@pytest.mark.parametrize("pub,etd,decision,code,klass", [
    ("2022-06-07T10:00:00+02:00", "2022-06-07", "PASS", None, "same_session"),                  # before cutoff
    ("2022-06-07T14:30:00+02:00", "2022-06-08", "PASS", None, "next_session_after_cutoff"),     # at cutoff -> next
    ("2022-06-07T14:30:00+02:00", "2022-06-07", "REJECT", "effective_date_lookahead", "lookahead_assignment"),
    ("2022-06-07T16:00:00+02:00", "2022-06-08", "PASS", None, "next_session_after_cutoff"),     # valid routing
    ("2022-06-07T16:00:00+02:00", "2022-06-07", "REJECT", "effective_date_lookahead", "lookahead_assignment"),
    ("2022-06-10T11:00:00+02:00", "2022-06-12", "PASS", None, "next_session_after_non_trading_day"),  # Friday
    ("2023-01-25T15:00:00+02:00", "2023-01-29", "PASS", None, "next_session_after_cutoff"),     # skips holiday
    ("2023-01-25T15:00:00+02:00", "2023-01-26", "REJECT", "effective_date_not_a_session", None),
    ("2022-06-07", "2022-06-08", "PASS", None, "next_session_date_only"),                        # date-only
    ("2022-06-07", "2022-06-07", "REJECT", "date_only_same_day_lookahead", "lookahead_assignment"),
    ("2022-06-07", "2022-06-06", "REJECT", "effective_date_lookahead", "lookahead_assignment"),  # v0.4 fix kept
    ("2022-06-07T10:00:00+02:00", "2022-06-06", "REJECT", "effective_date_lookahead", "lookahead_assignment"),
])
def test_g7_routing_and_lookahead(cfg, ctx, cal, pub, etd, decision, code, klass):
    rep, r = g7(cfg, ctx, cal, pub, etd)
    assert rep.decision.value == decision
    if code:
        assert code in codes(rep, "G7")
    else:
        assert codes(rep, "G7") == set()
    if klass:
        assert r.details["temporal_classification"] == klass


def test_unverified_weekday_gap_is_flagged_never_a_holiday(cfg, ctx, cal):
    rep, r = g7(cfg, ctx, cal, "2022-07-11T15:00:00+02:00", "2022-07-13")
    assert rep.decision == Decision.PASS and "calendar_uncertain" in r.flags
    assert r.details["calendar"]["skipped_unverified_days"] == ["2022-07-12"]
    assert r.details["temporal_classification"] == "unverified_calendar_gap"
    assert cal.day_status(GAP).status == "no_session_observed"


def test_missing_publication_date(cfg, ctx, cal):
    rep, r = g7(cfg, ctx, cal, None, "2022-06-07")
    assert "invalid_published_at" in codes(rep, "G7") and rep.decision == Decision.REJECT
    assert r.details["temporal_classification"] == "missing_or_invalid_temporal_information"


@pytest.mark.parametrize("decision_at,ok", [
    ("2022-06-06T14:30:00+02:00", False),     # decision before publication day
    ("2022-06-07T09:00:00+02:00", False),     # same day, before publication time
    ("2022-06-07T12:00:00+02:00", True),
    ("2022-12-15T14:30:00+02:00", True),
    ("2023-08-31T14:30:00+02:00", True),
])
def test_publication_after_the_prediction_decision_at_several_historical_dates(cfg, ctx, cal, decision_at, ok):
    rep, r = g7(cfg, ctx, cal, "2022-06-07T10:00:00+02:00", "2022-06-07", cutoff=decision_at)
    assert (rep.decision == Decision.PASS) is ok
    if not ok:
        assert "after_decision_cutoff" in codes(rep, "G7")
        assert r.details["temporal_classification"] == "published_after_decision"


@pytest.mark.parametrize("utc,etd", [
    ("2022-06-07T11:45:00+00:00", "2022-06-07"),   # 13:45 Cairo (UTC+2, no DST in 2022): before the cutoff
    ("2023-07-04T11:45:00+00:00", "2023-07-05"),   # 14:45 Cairo (UTC+3, DST reinstated in 2023): next session
])
def test_historical_cairo_timezone_conversion(cfg, ctx, cal, utc, etd):
    rep, r = g7(cfg, ctx, cal, utc, etd)
    assert rep.decision == Decision.PASS and r.details["calendar"]["effective_trade_date"] == etd


def test_collection_after_the_decision_is_recorded_not_rejected(cfg, ctx, cal):
    rep, r = g7(cfg, ctx, cal, "2022-06-07T10:00:00+02:00", "2022-06-07", cutoff="2022-06-07T12:00:00+02:00",
                collected_at="2024-01-01T10:00:00+02:00")
    assert rep.decision == Decision.PASS and "collected_after_decision_cutoff" in r.flags


# ============================================================== Issue 5: upstream-architecture independence
def indirect_pk(upstream, article_id="17407"):
    ev = make_event(event_type="other", event_status="announced", evidence_text=CBE, affected_companies=[])
    art = make_article(article_id=article_id, article_text="خبر\n" + CBE, company_ids=[])
    return packets_for(ev, article=art, laya=dict(make_laya(), article_id=article_id), news_origin="indirect",
                       upstream=upstream)


A2 = {"architecture_id": "qwen_independent_p7", "p7_applied": True, "model_name": "qwen3.5:9b-q4_K_M",
      "prompt_version": "R_mix3+S_base"}
H3 = {"architecture_id": "h3_hybrid_gemma_review", "review_triggered": True, "review_model_name": "gemma3:4b",
      "model_name": "qwen3.5:9b-q4_K_M", "provenance": {"pipeline": "H3", "run": "phase4"}}
OTHER = {"architecture_id": "any_future_classifier", "architecture_version": "9.9", "model_name": "other-model"}


@pytest.mark.parametrize("prov", [A2, H3, OTHER, {}])
def test_same_normalized_upstream_gets_the_same_result_whatever_the_architecture(cfg, ctx, prov):
    base = run(cfg, ctx, indirect_pk({"article_id": "17407", "relevance_score": 4, "scope": "sector"}))[0]
    rep = run(cfg, ctx, indirect_pk({"article_id": "17407", "relevance_score": 4, "scope": "sector", **prov}))[0]
    assert rep.decision == base.decision == Decision.PASS
    assert rep.guardrail_status == base.guardrail_status and codes(rep) == codes(base) == set()
    if prov.get("architecture_id"):
        assert rep.versions["upstream_architecture_id"] == prov["architecture_id"]
    if "provenance" in prov:
        assert rep.upstream["provenance"] == prov["provenance"]


@pytest.mark.parametrize("upstream,code", [
    ({"article_id": "17407", "relevance_score": 6, "scope": "sector"}, "invalid_range"),
    ({"article_id": "17407", "relevance_score": "4", "scope": "sector"}, "invalid_range"),
    ({"article_id": "17407", "relevance_score": 4.0, "scope": "sector"}, "invalid_range"),
    ({"article_id": "17407", "relevance_score": True, "scope": "sector"}, "invalid_range"),
    ({"article_id": "17407", "scope": "sector"}, "missing_required_field"),
    ({"article_id": "17407", "relevance_score": 4}, "missing_scope"),
    ({"article_id": "17407", "relevance_score": 4, "scope": "regional"}, "invalid_scope"),
    ({"article_id": "99999", "relevance_score": 4, "scope": "sector"}, "article_id_mismatch"),
])
def test_normalized_upstream_contract_is_validated(cfg, ctx, upstream, code):
    rep = run(cfg, ctx, indirect_pk({**upstream, **H3}))[0]
    assert code in codes(rep, "G1") and rep.decision == Decision.REJECT


# ============================================================== isolation (transformed pilot outputs)
def test_transformed_pilot_output_cannot_enter_production_level2(cfg, tmp_path):
    (tmp_path / "a.jsonl").write_text(json.dumps(make_article(), ensure_ascii=False), encoding="utf-8")
    (tmp_path / "e.jsonl").write_text(json.dumps({
        "article_id": "17407", "model_name": "qwen3.5:9b", "output": {"events": [make_event()]},
        "provenance": {"kind": "transformed_pilot", "source": "pilot"}}, ensure_ascii=False), encoding="utf-8")
    r = evaluate_files(tmp_path / "a.jsonl", tmp_path / "e.jsonl", tmp_path / "out")
    assert r["reports"][0].decision == Decision.REJECT
    assert "simulated_input_in_production" in codes(r["reports"][0], "G1")
    assert (tmp_path / "out" / "level2_input.jsonl").read_text(encoding="utf-8") == ""
    assert not (tmp_path / "out" / "level2_input.SIMULATION_TEST_ONLY.jsonl").exists()
