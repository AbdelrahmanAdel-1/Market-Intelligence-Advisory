"""Regression tests for defects found by the v0.6 Direct-only controlled experiments (Experiment B)."""
from datetime import date, datetime, timedelta

import pytest

from el_helpers import make_article, make_company, make_event, packets_for
from egx_mi.nlp.evaluation_layer.contracts import Decision
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.trading_calendar import TradingCalendar

GAP = date(2022, 7, 12)            # Tuesday without an observed session: unverified, not a holiday


def codes(rep, g=None):
    return {e.code for e in rep.errors if g is None or e.guardrail == g}


def res(rep, g):
    return next(r for r in rep.results if r.guardrail == g)


@pytest.fixture
def cal():
    d, s = date(2022, 6, 1), []
    while d <= date(2022, 8, 31):
        if d.weekday() in (6, 0, 1, 2, 3) and d != GAP:
            s.append(d)
        d += timedelta(days=1)
    return TradingCalendar(s, source="synthetic")


def g7_run(cfg, ctx, cal, pub, etd):
    a = make_article(published_at=pub, effective_trade_date=etd)
    rep = evaluate_packets(packets_for(article=a), cfg, {**ctx, "trading_calendar": cal,
                                                         "decision_cutoff": datetime.fromisoformat(
                                                             "2022-08-31T14:30:00+02:00")})[0]
    return rep, res(rep, "G7")


# ------------------------------------------------- B: G7-10 (an unverified weekday was treated as a holiday)
def test_effective_date_on_an_unverified_gap_day_is_flagged_not_rejected(cfg, ctx, cal):
    rep, g = g7_run(cfg, ctx, cal, "2022-07-11T16:00:00+02:00", GAP.isoformat())
    assert rep.decision == Decision.PASS
    assert "effective_date_lookahead" not in codes(rep, "G7")
    assert {"calendar_uncertain", "effective_date_session_unverified"} <= set(g.flags)
    assert g.details["temporal_classification"] == "unverified_calendar_gap"


@pytest.mark.parametrize("pub,etd", [
    ("2022-07-11T16:00:00+02:00", "2022-07-11"),     # after the cutoff, assigned the same day: still look-ahead
    ("2022-07-12T16:00:00+02:00", "2022-07-11"),     # before the publication day: still look-ahead
])
def test_lookahead_is_still_rejected_around_an_unverified_gap(cfg, ctx, cal, pub, etd):
    rep, _ = g7_run(cfg, ctx, cal, pub, etd)
    assert rep.decision == Decision.REJECT and "effective_date_lookahead" in codes(rep, "G7")


def test_calendar_next_session_after_a_gap_still_passes(cfg, ctx, cal):
    rep, g = g7_run(cfg, ctx, cal, "2022-07-11T16:00:00+02:00", "2022-07-13")
    assert rep.decision == Decision.PASS and "calendar_uncertain" in g.flags


# ------------------------------------------------- B: G1-07 side effect (invalid polarity made an article "mixed")
def test_invalid_polarity_does_not_make_the_article_mixed_for_g4(cfg, ctx):
    bad = make_event(affected_companies=[make_company(sentiment_polarity="bullish")])
    good = make_event(event_type="earnings", evidence_text=make_event()["evidence_text"][:60])
    reps = evaluate_packets(packets_for(output={"events": [bad, good]}), cfg, ctx)
    assert reps[0].decision == Decision.REVIEW and "invalid_category" in codes(reps[0], "G1")
    sub = res(reps[1], "G4").details["subchecks"]
    assert sub["cross_model_agreement"] == "pass"
