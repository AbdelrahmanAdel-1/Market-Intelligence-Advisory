"""/v1/models and /v1/market: read-only views across the four volatility-ranking models.

- ``GET /v1/models``: the four models, each with its own prediction dates and periods, the dates
  all four share, and the study window.
- ``GET /v1/models/{model}/history``: every stored ranking of one model in one compact response
  (rank, score and, once known, the actual rank), so the dashboard can replay it without a request
  per day.
- ``GET /v1/market/weekly-volatility``: what actually happened, per company and week: the spread of
  daily returns. It is the same for every model.

Nothing is trained or changed here: the API only reads ``model_runs``, ``predictions`` and
``poc_stock_prices_daily``. Served by the same app as the risk ranking.
"""
from __future__ import annotations

import datetime as dt
import math
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from egx_mi.api.risk_ranking import LABELS, Connection, ModelKey
from egx_mi.config import SETTINGS

router = APIRouter(prefix="/v1/models", tags=["models"])
market = APIRouter(prefix="/v1/market", tags=["market"])

POC = SETTINGS["poc"]
STUDY_START, STUDY_END = dt.date.fromisoformat(POC["start"]), dt.date.fromisoformat(POC["end"])
MODEL_ORDER: tuple[ModelKey, ...] = ("price", "sentiment", "analysis", "newsOnly")
Period = Literal["development", "final_test"]
# A week needs at least this many daily returns before its spread is shown.
MIN_WEEK_RETURNS = 3


class Provenance(BaseModel):
    kind: Literal["real"] = "real"
    note: str = ("Real results: the stored predictions of the four volatility-ranking models on the 15 companies in this prototype, "
                 "a historical study from 1 Aug 2021 to 31 Jul 2022.")
    sources: list[str] = ["PostgreSQL: model_runs, predictions"]


class PeriodBounds(BaseModel):
    key: Period
    first: dt.date
    last: dt.date
    dates: int


class ModelEntry(BaseModel):
    key: ModelKey
    runLabel: str
    dates: list[dt.date]
    periods: list[PeriodBounds]


class Catalogue(BaseModel):
    studyStart: dt.date
    studyEnd: dt.date
    horizonSessions: int
    models: list[ModelEntry]
    sharedDates: list[dt.date]


class CatalogueEnvelope(BaseModel):
    data: Catalogue
    provenance: Provenance


class HistoryDay(BaseModel):
    date: dt.date
    period: Period | None  # None: outside both evaluation periods
    ranks: list[int]  # in the order of `tickers`
    scores: list[float]
    actual: list[int | None]  # actual rank once 20 sessions have passed, else None


class History(BaseModel):
    model: ModelKey
    tickers: list[str]
    days: list[HistoryDay]


class HistoryEnvelope(BaseModel):
    data: History
    provenance: Provenance


class Week(BaseModel):
    start: dt.date  # the Sunday that opens the EGX week (sessions run Sunday to Thursday)
    end: dt.date  # the week's last session in the data
    sessions: int


class WeeklyVolatility(BaseModel):
    tickers: list[str]
    weeks: list[Week]
    values: list[list[float | None]]  # [week][ticker]: standard deviation of daily returns that week
    minReturns: int


class WeeklyEnvelope(BaseModel):
    data: WeeklyVolatility
    provenance: Provenance


def period_bounds(metrics: dict) -> list[PeriodBounds]:
    out = []
    for key in ("development", "final_test"):
        raw = (metrics or {}).get(key)
        if raw:
            out.append(PeriodBounds(key=key, first=dt.date.fromisoformat(str(raw["first"])[:10]),
                                    last=dt.date.fromisoformat(str(raw["last"])[:10]), dates=int(raw["dates"])))
    return out


def period_of(day: dt.date, periods: list[PeriodBounds]) -> Period | None:
    return next((p.key for p in periods if p.first <= day <= p.last), None)


def shared_dates(models: list[ModelEntry]) -> list[dt.date]:
    if not models:
        return []
    common = set(models[0].dates)
    for m in models[1:]:
        common &= set(m.dates)
    return sorted(common)


def _run(conn, model: ModelKey) -> dict | None:
    return conn.execute("SELECT run_id, metrics, config->'horizon_sessions' AS horizon FROM model_runs "
                        "WHERE model_label = %s ORDER BY run_id DESC LIMIT 1", (LABELS[model],)).fetchone()


@router.get("")
def catalogue(conn: Connection) -> CatalogueEnvelope:
    models, horizon = [], None
    for key in MODEL_ORDER:
        run = _run(conn, key)
        if run is None:
            continue
        horizon = horizon or run["horizon"]
        dates = conn.execute("SELECT DISTINCT trade_date FROM predictions WHERE run_id = %s ORDER BY trade_date",
                             (run["run_id"],)).fetchall()
        models.append(ModelEntry(key=key, runLabel=LABELS[key], dates=[d["trade_date"] for d in dates],
                                 periods=period_bounds(run["metrics"])))
    if not models:
        raise HTTPException(status_code=404, detail="No model is loaded.")
    return CatalogueEnvelope(provenance=Provenance(), data=Catalogue(
        studyStart=STUDY_START, studyEnd=STUDY_END, horizonSessions=int(horizon or 20), models=models,
        sharedDates=shared_dates(models)))


