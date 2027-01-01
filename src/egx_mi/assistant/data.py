"""Read-only data functions for Dalil. Each calls the same API handler the dashboard page calls, and returns typed values.

Nothing here writes, runs SQL of its own, or computes a new result: the values are the ones the linked page shows.
A missing record raises NotFound; the template then shows the fixed "not found" message.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from fastapi import HTTPException

from egx_mi.api import baseline as baseline_api
from egx_mi.api import change as change_api
from egx_mi.api import companies as companies_api
from egx_mi.api import data_summary as data_api
from egx_mi.api import models_api
from egx_mi.api import news_analysis as news_api
from egx_mi.api import risk_ranking as rr
from egx_mi.assistant.plan import Calendar
from egx_mi.assistant.resolve import Companies, CompanyRef, Outside

MODEL_KEYS = ("price", "sentiment", "analysis", "newsOnly")
NEWS_ITEMS = 5


class NotFound(Exception):
    """The record is not in our data."""


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except HTTPException as e:
        if e.status_code == 404:
            raise NotFound(str(e.detail)) from None
        raise


# ── reference data ────────────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class PeriodSpan:
    key: str            # "development" | "final_test"
    first: dt.date
    last: dt.date
    days: int


@dataclass(frozen=True)
class Reference:
    calendar: Calendar
    companies: Companies
    periods: dict[str, list[PeriodSpan]]   # model key -> its evaluation periods
    horizon: int
    version: str                            # changes when any model's days change (cache key)
    outside: Outside = field(default_factory=Outside)   # other EGX companies in the database, never dropped silently


def reference(conn) -> Reference:
    cat = _call(models_api.catalogue, conn).data
    listing = _call(companies_api.companies, conn).data
    dates = {m.key: sorted(m.dates) for m in cat.models}
    periods = {m.key: [PeriodSpan(p.key, p.first, p.last, p.dates) for p in m.periods] for m in cat.models}
    refs = [CompanyRef(c.ticker, c.nameEn, c.nameAr) for c in listing]
    version = "|".join(f"{k}:{len(v)}:{v[-1] if v else ''}" for k, v in sorted(dates.items()))
    return Reference(Calendar(dates, cat.studyStart, cat.studyEnd), Companies(refs), periods, cat.horizonSessions,
                     version, _outside(conn, {r.ticker for r in refs}))


_OUTSIDE_SQL = """
SELECT c.company_id, c.name_en, c.name_ar,
       (SELECT a.alias FROM company_aliases a WHERE a.company_id = c.company_id AND a.alias_type = 'ticker'
         ORDER BY a.valid_to DESC NULLS FIRST, a.valid_from DESC NULLS LAST LIMIT 1) AS ticker,
       ARRAY(SELECT a.alias FROM company_aliases a WHERE a.company_id = c.company_id
              AND a.alias_type IN ('ticker', 'name_en', 'name_ar')) AS names
