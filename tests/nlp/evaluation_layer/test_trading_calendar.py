"""Trading calendar (P12) and its use in G7. Sessions are synthetic; timezone history is the IANA database."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from el_helpers import make_article, packets_for
from egx_mi.nlp.evaluation_layer.contracts import Decision
from egx_mi.nlp.evaluation_layer.pipeline import evaluate_packets
from egx_mi.nlp.evaluation_layer.trading_calendar import TradingCalendar

CAIRO = ZoneInfo("Africa/Cairo")
GAP = {date(2022, 7, 10), date(2022, 7, 11), date(2022, 7, 12)}   # weekdays with no observed session


def sun_to_thu(start, end, skip=()):
    d, out = start, set()
    while d <= end:
        if d.weekday() not in (4, 5) and d not in skip:
            out.add(d)
        d += timedelta(days=1)
    return out


@pytest.fixture
def cal():
    s = sun_to_thu(date(2022, 6, 1), date(2022, 7, 31), GAP) | sun_to_thu(date(2023, 6, 1), date(2023, 7, 31))
    return TradingCalendar(s, coverage_start=date(2022, 6, 1), coverage_end=date(2023, 7, 31), source="synthetic")


def cairo(y, m, d, hh, mm):
    return datetime(y, m, d, hh, mm, tzinfo=CAIRO)


def test_day_status(cal):
    assert cal.is_trading_day(date(2022, 6, 5)) is True                 # Sunday
    st = cal.day_status(date(2022, 6, 3))                               # Friday
    assert st.status == "weekend" and st.is_trading_day is False and not st.uncertain
    st = cal.day_status(date(2022, 7, 11))                              # weekday without data
    assert st.status == "no_session_observed" and st.uncertain           # not declared a holiday
    assert cal.is_trading_day(date(2021, 1, 3)) is None                 # outside coverage


def test_next_previous(cal):
    assert cal.next_trading_day(date(2022, 6, 2)) == date(2022, 6, 5)   # Thu -> Sun
    assert cal.previous_trading_day(date(2022, 6, 5)) == date(2022, 6, 2)
    assert cal.next_trading_day(date(2023, 7, 31)) is None              # beyond coverage: no invented date


@pytest.mark.parametrize("ts,expected,basis", [
    (cairo(2022, 6, 5, 10, 0), date(2022, 6, 5), "timestamp_before_cutoff"),
    (cairo(2022, 6, 5, 14, 29), date(2022, 6, 5), "timestamp_before_cutoff"),
    (cairo(2022, 6, 5, 14, 30), date(2022, 6, 6), "timestamp_after_cutoff"),   # at the cutoff -> next session
    (cairo(2022, 6, 2, 15, 0), date(2022, 6, 5), "timestamp_after_cutoff"),    # Thu after cutoff -> Sun
    (cairo(2022, 6, 3, 9, 0), date(2022, 6, 5), "non_trading_day"),           # Friday -> Sun
    (cairo(2022, 6, 5, 7, 0), date(2022, 6, 5), "timestamp_before_cutoff"),    # before the open
])
def test_effective_trade_date(cal, ts, expected, basis):
    e = cal.get_effective_trade_date(ts)
    assert (e.effective_trade_date, e.basis, e.status) == (expected, basis, "resolved")


def test_consecutive_closures_are_uncertain(cal):
    e = cal.get_effective_trade_date(cairo(2022, 7, 7, 15, 0))           # Thu after cutoff, then Fri-Sat + gap
    assert e.effective_trade_date == date(2022, 7, 13) and e.status == "uncertain"
    assert e.skipped_unverified_days == ["2022-07-10", "2022-07-11", "2022-07-12"]


def test_date_only_and_invalid_inputs(cal):
    e = cal.get_effective_trade_date(published_date=date(2022, 6, 6))
    assert e.effective_trade_date == date(2022, 6, 7) and e.basis == "date_only"   # conservative
    assert cal.get_effective_trade_date(datetime(2022, 6, 5, 10, 0)).status == "invalid_input"   # naive
    assert cal.get_effective_trade_date().status == "invalid_input"
    assert cal.get_effective_trade_date(cairo(2020, 1, 5, 10, 0)).status == "outside_coverage"


def test_historical_utc_offsets_are_used(cal):
    # 2022: no DST in Egypt (UTC+2); 2023: DST reinstated (UTC+3). Same UTC clock, different sessions.
    assert cal.get_effective_trade_date(datetime(2022, 7, 5, 11, 40, tzinfo=timezone.utc)).effective_trade_date \
        == date(2022, 7, 5)                                             # 13:40 local (UTC+2) -> same session
    assert cal.get_effective_trade_date(datetime(2023, 7, 5, 11, 40, tzinfo=timezone.utc)).effective_trade_date \
        == date(2023, 7, 6)                                             # 14:40 local (UTC+3) -> next session
    assert datetime(2014, 7, 10, 12, tzinfo=CAIRO).utcoffset() == timedelta(hours=2)   # Ramadan DST break
    assert datetime(2014, 6, 1, 12, tzinfo=CAIRO).utcoffset() == timedelta(hours=3)


def test_sessions_and_availability(cal):
    assert cal.get_session_open(date(2022, 6, 5)) == cairo(2022, 6, 5, 10, 0)
    assert cal.get_session_close(date(2022, 6, 3)) is None              # weekend
    assert cal.session_hours_provisional(date(2022, 6, 5))
    v = cal.validate_information_availability(cairo(2022, 6, 5, 15, 0), date(2022, 6, 5))
    assert v["available"] is False and v["effective_trade_date"] == "2022-06-06"
    v = cal.validate_information_availability(cairo(2020, 1, 5, 15, 0), date(2020, 1, 6))
    assert v["available"] is None and v["uncertain"]


def test_constructors_and_guards(tmp_path):
    p = tmp_path / "egx.csv"
    p.write_text("date,Price\n2022-06-05,1\n2022-06-06,2\n", encoding="utf-8")
    c = TradingCalendar.from_csv(p)
    assert c.coverage_start == date(2022, 6, 5) and c.source == "csv:egx.csv"
    with pytest.raises(ValueError):
        TradingCalendar({date(2022, 6, 5)}, holidays={date(2022, 6, 5)})
    with pytest.raises(ValueError):
        TradingCalendar(set())
    assert TradingCalendar.from_config({"source": "none"}) is None


# --------------------------------------------------------------------------- G7 with a calendar
def _g7(cfg, ctx, cal, **art):
    art.setdefault("collected_at", None)
    rep = evaluate_packets(packets_for(article=make_article(**art)), cfg, {**ctx, "trading_calendar": cal})[0]
    return rep, next(r for r in rep.results if r.guardrail == "G7")


def test_g7_calendar_pass_and_lookahead(cfg, ctx, cal):
    rep, g7 = _g7(cfg, ctx, cal, published_at="2022-06-02T15:00:00+02:00", effective_trade_date="2022-06-05")
    assert g7.status.value == "pass" and rep.decision == Decision.PASS
    rep, g7 = _g7(cfg, ctx, cal, published_at="2022-06-02T15:00:00+02:00", effective_trade_date="2022-06-02")
    assert "effective_date_lookahead" in {e.code for e in g7.errors} and rep.decision == Decision.REJECT


def test_g7_rejects_weekend_effective_date(cfg, ctx, cal):
    rep, g7 = _g7(cfg, ctx, cal, published_at="2022-06-02T15:00:00+02:00", effective_trade_date="2022-06-10")
    assert "effective_date_not_a_session" in {e.code for e in g7.errors}


def test_g7_date_only_publication_is_conservative(cfg, ctx, cal):
    rep, g7 = _g7(cfg, ctx, cal, published_at="2022-06-06", effective_trade_date="2022-06-06")
    assert "date_only_same_day_lookahead" in {e.code for e in g7.errors} and rep.decision == Decision.REJECT
    rep, g7 = _g7(cfg, ctx, cal, published_at="2022-06-06", effective_trade_date="2022-06-07")
    assert rep.decision == Decision.PASS and "date_only_publication" in g7.flags


def test_g7_date_only_effective_date_before_the_publication_day_is_definite_lookahead(cfg, ctx, cal):
    # v0.4 controlled test B61: an effective date BEFORE a date-only publication is not the ambiguous same-day case
    rep, g7 = _g7(cfg, ctx, cal, published_at="2022-06-06", effective_trade_date="2022-06-05")
    assert "effective_date_lookahead" in {e.code for e in g7.errors} and rep.decision == Decision.REJECT
    cfg["guardrails"]["G7_temporal_and_duplicates"]["date_only_policy"] = "flag"
    rep, g7 = _g7(cfg, ctx, cal, published_at="2022-06-06", effective_trade_date="2022-06-05")
    assert "effective_date_lookahead" in {e.code for e in g7.errors} and rep.decision == Decision.REJECT


def test_g7_date_only_flag_policy(cfg, ctx, cal):
    cfg["guardrails"]["G7_temporal_and_duplicates"]["date_only_policy"] = "flag"
    rep, g7 = _g7(cfg, ctx, cal, published_at="2022-06-06", effective_trade_date="2022-06-06")
    assert "date_only_possible_lookahead" in g7.flags and not g7.errors


def test_g7_uncertain_and_outside_coverage_are_flags(cfg, ctx, cal):
    rep, g7 = _g7(cfg, ctx, cal, published_at="2022-07-07T15:00:00+02:00", effective_trade_date="2022-07-13")
    assert "calendar_uncertain" in g7.flags and rep.decision == Decision.PASS
    rep, g7 = _g7(cfg, ctx, cal, published_at="2021-09-01T10:00:00+02:00", effective_trade_date="2021-09-01")
    assert "calendar_cannot_verify" in g7.flags and g7.details["calendar"]["status"] == "outside_coverage"
    assert rep.decision == Decision.PASS                                # falls back to the lower bound


def test_g7_lower_bound_without_calendar_uses_at_or_after_cutoff(cfg, ctx):
    rep = evaluate_packets(packets_for(article=make_article(published_at="2021-09-01T14:30:00+02:00",
                                                            effective_trade_date="2021-09-01")), cfg, ctx)[0]
    assert "effective_date_lookahead" in {e.code for e in rep.errors}