def build_history(model: ModelKey, rows: list[dict], periods: list[PeriodBounds]) -> History:
    """Rows of (trade_date, ticker, rank, score, actual) into one entry per day, tickers in a fixed order."""
    tickers = sorted({r["ticker"] for r in rows})
    at = {t: i for i, t in enumerate(tickers)}
    days: dict[dt.date, HistoryDay] = {}
    for r in rows:
        d = days.get(r["trade_date"])
        if d is None:
            n = len(tickers)
            d = days[r["trade_date"]] = HistoryDay(date=r["trade_date"], period=period_of(r["trade_date"], periods),
                                                   ranks=[0] * n, scores=[math.nan] * n, actual=[None] * n)
        i = at[r["ticker"]]
        d.ranks[i], d.scores[i], d.actual[i] = int(r["rank"]), float(r["score"]), r["actual"]
    for d in days.values():
        if 0 in d.ranks:
            raise ValueError(f"{model}: {d.date} does not rank every company.")
    return History(model=model, tickers=tickers, days=[days[k] for k in sorted(days)])


@router.get("/{model}/history")
def history(model: ModelKey, conn: Connection) -> HistoryEnvelope:
    run = _run(conn, model)
    if run is None:
        raise HTTPException(status_code=404, detail="This model is not loaded.")
    rows = conn.execute(
        """
        WITH d AS (SELECT key::date AS trade_date, value AS companies
                   FROM model_runs, jsonb_each(config->'days') WHERE run_id = %(run)s)
        SELECT p.trade_date, d.companies->p.company_id->>'ticker' AS ticker, p.rank, p.score,
               (d.companies->p.company_id->>'actual_rank')::int AS actual
        FROM predictions p JOIN d USING (trade_date) WHERE p.run_id = %(run)s ORDER BY p.trade_date, p.rank
        """, {"run": run["run_id"]}).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="This model has no predictions.")
    return HistoryEnvelope(provenance=Provenance(), data=build_history(model, rows, period_bounds(run["metrics"])))


def week_start(day: dt.date) -> dt.date:
    """The Sunday on or before ``day`` (EGX sessions run Sunday to Thursday)."""
    return day - dt.timedelta(days=(day.weekday() + 1) % 7)


def weekly_volatility(rows: list[dict]) -> WeeklyVolatility:
    """Rows of (ticker, trade_date, ret) into the sample standard deviation of each company's daily returns per week.

    A week with fewer than MIN_WEEK_RETURNS returns for a company stays empty (None); gaps are not filled.
    """
    tickers = sorted({r["ticker"] for r in rows})
    at = {t: i for i, t in enumerate(tickers)}
    returns: dict[dt.date, list[list[float]]] = {}
    last: dict[dt.date, dt.date] = {}
    sessions: dict[dt.date, set[dt.date]] = {}
    for r in rows:
        w = week_start(r["trade_date"])
        returns.setdefault(w, [[] for _ in tickers])
        sessions.setdefault(w, set()).add(r["trade_date"])
        last[w] = max(last.get(w, r["trade_date"]), r["trade_date"])
        if r["ret"] is not None:
            returns[w][at[r["ticker"]]].append(float(r["ret"]))

    def spread(values: list[float]) -> float | None:
        if len(values) < MIN_WEEK_RETURNS:
            return None
        mean = sum(values) / len(values)
        return math.sqrt(sum((v - mean) ** 2 for v in values) / (len(values) - 1))

    weeks = sorted(returns)
    return WeeklyVolatility(tickers=tickers, minReturns=MIN_WEEK_RETURNS,
                            weeks=[Week(start=w, end=last[w], sessions=len(sessions[w])) for w in weeks],
                            values=[[spread(v) for v in returns[w]] for w in weeks])


@market.get("/weekly-volatility")
def weekly(conn: Connection) -> WeeklyEnvelope:
    rows = conn.execute(
        "SELECT ticker, trade_date, daily_adjusted_return AS ret FROM poc_stock_prices_daily "
        "WHERE trade_date BETWEEN %s AND %s AND is_usable ORDER BY trade_date", (STUDY_START, STUDY_END)).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="No prices are loaded.")
    return WeeklyEnvelope(data=weekly_volatility(rows), provenance=Provenance(
        note="Real prices: for each company and EGX week (Sunday to Thursday), the standard deviation of its daily "
             f"returns that week. Weeks with fewer than {MIN_WEEK_RETURNS} returns are left empty. This is what "
             "happened, and it is the same for every model.",
        sources=["PostgreSQL: poc_stock_prices_daily"]))
