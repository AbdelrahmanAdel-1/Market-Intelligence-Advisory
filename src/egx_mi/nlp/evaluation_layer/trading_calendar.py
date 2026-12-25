"""
Historical EGX trading calendar for the Evaluation Layer (used by G7).

Why a project calendar: neither `exchange_calendars` nor `pandas_market_calendars` ships an
Egyptian Exchange (XCAI) calendar (checked on their calendar lists, Dec 2026). The project
already keeps the sessions it has observed in PostgreSQL `trading_calendar` (V2; filled by
ingestion/quant/load_quant_data.py from the union of stock and index trade dates) and maps news
to sessions in R__views.sql `v_article_effective_date` (14:30 Africa/Cairo rule). This module
applies the same rule in Python, with explicit uncertainty instead of guesses:

- A date in the session set is a trading day ("observed_session").
- Fri/Sat (configurable) are closed ("weekend").
- A date in an official holiday list (optional input) is closed ("official_holiday").
- Any other weekday inside coverage has no observed session. Missing market data is NOT proof
  of a holiday, so the status is "no_session_observed" and every answer that depends on it
  carries uncertain=True.
- Outside the covered date range the calendar answers "outside_coverage" and returns no date.

Times: Africa/Cairo through zoneinfo (IANA tz database), so the historical UTC offset of each
date is used (no DST 2015-2022, DST again from 2023); current rules are never back-applied.
Session open/close are configurable and provisional (EGX hours changed over time and are shorter
in Ramadan); the ranking cutoff (14:30) is a separate, configurable project rule.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Iterable, Optional
from zoneinfo import ZoneInfo

OBSERVED = "observed_session"
WEEKEND = "weekend"
HOLIDAY = "official_holiday"
NO_SESSION = "no_session_observed"
OUTSIDE = "outside_coverage"


@dataclass
class DayStatus:
    day: date
    status: str
    is_trading_day: Optional[bool]          # None = cannot be determined
    uncertain: bool
    reason: str


@dataclass
class EffectiveDate:
    effective_trade_date: Optional[date]
    status: str                             # resolved | uncertain | outside_coverage | invalid_input
    uncertain: bool
    basis: str                              # timestamp_before_cutoff | timestamp_after_cutoff | non_trading_day | date_only
    skipped_unverified_days: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _hhmm(s: str) -> time:
    hh, mm = (int(x) for x in str(s).split(":"))
    return time(hh, mm)


class TradingCalendar:
    def __init__(self, sessions: Iterable[date], *, timezone: str = "Africa/Cairo",
                 weekend_days: Iterable[int] = (4, 5), holidays: Iterable[date] = (),
                 coverage_start: Optional[date] = None, coverage_end: Optional[date] = None,
                 ranking_cutoff: str = "14:30", session_hours: Optional[list[dict]] = None,
                 source: str = "unspecified"):
        self.sessions = frozenset(sessions)
        if not self.sessions and (coverage_start is None or coverage_end is None):
            raise ValueError("a calendar needs observed sessions or an explicit coverage range")
        self.tz = ZoneInfo(timezone)
        self.weekend = frozenset(int(d) for d in weekend_days)
        self.holidays = frozenset(holidays)
        self.coverage_start = coverage_start or min(self.sessions)
        self.coverage_end = coverage_end or max(self.sessions)
        self.cutoff = _hhmm(ranking_cutoff)
        self.session_hours = session_hours or [{"from": None, "to": None, "open": "10:00", "close": "14:30",
                                                "provisional": True}]
        self.source = source
        clash = sorted(self.sessions & self.holidays)
        if clash:
            raise ValueError(f"dates are both observed sessions and official holidays: {clash[:5]}")

    # ---------------------------------------------------------------- constructors
    @classmethod
    def from_csv(cls, path: str | Path, date_column: Optional[str] = None, **kw) -> "TradingCalendar":
        """One row per observed session. Uses `date_column`, else 'trade_date', else 'date'."""
        days = set()
        with Path(path).open(encoding="utf-8-sig", newline="") as fh:
            rows = csv.DictReader(fh)
            col = date_column or next((c for c in ("trade_date", "date") if c in (rows.fieldnames or [])), None)
            if col is None:
                raise ValueError(f"{path}: no trade_date/date column")
            for r in rows:
                v = (r.get(col) or "").strip()
                if v:
                    days.add(date.fromisoformat(v[:10]))
        kw.setdefault("source", f"csv:{Path(path).name}")
        return cls(days, **kw)

    @classmethod
    def from_database(cls, conn, **kw) -> "TradingCalendar":
        """Read-only: SELECT trade_date FROM trading_calendar (migration V2)."""
        with conn.cursor() as cur:
            cur.execute("SELECT trade_date FROM trading_calendar ORDER BY trade_date")
            days = {r[0] for r in cur.fetchall()}
        kw.setdefault("source", "postgresql:trading_calendar")
        return cls(days, **kw)

    @classmethod
    def from_config(cls, cal_cfg: dict, base_dir: Optional[Path] = None) -> Optional["TradingCalendar"]:
        """Build from the `trading_calendar` config block. source: none | csv. None when not configured."""
        if not cal_cfg or cal_cfg.get("source", "none") == "none":
            return None
        if cal_cfg["source"] != "csv":
            raise ValueError(f"unsupported trading_calendar.source {cal_cfg['source']!r} (use none or csv; "
                             "database calendars are passed in with TradingCalendar.from_database)")
        p = Path(cal_cfg["csv_path"])
        if not p.is_absolute() and base_dir is not None:
            p = base_dir / p
        hol = set()
        if cal_cfg.get("official_holidays_csv"):
            hp = Path(cal_cfg["official_holidays_csv"])
            hp = hp if hp.is_absolute() or base_dir is None else base_dir / hp
            hol = TradingCalendar.from_csv(hp, coverage_start=date.min, coverage_end=date.max).sessions
        return cls.from_csv(p, cal_cfg.get("date_column"), **_common_kwargs(cal_cfg), holidays=hol)

    # ---------------------------------------------------------------- day queries
    def day_status(self, d: date) -> DayStatus:
        if d < self.coverage_start or d > self.coverage_end:
            return DayStatus(d, OUTSIDE, None, True, f"outside calendar coverage {self.coverage_start}..{self.coverage_end}")
        if d in self.sessions:
            return DayStatus(d, OBSERVED, True, False, "session observed in market data")
        if d.weekday() in self.weekend:
            return DayStatus(d, WEEKEND, False, False, "EGX weekend")
        if d in self.holidays:
            return DayStatus(d, HOLIDAY, False, False, "official holiday list")
        return DayStatus(d, NO_SESSION, False, True,
                         "weekday without observed session and without an official holiday record")

    def is_trading_day(self, d: date) -> Optional[bool]:
        """True / False, or None when outside coverage."""
        return self.day_status(d).is_trading_day

    def _step(self, d: date, direction: int) -> tuple[Optional[date], list[str]]:
        skipped, cur = [], d + timedelta(days=direction)
        while True:
            st = self.day_status(cur)
            if st.status == OUTSIDE:
                return None, skipped
            if st.is_trading_day:
                return cur, skipped
            if st.uncertain:
                skipped.append(cur.isoformat())
            cur += timedelta(days=direction)

    def next_trading_day(self, d: date) -> Optional[date]:
        return self._step(d, 1)[0]

    def previous_trading_day(self, d: date) -> Optional[date]:
        return self._step(d, -1)[0]

    def _hours(self, d: date) -> Optional[dict]:
        for h in self.session_hours:
            lo = date.fromisoformat(str(h["from"])) if h.get("from") else date.min
            hi = date.fromisoformat(str(h["to"])) if h.get("to") else date.max
            if lo <= d <= hi:
                return h
        return None

    def get_session_open(self, d: date) -> Optional[datetime]:
        h = self._hours(d) if self.is_trading_day(d) else None
        return datetime.combine(d, _hhmm(h["open"]), self.tz) if h else None

    def get_session_close(self, d: date) -> Optional[datetime]:
        h = self._hours(d) if self.is_trading_day(d) else None
        return datetime.combine(d, _hhmm(h["close"]), self.tz) if h else None

    def session_hours_provisional(self, d: date) -> bool:
        h = self._hours(d)
        return bool(h is None or h.get("provisional", True))

    # ---------------------------------------------------------------- news timing
    def get_effective_trade_date(self, published_at: Optional[datetime] = None,
                                 published_date: Optional[date] = None) -> EffectiveDate:
        """
        Session an article may first inform (project rule, R__views.sql): published before the
        ranking cutoff on a trading day -> that day; at/after the cutoff or on a non-trading day ->
        next trading day. A date-only publication cannot be placed before the cutoff, so it maps
        conservatively to the next trading day after its date.
        """
        if published_at is not None:
            if published_at.tzinfo is None:
                return EffectiveDate(None, "invalid_input", True, "timestamp_without_timezone",
                                     notes=["naive timestamp: localise it before calling"])
            local = published_at.astimezone(self.tz)
            d, before = local.date(), local.time() < self.cutoff
            st = self.day_status(d)
            if st.status == OUTSIDE:
                return EffectiveDate(None, "outside_coverage", True, "timestamp", notes=[st.reason])
            if st.is_trading_day and before:
                return EffectiveDate(d, "resolved", False, "timestamp_before_cutoff")
            basis = "timestamp_after_cutoff" if st.is_trading_day else "non_trading_day"
            nxt, skipped = self._step(d, 1)
            if st.uncertain and before:
                # v0.7: an unverified publication day matters only before the cutoff (it would be that day's session
                # if it were one). At/after the cutoff the next session is the same either way: no uncertainty.
                skipped = [d.isoformat()] + skipped
        elif published_date is not None:
            d, basis = published_date, "date_only"
            nxt, skipped = self._step(d, 1)
            if self.day_status(d).status == OUTSIDE:
                return EffectiveDate(None, "outside_coverage", True, basis)
        else:
            return EffectiveDate(None, "invalid_input", True, "missing_timestamp")
        if nxt is None:
            return EffectiveDate(None, "outside_coverage", True, basis, skipped,
                                 ["next session is beyond calendar coverage"])
        return EffectiveDate(nxt, "uncertain" if skipped else "resolved", bool(skipped), basis, skipped)

    def validate_information_availability(self, published_at: Optional[datetime], decision_date: date,
                                          published_date: Optional[date] = None) -> dict[str, Any]:
        """May an article be used for a ranking made for `decision_date`? Never guesses."""
        eff = self.get_effective_trade_date(published_at, published_date)
        if eff.effective_trade_date is None:
            return {"available": None, "status": eff.status, "effective_trade_date": None, "uncertain": True}
        return {"available": eff.effective_trade_date <= decision_date, "status": eff.status,
                "effective_trade_date": eff.effective_trade_date.isoformat(), "uncertain": eff.uncertain}


def _common_kwargs(cal_cfg: dict) -> dict:
    kw: dict[str, Any] = {}
    for k in ("timezone", "weekend_days", "ranking_cutoff", "session_hours"):
        if cal_cfg.get(k) is not None:
            kw[k] = cal_cfg[k]
    for k in ("coverage_start", "coverage_end"):
        if cal_cfg.get(k):
            kw[k] = date.fromisoformat(str(cal_cfg[k]))
    return kw