FROM companies c
"""


def _outside(conn, ours: set[str]) -> Outside:
    """Every other company in the database (ticker and names), for the never-drop-silently check."""
    rows = []
    for r in conn.execute(_OUTSIDE_SQL).fetchall():
        names = [n for n in (r["name_en"], r["name_ar"], *(r["names"] or [])) if n]
        if not r["ticker"] or any(n.upper() in ours for n in names):
            continue
        rows.append((r["ticker"], tuple(names)))
    return Outside(rows)


# ── ranking of one day ────────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class RankRow:
    rank: int
    ticker: str
    name_en: str | None
    name_ar: str | None
    light: str                  # red | yellow | green
    daily_volatility: float | None   # sd of daily returns, last 20 sessions (Risk ranking "Daily volatility")
    actual_rank: int | None     # known 20 sessions later, else None
    largest_fall: float | None


@dataclass(frozen=True)
class Day:
    model: str
    date: dt.date
    rows: tuple[RankRow, ...]

    @property
    def total(self) -> int:
        return len(self.rows)

    def row(self, ticker: str) -> RankRow:
        for r in self.rows:
            if r.ticker == ticker:
                return r
        raise NotFound(f"No rank for {ticker} on {self.date}.")


def day(conn, model: str, date: dt.date) -> Day:
    env = _call(rr.day, date, conn, model)
    return Day(model, date, tuple(RankRow(r.rank, r.ticker, r.nameEn, r.nameAr, r.light, r.dailyMove20, r.actualRank,
                                          r.largestFall) for r in env.data.rows))


# ── why a company has its rank (Explainability) ───────────────────────────────────────────────────────────
@dataclass(frozen=True)
class GroupPush:
    id: str
    label_en: str
    push: float          # score units; points = push x 100


@dataclass(frozen=True)
class FeaturePush:
    id: str
    label_en: str
    unit: str            # pct | egp | num | count
    group: str
    push: float
    value: float | None
    median: float | None
    place: int | None


@dataclass(frozen=True)
class Why:
    model: str
    date: dt.date
    ticker: str
    rank: int
    total: int
    light: str
    from_average: float
    groups: tuple[GroupPush, ...]        # largest effect first
    features: tuple[FeaturePush, ...]    # largest effect first


def why(conn, model: str, date: dt.date, ticker: str) -> Why:
    ex = _call(rr.explanation, date, conn, model).data
    c = next((c for c in ex.companies if c.ticker == ticker), None)
    if c is None:
        raise NotFound(f"No explanation for {ticker} on {date}.")
    meta = {f.id: f for f in ex.features}
    groups = []
    for g in ex.groups:
        ids = {f.id for f in ex.features if f.group == g.id}
        groups.append(GroupPush(g.id, g.label, sum(p.push for p in c.pushes if p.feature in ids)))
    feats = [FeaturePush(p.feature, meta[p.feature].label, meta[p.feature].unit, meta[p.feature].group, p.push, p.value,
                         p.median, p.place) for p in c.pushes if p.feature in meta]
    return Why(model, date, ticker, c.rank, len(ex.companies), c.light, c.fromAverage,
               tuple(sorted(groups, key=lambda g: -abs(g.push))), tuple(sorted(feats, key=lambda f: -abs(f.push))))


# ── why the rank changed between two days ─────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class ChangePart:
    feature: str
    label_en: str
    kind: str      # price | news
    total: float


@dataclass(frozen=True)
class RankChange:
    model: str
    ticker: str
    total: int
    date_from: dt.date
    date_to: dt.date
    rank_from: int
    rank_to: int
    score_from: float
    score_to: float
    score_change: float
    refitted: bool
    weights_and_intercept: float
    mainly: str            # own | others | both | none
    counterfactual: int
    parts: tuple[ChangePart, ...]
    price_total: float | None   # None when the model has no price inputs (or no news inputs for news_total)
    news_total: float | None


def rank_change(conn, model: str, ticker: str, date_to: dt.date, date_from: dt.date) -> RankChange:
    c = _call(change_api._change, model, conn, ticker, date_to, date_from).data
    kinds = {p.kind for p in c.parts}
    both = kinds == {"price", "news"}
    return RankChange(
        model, ticker, c.companies, c.before.date, c.after.date, c.rank.before, c.rank.after, c.before.score,
        c.after.score, c.scoreChange, c.refitted, c.weightTotal + c.interceptPart, c.rank.mainly, c.rank.counterfactual,
        tuple(ChangePart(p.feature, p.label, p.kind, p.total) for p in c.parts),
        sum(p.total for p in c.parts if p.kind == "price") if both else None,
        sum(p.total for p in c.parts if p.kind == "news") if both else None)


# ── model scores (Overview / Model comparison) ────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class ModelScores:
    period: str                    # final_test | development
    days: int
    first: dt.date
    last: dt.date
    ndcg3: dict[str, float | None]   # model key -> top-3 score
    baseline: float | None
    random: float | None


def model_scores(conn, period: str = "final_test") -> ModelScores:
    scores: dict[str, float | None] = {}
    random = None
    span = None
    for key in MODEL_KEYS:
        try:
            card = _call(rr.scorecard, conn, key).data
        except NotFound:
            scores[key] = None
            continue
        p = next((p for p in card.periods if p.key == period), None)
        scores[key] = p.scores.get("ndcg_3") if p else None
        if p and random is None:
            random, span = p.random.get("ndcg_3"), p
    if span is None:
        raise NotFound("No scores are loaded.")
    base = None
    try:
        b = _call(baseline_api.baseline, conn).data
        bp = next((p for p in b.periods if p.key == period), None)
        if bp and "ndcg_3" in bp.metrics:
            base = bp.metrics["ndcg_3"].baseline
    except NotFound:
        pass
    return ModelScores(period, span.dates, span.first, span.last, scores, base, random)


@dataclass(frozen=True)
class NewsDifference:
    model: str
    mean: float
    low: float
    high: float
    days: int


@dataclass(frozen=True)
class NewsHelp:
    unseen: tuple[NewsDifference, ...]
    development: tuple[NewsDifference, ...]

    @property
    def any_better(self) -> bool:
        return any(d.low > 0 for d in self.unseen)


def news_help(conn) -> NewsHelp:
    b = _call(baseline_api.baseline, conn).data

    def rows(period: str) -> tuple[NewsDifference, ...]:
        out = []
        for key in ("sentiment", "analysis", "newsOnly"):
            r = next((s for s in b.sensitivity if s.comparison == f"{key}_vs_price" and s.period == period), None)
            if r is not None and r.intervals.get("block_20"):
                lo, hi = r.intervals["block_20"]
                out.append(NewsDifference(key, r.mean, lo, hi, r.days))
        return tuple(out)

    unseen = rows("final_test")
    if len(unseen) != 3:
        raise NotFound("The news comparison is not loaded.")
    return NewsHelp(unseen, rows("development"))


# ── one company ───────────────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class CompanyFacts:
    ticker: str
    name_en: str
    name_ar: str | None
    industry: str
    last_close: float | None
    last_date: dt.date | None
    year_change: float | None
    articles: int
    news_days: int
    negative_share: float | None


def company(conn, ticker: str) -> CompanyFacts:
    d = _call(companies_api.company, ticker, conn).data
    c = d.company
    return CompanyFacts(c.ticker, c.nameEn, c.nameAr, c.industry, c.lastClose, c.lastDate, c.yearChange,
                        d.news.articles, d.news.newsDays, d.news.negativeShare)


# ── stored news ───────────────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Headline:
    date: dt.date
    source: str
    title: str        # stored headline, shown as stored (never translated or summarised)
    excerpt: str      # stored short excerpt
    url: str


@dataclass(frozen=True)
class NewsList:
    ticker: str | None
    date_from: dt.date | None
    date_to: dt.date | None
    total: int
    items: tuple[Headline, ...]


def news(conn, ticker: str | None, date_from: dt.date | None, date_to: dt.date | None) -> NewsList:
    page = _call(news_api.feed, conn, q="", company=ticker or "", sentiment=None, source="", start=date_from,
                 end=date_to, flagged=False, held=False, decision=None, page=1, pageSize=NEWS_ITEMS).data
    items = tuple(Headline(i.date, i.source, i.title, i.excerpt, i.url) for i in page.items
                  if i.url.startswith(("https://", "http://")))
    return NewsList(ticker, date_from, date_to, page.total, items)


# ── what data the app holds ───────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class ModelDays:
    model: str
    days: int
    first: dt.date
    last: dt.date


@dataclass(frozen=True)
class Available:
    study_start: dt.date
    study_end: dt.date
    companies: int
    prices: int
    articles: int
    articles_first: dt.date | None
    articles_last: dt.date | None
    models: tuple[ModelDays, ...]


_STUDY_PRICES_SQL = "SELECT count(*) AS n FROM poc_stock_prices_daily WHERE trade_date BETWEEN %s AND %s"


def available(conn, ref: Reference) -> Available:
    poc = _call(data_api.summary, conn).data.poc
    models = tuple(ModelDays(k, len(v), v[0], v[-1]) for k, v in ref.calendar.dates.items() if v)
    # The rows before the study year only warm the models up (bug hunt B10): count the study year, as the text says.
    prices = conn.execute(_STUDY_PRICES_SQL, (ref.calendar.study_start, ref.calendar.study_end)).fetchone()["n"]
    return Available(ref.calendar.study_start, ref.calendar.study_end, poc.companies, prices,
                     poc.articles.rows, poc.articles.first, poc.articles.last,
                     tuple(sorted(models, key=lambda m: MODEL_KEYS.index(m.model))))
