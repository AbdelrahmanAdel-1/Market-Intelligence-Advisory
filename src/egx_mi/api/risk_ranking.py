"""/v1/risk-ranking: the daily risk ranking loaded by egx_mi.models.risk_daily.

The same app also serves /v1/news-analysis (egx_mi.api.news_analysis).

    uvicorn --factory egx_mi.api.risk_ranking:create_app --port 8000

Read-only. Nothing is retrained here: the scorecard only summarises the stored ranks against the
stored outcomes (egx_mi.evaluation.ranking_scorecard), the same way the experiments score them.
Only the dashboard's Next.js server calls it, so there is no CORS. `router` can be included in another app that sets ``app.state.dsn``.
"""
from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import threading
from collections.abc import AsyncIterator, Iterator
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from pydantic import BaseModel

from egx_mi.evaluation import ranking_scorecard as sc

# Same label risk_daily writes (not imported: that would pull the model code into the API).
MODEL_LABEL = "A_quant_only_risk_ranker"
# The four explained models: the price-only ranker in use, and the three tested news models.
LABELS = {"price": MODEL_LABEL, "sentiment": "B_price_sentiment_risk_ranker",
          "analysis": "C_price_news_analysis_risk_ranker", "newsOnly": "D_news_only_risk_ranker"}
ModelKey = Literal["price", "sentiment", "analysis", "newsOnly"]
CONNECT_TIMEOUT_SECONDS = 5
# Database connections open at once (PostgreSQL allows 100 in all). A page load makes up to about ten API calls at
# the same time, so a dozen visitors loading pages together used to exceed the server's limit ("too many clients")
# and get "database not reachable". Page requests now wait for a free slot without holding a worker thread (an async
# semaphore; a thread-blocking one would starve the thread pool the endpoints run in). Dalil's own connections, made
# from its worker threads, have a separate small limit.
MAX_CONNECTIONS = 30
DALIL_CONNECTIONS = 10
SLOT_WAIT_SECONDS = 20
_loop_slots: dict[int, asyncio.Semaphore] = {}
_slots = threading.BoundedSemaphore(DALIL_CONNECTIONS)


def _request_slots() -> asyncio.Semaphore:
    """One semaphore per event loop (tests start a new loop per client)."""
    loop = asyncio.get_running_loop()
    return _loop_slots.setdefault(id(loop), asyncio.Semaphore(MAX_CONNECTIONS))


def _open(dsn: str) -> psycopg.Connection:
    conn = psycopg.connect(dsn, row_factory=dict_row, connect_timeout=CONNECT_TIMEOUT_SECONDS)
    try:
        conn.read_only = True
        conn.execute("SET statement_timeout = '10s'")
    except BaseException:
        conn.close()
        raise
    return conn


@contextlib.contextmanager
def read_only_connection(dsn: str) -> Iterator[psycopg.Connection]:
    """For code running in worker threads (Dalil): a read-only connection, counted against DALIL_CONNECTIONS."""
    if not _slots.acquire(timeout=SLOT_WAIT_SECONDS):
        raise psycopg.OperationalError("All database connections are busy.")
    try:
        conn = _open(dsn)
        try:
            yield conn
        finally:
            conn.close()
    finally:
        _slots.release()


Light = Literal["red", "yellow", "green"]


class Provenance(BaseModel):
    kind: Literal["real"] = "real"
    note: str = ("Real results: the price model, run on the 15 companies in this prototype. It ranks "
                 "expected price swings over the next 20 trading days, not expected profit or loss.")
    sources: list[str] = ["PostgreSQL: model_runs, predictions"]


SENTIMENT = Provenance(note="Real results: the price + news tone model (the price model plus six news-tone inputs), "
                            "trained only on the past on its own schedule. Tested, not in use.",
                       sources=["PostgreSQL: model_runs, predictions", "Laya output"])


ANALYSIS = Provenance(note="Real results: the price + news events model (the price model plus six news-tone "
                            "inputs and four news-event inputs from approved articles), trained only on the past on the same "
                            "schedule as the other models. Tested, not in use.",
                       sources=["PostgreSQL: model_runs, predictions", "Laya output", "JAIS LLM events (PASS only)"])
