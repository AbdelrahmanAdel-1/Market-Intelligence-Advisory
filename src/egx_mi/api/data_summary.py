"""/v1/data/summary: what the research stands on, counted live from PostgreSQL.

Read-only counts for the Data & universe page: the full data layer (securities, daily prices,
index days, news by source) and the POC study (15 companies, one year, the news the models use).
"""
from __future__ import annotations

import datetime as dt
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from egx_mi.api.risk_ranking import Connection

router = APIRouter(prefix="/v1/data", tags=["data"])


class Span(BaseModel):
    rows: int
    first: dt.date | None
    last: dt.date | None


class NamedSpan(Span):
    name: str


class Poc(BaseModel):
    companies: int
    prices: Span
    articles: Span
    articleCompanyLinks: int
    llmArticles: int | None
    llmApprovedArticles: int | None


class DataSummary(BaseModel):
    securities: int
    securitiesWithPrices: int
    prices: Span
    indices: list[NamedSpan]
    news: Span
    newsBySource: list[NamedSpan]
    indexPeriods: int
    poc: Poc


class Provenance(BaseModel):
    kind: Literal["real"] = "real"
    note: str = "Real counts, read live from the project database."
    sources: list[str] = ["PostgreSQL"]


class DataSummaryEnvelope(BaseModel):
    data: DataSummary
    provenance: Provenance


def _span(row: dict) -> dict:
    return {"rows": row["n"], "first": row["first"], "last": row["last"]}


@router.get("/summary")
def summary(conn: Connection) -> DataSummaryEnvelope:
    def one(sql: str) -> dict:
        return conn.execute(sql).fetchone()

    prices = one("SELECT count(*) n, min(trade_date) AS first, max(trade_date) AS last, "
                 "count(DISTINCT company_id) c FROM stock_prices_daily")
    indices = conn.execute("SELECT index_code AS name, count(*) n, min(trade_date) AS first, max(trade_date) AS last "
                           "FROM index_prices_daily GROUP BY index_code ORDER BY index_code").fetchall()
    news = one("SELECT count(*) n, min(published_at)::date AS first, max(published_at)::date AS last FROM news_articles")
    by_source = conn.execute(
        "SELECT s.name, count(a.*) n, min(a.published_at)::date AS first, max(a.published_at)::date AS last "
        "FROM news_sources s LEFT JOIN news_articles a USING (news_source_id) GROUP BY s.name ORDER BY count(a.*) DESC"
    ).fetchall()
    poc_prices = one("SELECT count(*) n, min(trade_date) AS first, max(trade_date) AS last, "
                     "count(DISTINCT company_id) c FROM poc_stock_prices_daily")
    poc_news = one("SELECT count(*) n, min(effective_trade_date) AS first, max(effective_trade_date) AS last, "
                   "coalesce(sum(cardinality(company_ids)), 0) links FROM direct_poc_article_news")
    scope = one("SELECT config->'events'->'scope' AS s FROM model_runs WHERE model_label = 'news_analysis_layer' "
                "ORDER BY run_id DESC LIMIT 1")
    s = (scope or {}).get("s") or {}
    return DataSummaryEnvelope(provenance=Provenance(), data=DataSummary(
        securities=one("SELECT count(*) n FROM companies")["n"], securitiesWithPrices=prices["c"],
        prices=_span(prices), indices=[NamedSpan(name=r["name"], **_span(r)) for r in indices],
        news=_span(news), newsBySource=[NamedSpan(name=r["name"], **_span(r)) for r in by_source],
        indexPeriods=one("SELECT count(*) n FROM index_periods")["n"],
        poc=Poc(companies=poc_prices["c"], prices=_span(poc_prices), articles=_span(poc_news),
                articleCompanyLinks=poc_news["links"], llmArticles=s.get("articles"),
                llmApprovedArticles=s.get("usedArticles"))))


# ── index membership: index_periods + index_constituents, as stored ─────────────────────────

class Member(BaseModel):
    companyId: str
    ticker: str
    hasPrices: bool


class Period(BaseModel):
    name: str
    index: str
    first: dt.date
    last: dt.date
    statedCount: int | None
    members: list[Member]


class Security(BaseModel):
    companyId: str
    ticker: str
    name: str | None


class Universe(BaseModel):
    periods: list[Period]
    securities: list[Security]


class UniverseEnvelope(BaseModel):
    data: Universe
    provenance: Provenance


# Latest ticker per company: index_constituents for the period, company_aliases for everyone else.
TICKER_SQL = (
    "SELECT DISTINCT ON (company_id) company_id, alias AS ticker FROM company_aliases "
    "WHERE alias_type = 'ticker' ORDER BY company_id, valid_to DESC NULLS FIRST, valid_from DESC NULLS LAST"
)


