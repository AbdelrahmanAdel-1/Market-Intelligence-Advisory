"""/v1/poc-companies: one light, real profile per POC company.

Read-only. Everything comes from what the batches already loaded: prices from
``poc_stock_prices_daily``, ranks and reasons from the two risk ranker runs, and the
Laya news tone from the news analysis batch. Names come from ``config/settings.yaml``
(the approved POC list) with the Arabic name from ``companies``. Served by the same app as
the risk ranking (``egx_mi.api.risk_ranking:create_app``).
"""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from egx_mi.api.risk_ranking import LABELS, Connection, Light, light_for
from egx_mi.config import SETTINGS

router = APIRouter(prefix="/v1/poc-companies", tags=["companies"])

NEWS_LABEL = "news_analysis_layer"
POC = SETTINGS["poc"]
START, END = dt.date.fromisoformat(POC["start"]), dt.date.fromisoformat(POC["end"])
LATEST_ARTICLES = 8
# Scraper leftovers in some headlines: object-replacement and replacement characters, zero-width marks.
JUNK = re.compile("[\ufffc\ufffd\u200b-\u200d\ufeff]+")

# English names of the 15 approved POC companies (config/settings.yaml, poc.companies) and the
# industry each one works in (public company information, not produced by this project).
PROFILE: dict[str, tuple[str, str]] = {
    "ABUK": ("Abu Qir Fertilizers", "Fertilizers"),
    "ASCM": ("ASCOM for Mining", "Mining"),
    "COMI": ("Commercial International Bank", "Banking"),
    "EAST": ("Eastern Company", "Tobacco"),
    "EGAL": ("Egypt Aluminium", "Aluminium"),
    "ETEL": ("Telecom Egypt", "Telecommunications"),
    "GBCO": ("GB Auto", "Automotive"),
    "HRHO": ("EFG Hermes", "Investment banking"),
    "ISPH": ("Ibn Sina Pharma", "Pharmaceutical distribution"),
    "MASR": ("Madinet Masr", "Real estate"),
    "PHAR": ("EIPICO", "Pharmaceuticals"),
    "PHDC": ("Palm Hills Developments", "Real estate"),
    "SKPC": ("Sidi Kerir Petrochemicals", "Petrochemicals"),
    "SUGR": ("Delta Sugar", "Food (sugar)"),
    "SWDY": ("Elsewedy Electric", "Electrical equipment"),
}
TICKERS: dict[str, str] = POC["companies"]


class Provenance(BaseModel):
    kind: str = "real"
    note: str = ("Real data for the 15 companies in this prototype, 1 Aug 2021 to 31 Jul 2022: EGX prices, the price "
                 "model's daily ranks and reasons, and news tone. Industry is public company information.")
    sources: list[str] = ["PostgreSQL: poc_stock_prices_daily, model_runs, predictions", "Laya output"]


class Company(BaseModel):
    ticker: str
    companyId: str
    isin: str
    nameEn: str
    nameAr: str | None
    industry: str
    lastDate: dt.date | None
    lastClose: float | None
    yearChange: float | None
    dailyMove20: float | None
    riskRank: int | None
    light: Light | None
    riskDate: dt.date | None
    articles: int
    negativeShare: float | None
    spark: list[float]


class PricePoint(BaseModel):
    date: dt.date
    close: float
    adjClose: float


class RankPoint(BaseModel):
    date: dt.date
    price: int | None
    sentiment: int | None
    actual: int | None


class Note(BaseModel):
    group: str
    headline: str
    evidence: str


class Risk(BaseModel):
    asOf: dt.date
    rank: int
    light: Light
    companies: int
    reason: str
    evidence: str
    notes: list[Note]
    history: list[RankPoint]


class Month(BaseModel):
    month: str
    positive: int
    neutral: int
    negative: int


class Article(BaseModel):
    id: str
    date: dt.date
    source: str
    title: str
    url: str
    tone: str


class News(BaseModel):
    articles: int
    newsDays: int
    negativeShare: float | None
    months: list[Month]
    latest: list[Article]


class Detail(BaseModel):
    company: Company
    prices: list[PricePoint]
    risk: Risk | None
    news: News


class ListEnvelope(BaseModel):
    data: list[Company]
    provenance: Provenance


class DetailEnvelope(BaseModel):
    data: Detail
    provenance: Provenance