NEWS_ONLY = Provenance(note="Real results: the news-only model, which learns from the six news-tone inputs "
                             "and four news-event inputs only, with no prices, trained only on the past on the same schedule. "
                             "Tested, not in use.",
                        sources=["PostgreSQL: model_runs, predictions", "Laya output", "JAIS LLM events (PASS only)"])
PROVENANCE = {"sentiment": SENTIMENT, "analysis": ANALYSIS, "newsOnly": NEWS_ONLY}


def provenance(model: str) -> Provenance:
    return PROVENANCE.get(model, Provenance())


class PeriodResult(BaseModel):
    first: dt.date
    last: dt.date
    dates: int
    ndcgAt3: float
    randomNdcgAt3: float
    largeFallRate: dict[Light, float]


class RiskSummary(BaseModel):
    dates: list[dt.date]
    horizonSessions: int
    largeFall: float
    development: PeriodResult
    finalTest: PeriodResult


class RiskRow(BaseModel):
    rank: int
    light: Light
    ticker: str
    nameEn: str | None
    nameAr: str | None
    reason: str
    evidence: str
    dailyMove20: float | None
    actualRank: int | None
    largestFall: float | None
    score: float | None = None


class RiskDay(BaseModel):
    date: dt.date
    rows: list[RiskRow]


class ExplainGroup(BaseModel):
    id: str
    label: str
    share: float  # of the model's total push, averaged over all days


class ExplainFeature(BaseModel):
    id: str
    label: str
    unit: Literal["pct", "egp", "num", "count"]
    group: str
    size: float  # average size of the push, in score units


class Push(BaseModel):
    feature: str
    push: float  # added to the score, compared with that day's average company
    place: int | None  # 1 = highest value among the companies that day; None when there is no value (no news)
    value: float | None
    median: float | None  # of the companies that day


class Note(BaseModel):
    group: str
    headline: str
    evidence: str


class CompanyExplanation(BaseModel):
    rank: int
    light: Light
    ticker: str
    reason: str
    evidence: str
    fromAverage: float  # score minus the day's average score; equals the sum of the pushes
    pushes: list[Push]
    notes: list[Note]


class RiskExplanation(BaseModel):
    date: dt.date
    groups: list[ExplainGroup]
    features: list[ExplainFeature]
    companies: list[CompanyExplanation]


class ScorecardPeriod(BaseModel):
    key: Literal["development", "final_test"]
    first: dt.date
    last: dt.date
    dates: int
    scores: dict[str, float]  # metric -> the model's average over the period's days
    random: dict[str, float]  # metric -> what a random order scores on average


class ScorecardDay(BaseModel):
    date: dt.date
    period: Literal["development", "final_test"] | None  # None between the two published periods
    scores: dict[str, float]


class Scorecard(BaseModel):
    metrics: list[str]
    lowerIsBetter: list[str]
    periods: list[ScorecardPeriod]
    daily: list[ScorecardDay]  # every day whose outcome is known


class ScorecardEnvelope(BaseModel):
    data: Scorecard
    provenance: Provenance


class ExplanationEnvelope(BaseModel):
    data: RiskExplanation
    provenance: Provenance


class SummaryEnvelope(BaseModel):
    data: RiskSummary
    provenance: Provenance


class DayEnvelope(BaseModel):
    data: RiskDay
    provenance: Provenance


router = APIRouter(prefix="/v1/risk-ranking", tags=["risk ranking"])


async def connection(request: Request) -> AsyncIterator[psycopg.Connection]:
    """One read-only connection per request, at most MAX_CONNECTIONS at once."""
    slots = _request_slots()
    try:
        await asyncio.wait_for(slots.acquire(), SLOT_WAIT_SECONDS)
    except asyncio.TimeoutError:
        raise psycopg.OperationalError("All database connections are busy.") from None
    try:
        conn = await run_in_threadpool(_open, request.app.state.dsn)
        try:
            yield conn
        finally:
            await run_in_threadpool(conn.close)
    finally:
        slots.release()


Connection = Annotated[psycopg.Connection, Depends(connection)]