@router.get("/universe")
def universe(conn: Connection) -> UniverseEnvelope:
    periods = conn.execute(
        "SELECT period_id, index_code, period_name, start_date, end_date, constituent_count "
        "FROM index_periods ORDER BY start_date, index_code").fetchall()
    rows = conn.execute(
        "SELECT period_id, company_id, ticker_at_period, has_prices FROM index_constituents "
        "ORDER BY period_id, ticker_at_period").fetchall()
    by_period: dict[int, list[Member]] = {}
    latest: dict[str, str] = {}
    order = {p["period_id"]: i for i, p in enumerate(periods)}
    for r in sorted(rows, key=lambda r: order.get(r["period_id"], -1)):
        by_period.setdefault(r["period_id"], []).append(
            Member(companyId=r["company_id"], ticker=r["ticker_at_period"], hasPrices=r["has_prices"]))
        latest[r["company_id"]] = r["ticker_at_period"]  # periods are in date order: the last one wins
    names = {r["company_id"]: r["name_en"] or r["name_ar"] for r in conn.execute(
        "SELECT company_id, name_en, name_ar FROM companies WHERE company_id = ANY(%s)", (list(latest),)).fetchall()}
    return UniverseEnvelope(
        provenance=Provenance(note="Real index reviews and members, as stored in index_periods and index_constituents.",
                              sources=["PostgreSQL: index_periods, index_constituents"]),
        data=Universe(
            periods=[Period(name=p["period_name"], index=p["index_code"], first=p["start_date"], last=p["end_date"],
                            statedCount=p["constituent_count"], members=by_period.get(p["period_id"], []))
                     for p in periods],
            securities=sorted((Security(companyId=c, ticker=t, name=names.get(c)) for c, t in latest.items()),
                              key=lambda s: s.ticker)))


# ── news: every article in news_articles, by month (Cairo time), source and company ─────────

class SourceMonths(BaseModel):
    name: str
    counts: list[int]


class CompanyMonths(BaseModel):
    companyId: str
    ticker: str
    name: str | None
    counts: list[int]
    total: int


class LinkMethod(BaseModel):
    method: str | None
    links: int


class NewsLinks(BaseModel):
    articles: int
    linkedArticles: int
    companies: int
    links: int
    methods: list[LinkMethod]


class Records(BaseModel):
    sourceRecords: int
    articles: int
    withRejectionReasons: int


class NewsCoverage(BaseModel):
    months: list[str]
    bySource: list[SourceMonths]
    byCompany: list[CompanyMonths]
    links: NewsLinks
    records: Records


class NewsCoverageEnvelope(BaseModel):
    data: NewsCoverage
    provenance: Provenance


MONTH = "to_char(a.published_at AT TIME ZONE 'Africa/Cairo', 'YYYY-MM')"


@router.get("/news")
def news_coverage(conn: Connection) -> NewsCoverageEnvelope:
    span = conn.execute(f"SELECT min({MONTH}) AS first, max({MONTH}) AS last FROM news_articles a").fetchone()
    months: list[str] = []
    if span["first"]:
        y, m = map(int, span["first"].split("-"))
        while f"{y:04d}-{m:02d}" <= span["last"]:
            months.append(f"{y:04d}-{m:02d}")
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    at = {mo: i for i, mo in enumerate(months)}

    sources: dict[str, list[int]] = {}
    for r in conn.execute(
        f"SELECT s.name, {MONTH} AS m, count(*) n FROM news_articles a JOIN news_sources s USING (news_source_id) "
        "GROUP BY 1, 2").fetchall():
        sources.setdefault(r["name"], [0] * len(months))[at[r["m"]]] = r["n"]

    tickers = {r["company_id"]: r["ticker"] for r in conn.execute(TICKER_SQL).fetchall()}
    names = {r["company_id"]: r["name_en"] or r["name_ar"] for r in conn.execute(
        "SELECT company_id, name_en, name_ar FROM companies").fetchall()}
    companies: dict[str, list[int]] = {}
    # One count per article and company, whatever the number of link methods recorded for it.
    for r in conn.execute(
        f"SELECT ac.company_id, {MONTH} AS m, count(DISTINCT ac.article_id) n FROM article_companies ac "
        "JOIN news_articles a USING (article_id) GROUP BY 1, 2").fetchall():
        companies.setdefault(r["company_id"], [0] * len(months))[at[r["m"]]] = r["n"]

    totals = conn.execute(
        "SELECT (SELECT count(*) FROM news_articles) articles, count(DISTINCT article_id) linked, "
        "count(DISTINCT company_id) companies, count(*) links FROM article_companies").fetchone()
    methods = conn.execute(
        "SELECT nullif(match_method, '') AS method, count(*) n FROM article_companies GROUP BY 1 ORDER BY 2 DESC").fetchall()
    records = conn.execute(
        "SELECT count(*) n, count(DISTINCT article_id) a, "
        "count(*) FILTER (WHERE coalesce(cardinality(rejection_reasons), 0) > 0) r FROM news_article_provenance").fetchone()

    by_company = [CompanyMonths(companyId=c, ticker=tickers.get(c, c), name=names.get(c), counts=v, total=sum(v))
                  for c, v in companies.items()]
    by_company.sort(key=lambda c: (-c.total, c.ticker))
    return NewsCoverageEnvelope(
        provenance=Provenance(note="Real counts of every article in the database, by month in Cairo time.",
                              sources=["PostgreSQL: news_articles, article_companies, news_article_provenance"]),
        data=NewsCoverage(
            months=months,
            bySource=sorted((SourceMonths(name=k, counts=v) for k, v in sources.items()), key=lambda s: -sum(s.counts)),
            byCompany=by_company,
            links=NewsLinks(articles=totals["articles"], linkedArticles=totals["linked"], companies=totals["companies"],
                            links=totals["links"], methods=[LinkMethod(method=r["method"], links=r["n"]) for r in methods]),
            records=Records(sourceRecords=records["n"], articles=records["a"], withRejectionReasons=records["r"])))