def _months() -> list[str]:
    out, y, m = [], START.year, START.month
    while (y, m) <= (END.year, END.month):
        out.append(f"{y}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _companies(conn, ticker: str | None = None) -> list[Company]:
    tickers = [ticker] if ticker else list(TICKERS)
    ids = [TICKERS[t] for t in tickers]
    names = {r["company_id"]: r for r in conn.execute(
        "SELECT company_id, isin, name_ar FROM companies WHERE company_id = ANY(%s)", (ids,)).fetchall()}
    prices: dict[str, list[dict]] = {i: [] for i in ids}
    for r in conn.execute(
            "SELECT company_id, trade_date, close, adjusted_close FROM poc_stock_prices_daily "
            "WHERE company_id = ANY(%s) AND trade_date BETWEEN %s AND %s AND is_usable "
            "AND close IS NOT NULL AND adjusted_close IS NOT NULL ORDER BY trade_date",
            (ids, START, END)).fetchall():
        prices[r["company_id"]].append(r)
    latest = conn.execute(
        """
        WITH run AS (SELECT run_id, config->'days' AS days FROM model_runs WHERE model_label = %(label)s
                     ORDER BY run_id DESC LIMIT 1),
             last AS (SELECT max(trade_date) AS d FROM predictions JOIN run USING (run_id))
        SELECT p.company_id, p.rank, last.d, run.days->(last.d::text)->p.company_id->'daily_move_20' AS move,
               (SELECT count(*) FROM predictions q WHERE q.run_id = run.run_id AND q.trade_date = last.d) AS n
        FROM run JOIN predictions p USING (run_id) JOIN last ON p.trade_date = last.d
        WHERE p.company_id = ANY(%(ids)s)
        """, {"label": LABELS["price"], "ids": ids}).fetchall()
    risk = {r["company_id"]: r for r in latest}
    news = conn.execute("SELECT config->'companies' AS c FROM model_runs WHERE model_label = %s "
                        "ORDER BY run_id DESC LIMIT 1", (NEWS_LABEL,)).fetchone()
    coverage = {c["ticker"]: c for c in (news["c"] if news else [])}
    out = []
    for t, i in zip(tickers, ids, strict=True):
        p, r, n = prices[i], risk.get(i), coverage.get(t, {})
        weekly = [float(x["adjusted_close"]) for k, x in enumerate(p) if k % 5 == 0 or k == len(p) - 1]
        out.append(Company(
            ticker=t, companyId=i, isin=names.get(i, {}).get("isin") or i.removeprefix("EGXCO_"),
            nameEn=PROFILE[t][0], nameAr=names.get(i, {}).get("name_ar"), industry=PROFILE[t][1],
            lastDate=p[-1]["trade_date"] if p else None, lastClose=float(p[-1]["close"]) if p else None,
            yearChange=float(p[-1]["adjusted_close"] / p[0]["adjusted_close"] - 1) if len(p) > 1 else None,
            dailyMove20=r["move"] if r else None, riskRank=r["rank"] if r else None,
            light=light_for(r["rank"], r["n"]) if r else None, riskDate=r["d"] if r else None,
            articles=n.get("articles", 0), negativeShare=n.get("negativeShare"), spark=weekly))
    return out


def _risk(conn, company_id: str) -> Risk | None:
    runs = {key: conn.execute("SELECT run_id FROM model_runs WHERE model_label = %s ORDER BY run_id DESC LIMIT 1",
                              (label,)).fetchone() for key, label in LABELS.items()}
    if runs["price"] is None:
        return None
    ranks: dict[dt.date, dict[str, int | None]] = {}
    for key, run in runs.items():
        if run is None:
            continue
        for r in conn.execute("SELECT trade_date, rank FROM predictions WHERE run_id = %s AND company_id = %s",
                              (run["run_id"], company_id)).fetchall():
            ranks.setdefault(r["trade_date"], {})[key] = r["rank"]
    if not ranks:
        return None
    last = max(d for d, v in ranks.items() if "price" in v)
    day = conn.execute(
        "SELECT config->'days'->%(d)s->%(c)s AS d, config->'explain'->'groups' AS g, "
        "(SELECT count(*) FROM predictions WHERE run_id = %(r)s AND trade_date = %(day)s) AS n "
        "FROM model_runs WHERE run_id = %(r)s",
        {"d": last.isoformat(), "c": company_id, "r": runs["price"]["run_id"], "day": last}).fetchone()
    d = day["d"]
    actual = {r["k"]: r["a"] for r in conn.execute(
        "SELECT key::date AS k, (value->%s->>'actual_rank')::int AS a "
        "FROM model_runs, jsonb_each(config->'days') WHERE run_id = %s",
        (company_id, runs["price"]["run_id"])).fetchall()}
    labels = {g["id"]: g["label"] for g in day["g"] or []}
    order = list(labels)
    notes = [Note(group=labels.get(g, g), headline=n["headline"], evidence=n["evidence"])
             for g, n in sorted((d.get("notes") or {}).items(),
                                key=lambda kv: order.index(kv[0]) if kv[0] in order else len(order))]
    return Risk(asOf=last, rank=ranks[last]["price"], light=light_for(ranks[last]["price"], day["n"]),
                companies=day["n"], reason=d["reason"], evidence=d["evidence"], notes=notes,
                history=[RankPoint(date=k, price=v.get("price"), sentiment=v.get("sentiment"), actual=actual.get(k))
                         for k, v in sorted(ranks.items())])


def _news(conn, ticker: str) -> News:
    row = conn.execute("SELECT config->'details'->%s->'articles' AS a FROM model_runs WHERE model_label = %s "
                       "ORDER BY run_id DESC LIMIT 1", (ticker, NEWS_LABEL)).fetchone()
    articles = sorted(row["a"] or [], key=lambda a: (a["date"], a["id"]), reverse=True) if row else []
    counts: dict[str, Counter] = {m: Counter() for m in _months()}
    for a in articles:
        if a["date"][:7] in counts:
            counts[a["date"][:7]][a["laya"]["label"]] += 1
    negative = sum(1 for a in articles if a["laya"]["label"] == "negative")
    return News(
        articles=len(articles), newsDays=len({a["date"] for a in articles}),
        negativeShare=negative / len(articles) if articles else None,
        months=[Month(month=m, positive=c["positive"], neutral=c["neutral"], negative=c["negative"])
                for m, c in counts.items()],
        latest=[Article(id=a["id"], date=a["date"], source=a["source"], title=JUNK.sub("", a["title"]).strip(), url=a["url"],
                        tone=a["laya"]["label"]) for a in articles[:LATEST_ARTICLES]])


class DailyCompany(BaseModel):
    ticker: str
    nameEn: str
    nameAr: str | None
    industry: str
    rank: list[int | None]
    net: list[float | None]
    articles: list[int]
    close: list[float | None]


class Daily(BaseModel):
    dates: list[dt.date]
    companies: list[DailyCompany]


class DailyEnvelope(BaseModel):
    data: Daily
    provenance: Provenance


@router.get("/daily")
def daily(conn: Connection) -> DailyEnvelope:
    """Per ranked session and company: price-model rank, Laya net tone (null = no news), articles, adjusted close."""
    run = conn.execute("SELECT run_id FROM model_runs WHERE model_label = %s ORDER BY run_id DESC LIMIT 1",
                       (LABELS["price"],)).fetchone()
    if run is None:
        raise HTTPException(status_code=404, detail="No risk ranking is loaded.")
    ids = {i: t for t, i in TICKERS.items()}
    ranks: dict[str, dict[dt.date, int]] = {t: {} for t in TICKERS}
    for r in conn.execute("SELECT company_id, trade_date, rank FROM predictions WHERE run_id = %s",
                          (run["run_id"],)).fetchall():
        if r["company_id"] in ids:
            ranks[ids[r["company_id"]]][r["trade_date"]] = r["rank"]
    dates = sorted({d for v in ranks.values() for d in v})
    closes: dict[str, dict[dt.date, float]] = {t: {} for t in TICKERS}
    for r in conn.execute(
            "SELECT company_id, trade_date, adjusted_close FROM poc_stock_prices_daily WHERE company_id = ANY(%s) "
            "AND trade_date = ANY(%s) AND is_usable AND adjusted_close IS NOT NULL", (list(ids), dates)).fetchall():
        closes[ids[r["company_id"]]][r["trade_date"]] = float(r["adjusted_close"])
    row = conn.execute("SELECT config->'details' AS d FROM model_runs WHERE model_label = %s "
                       "ORDER BY run_id DESC LIMIT 1", (NEWS_LABEL,)).fetchone()
    details = (row["d"] if row else None) or {}
    names = {r["company_id"]: r["name_ar"] for r in conn.execute(
        "SELECT company_id, name_ar FROM companies WHERE company_id = ANY(%s)", (list(ids),)).fetchall()}
    out = []
    for t, i in TICKERS.items():
        news = {dt.date.fromisoformat(d["date"]): d for d in (details.get(t) or {}).get("days", [])}
        out.append(DailyCompany(
            ticker=t, nameEn=PROFILE[t][0], nameAr=names.get(i), industry=PROFILE[t][1],
            rank=[ranks[t].get(d) for d in dates],
            net=[news[d]["netSentiment"] if d in news and news[d]["articles"] else None for d in dates],
            articles=[news[d]["articles"] if d in news else 0 for d in dates],
            close=[closes[t].get(d) for d in dates]))
    return DailyEnvelope(provenance=Provenance(), data=Daily(dates=dates, companies=out))


@router.get("")
def companies(conn: Connection) -> ListEnvelope:
    return ListEnvelope(provenance=Provenance(), data=_companies(conn))


@router.get("/{ticker}")
def company(ticker: str, conn: Connection) -> DetailEnvelope:
    t = ticker.upper()
    if t not in TICKERS:
        raise HTTPException(status_code=404, detail=f"{ticker} is not one of the 15 POC companies.")
    company_id = TICKERS[t]
    prices = conn.execute(
        "SELECT trade_date, close, adjusted_close FROM poc_stock_prices_daily WHERE company_id = %s "
        "AND trade_date BETWEEN %s AND %s AND is_usable AND close IS NOT NULL AND adjusted_close IS NOT NULL "
        "ORDER BY trade_date", (company_id, START, END)).fetchall()
    return DetailEnvelope(provenance=Provenance(), data=Detail(
        company=_companies(conn, t)[0],
        prices=[PricePoint(date=p["trade_date"], close=float(p["close"]), adjClose=float(p["adjusted_close"]))
                for p in prices],
        risk=_risk(conn, company_id), news=_news(conn, t)))