def light_for(rank: int, companies: int) -> Light:
    return ("red", "yellow", "green")[min(2, (rank - 1) * 3 // companies)]


def _period(raw: dict) -> PeriodResult:
    return PeriodResult(first=raw["first"], last=raw["last"], dates=raw["dates"], ndcgAt3=raw["ndcg_at_3"],
                        randomNdcgAt3=raw["random_ndcg_at_3"], largeFallRate=raw["large_fall_rate"])


@router.get("")
def summary(conn: Connection, model: ModelKey = "price") -> SummaryEnvelope:
    run = conn.execute(
        "SELECT run_id, metrics, config->'horizon_sessions' AS horizon, config->'large_fall' AS large_fall "
        "FROM model_runs WHERE model_label = %s ORDER BY run_id DESC LIMIT 1", (LABELS[model],)).fetchone()
    if run is None:
        raise HTTPException(status_code=404, detail="No risk ranking is loaded.")
    dates = conn.execute("SELECT DISTINCT trade_date FROM predictions WHERE run_id = %s ORDER BY trade_date",
                         (run["run_id"],)).fetchall()
    return SummaryEnvelope(provenance=provenance(model), data=RiskSummary(
        dates=[d["trade_date"] for d in dates], horizonSessions=run["horizon"], largeFall=run["large_fall"],
        development=_period(run["metrics"]["development"]), finalTest=_period(run["metrics"]["final_test"])))


_SCORECARDS: dict[int, Scorecard] = {}


def build_scorecard(rows: list[dict], published: dict) -> Scorecard:
    """Score each day with a known outcome, then average within the two published periods."""
    by_day: dict[dt.date, list[tuple[int, int]]] = {}
    for r in rows:
        if r["actual"] is not None:
            by_day.setdefault(r["trade_date"], []).append((r["rank"], r["actual"]))
    bounds = {k: (dt.date.fromisoformat(str(v["first"])[:10]), dt.date.fromisoformat(str(v["last"])[:10]))
              for k in ("development", "final_test") if (v := published.get(k))}
    daily, n = [], 0
    for d in sorted(by_day):
        pairs = by_day[d]
        n = len(pairs)
        period = next((k for k, (a, b) in bounds.items() if a <= d <= b), None)
        daily.append(ScorecardDay(date=d, period=period, scores=sc.day_scores([p for p, _ in pairs], [a for _, a in pairs])))
    periods = []
    for key, (first, last) in bounds.items():
        days = [x for x in daily if x.period == key]
        if days:
            periods.append(ScorecardPeriod(key=key, first=first, last=last, dates=len(days),
                                           scores={m: sum(x.scores[m] for x in days) / len(days) for m in sc.METRICS},
                                           random=sc.random_scores(n)))
    return Scorecard(metrics=list(sc.METRICS), lowerIsBetter=sorted(sc.LOWER_IS_BETTER), periods=periods, daily=daily)


@router.get("/scorecard")
def scorecard(conn: Connection, model: ModelKey = "price") -> ScorecardEnvelope:
    """Every ranking metric, per day and per published period, for one model."""
    run = conn.execute("SELECT run_id, metrics FROM model_runs WHERE model_label = %s ORDER BY run_id DESC LIMIT 1",
                       (LABELS[model],)).fetchone()
    if run is None:
        raise HTTPException(status_code=404, detail="No risk ranking is loaded.")
    if run["run_id"] not in _SCORECARDS:
        rows = conn.execute(
            """
            WITH run AS (SELECT run_id, config->'days' AS days FROM model_runs WHERE run_id = %(run)s),
                 d AS (SELECT key::date AS trade_date, value AS companies FROM run, jsonb_each(run.days))
            SELECT p.trade_date, p.rank, (d.companies->p.company_id->>'actual_rank')::int AS actual
            FROM predictions p JOIN d USING (trade_date) WHERE p.run_id = %(run)s ORDER BY p.trade_date, p.rank
            """, {"run": run["run_id"]}).fetchall()
        _SCORECARDS[run["run_id"]] = build_scorecard(rows, run["metrics"])
    return ScorecardEnvelope(provenance=provenance(model), data=_SCORECARDS[run["run_id"]])


@router.get("/{date}")
def day(date: dt.date, conn: Connection, model: ModelKey = "price") -> DayEnvelope:
    """One day's ranking by any of the four models (the price model when none is named)."""
    rows = conn.execute(
        """
        WITH run AS (SELECT run_id, config->'days'->%(key)s AS details FROM model_runs
                     WHERE model_label = %(label)s ORDER BY run_id DESC LIMIT 1)
        SELECT p.rank, p.score, c.name_en, c.name_ar, run.details->p.company_id AS d
        FROM run JOIN predictions p USING (run_id) JOIN companies c USING (company_id)
        WHERE p.trade_date = %(date)s ORDER BY p.rank
        """, {"key": date.isoformat(), "label": LABELS[model], "date": date}).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail=f"No risk ranking for {date}.")
    return DayEnvelope(provenance=provenance(model), data=RiskDay(date=date, rows=[
        RiskRow(rank=r["rank"], light=light_for(r["rank"], len(rows)), ticker=r["d"]["ticker"],
                nameEn=r["name_en"], nameAr=r["name_ar"], reason=r["d"]["reason"],
                evidence=r["d"]["evidence"],
                dailyMove20=r["d"]["daily_move_20"], actualRank=r["d"]["actual_rank"],
                largestFall=r["d"]["largest_fall"],
                score=None if r.get("score") is None else float(r["score"])) for r in rows]))


@router.get("/{date}/explanation")
def explanation(date: dt.date, conn: Connection, model: ModelKey = "price") -> ExplanationEnvelope:
    rows = conn.execute(
        """
        WITH run AS (SELECT run_id, config->'explain' AS explain, config->'days'->%(key)s AS details
                     FROM model_runs WHERE model_label = %(label)s ORDER BY run_id DESC LIMIT 1)
        SELECT p.rank, p.score, p.score - avg(p.score) OVER () AS from_average,
               run.explain, run.details->p.company_id AS d
        FROM run JOIN predictions p USING (run_id) WHERE p.trade_date = %(date)s ORDER BY p.rank
        """, {"key": date.isoformat(), "label": LABELS[model], "date": date}).fetchall()
    if not rows or rows[0]["explain"] is None:
        raise HTTPException(status_code=404, detail=f"No explanation for {date}.")
    return ExplanationEnvelope(provenance=provenance(model), data=RiskExplanation(
        date=date, **rows[0]["explain"], companies=[CompanyExplanation(
            rank=r["rank"], light=light_for(r["rank"], len(rows)), ticker=r["d"]["ticker"], reason=r["d"]["reason"],
                evidence=r["d"]["evidence"],
            fromAverage=r["from_average"],
            notes=[Note(group=g, **n) for g, n in r["d"]["notes"].items()],
            pushes=[Push(feature=f, push=v[0], place=v[1], value=v[2], median=v[3])
                    for f, v in r["d"]["pushes"].items()]) for r in rows]))


def create_app(dsn: str | None = None) -> FastAPI:
    if dsn is None:
        from egx_mi.config import pg_dsn
        dsn = pg_dsn()
    from egx_mi.api.assistant import router as assistant_router
    from egx_mi.api.baseline import router as baseline_router
    from egx_mi.api.change import router as change_router
    from egx_mi.api.companies import router as companies_router
    from egx_mi.api.data_summary import router as data_router
    from egx_mi.api.models_api import market as market_router
    from egx_mi.api.models_api import router as models_router
    from egx_mi.api.news_analysis import router as news_router

    app = FastAPI(title="EGX risk ranking API", version="1")
    app.state.dsn = dsn
    app.include_router(router)
    app.include_router(news_router)
    app.include_router(companies_router)
    app.include_router(data_router)
    app.include_router(baseline_router)
    app.include_router(models_router)
    app.include_router(change_router)
    app.include_router(market_router)
    app.include_router(assistant_router)

    @app.exception_handler(psycopg.OperationalError)
    async def database_unavailable(request: Request, exc: psycopg.OperationalError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": "The database is not reachable."})

    return app
