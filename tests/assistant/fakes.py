"""Fake data functions for Dalil tests: typed values like the real ones, chosen so each shown number is recognisable."""
from __future__ import annotations

import contextlib
import datetime as dt

from egx_mi.assistant import data as D
from egx_mi.assistant.plan import Calendar
from egx_mi.assistant.resolve import Companies

TICKERS = ["GBCO", "EGAL", "MASR", "ASCM", "SUGR", "ABUK", "PHDC", "SWDY", "HRHO", "ETEL", "SKPC", "EAST", "ISPH",
           "COMI", "PHAR"]
LAST_KNOWN = dt.date(2022, 6, 1)   # outcomes are known up to this day in the fakes


@contextlib.contextmanager
def no_db():
    yield object()


def install(monkeypatch, calendar: Calendar, companies: Companies) -> dict:
    """Replace every data function. Returns a dict where tests can switch on failures."""
    state: dict = {"missing": set()}
    periods = {k: [D.PeriodSpan("development", dt.date(2021, 10, 27), dt.date(2022, 3, 16), 99),
                   D.PeriodSpan("final_test", dt.date(2022, 4, 17), dt.date(2022, 6, 22), 42)] for k in calendar.dates}
    ref = D.Reference(calendar, companies, periods, 20, "v1")

    def guard(name: str):
        if name in state["missing"]:
            raise D.NotFound(name)

    def day(conn, model, date):
        guard("day")
        known = date <= LAST_KNOWN
        rows = tuple(D.RankRow(i + 1, t, None, None, ("red", "yellow", "green")[i // 5], 0.04321 - i * 0.001,
                               (i + 2 if i < 13 else 1 + (i - 13)) if known else None, 0.1234 if known else None)
                     for i, t in enumerate(TICKERS))
        return D.Day(model, date, rows)

    def why(conn, model, date, ticker):
        guard("why")
        groups = (D.GroupPush("usual", "Long-run volatility", -0.0295), D.GroupPush("month", "Medium-term volatility (1 month)", 0.0213))
        feats = (D.FeaturePush("vol_60", "Daily volatility, 60 sessions", "pct", "usual", -0.0311, 0.0222, 0.0188, 4),
                 D.FeaturePush("traded_value_20", "Average daily trading value, 20 sessions", "egp", "trading", 0.0201,
                               43_612_000.0, 9_100_000.0, 2))
        if model in ("sentiment", "analysis", "newsOnly"):
            feats += (D.FeaturePush("net_sentiment", "Net tone", "num", "news", 0.0042, None, 0.05, None),)
        return D.Why(model, date, ticker, TICKERS.index(ticker) + 1, 15, "yellow", -0.01245, groups, feats)

    def rank_change(conn, model, ticker, date_to, date_from):
        guard("rank_change")
        both = model in ("sentiment", "analysis")
        return D.RankChange(model, ticker, 15, date_from, date_to, 10, 8, 0.539, 0.514, -0.0246, False, 0.0, "others", 9,
                            (D.ChangePart("downside_20", "Downside volatility, 20 sessions", "price", 0.0213),
                             D.ChangePart("vol_5", "Daily volatility, 5 sessions", "price", -0.0371)),
                            -0.0158 if both else None, -0.0088 if both else None)

    def model_scores(conn, period="final_test"):
        guard("scores")
        if period == "final_test":
            return D.ModelScores(period, 42, dt.date(2022, 4, 17), dt.date(2022, 6, 22),
                                 {"price": 0.7431, "sentiment": 0.7015, "analysis": 0.7115, "newsOnly": 0.4310}, 0.5891, 0.3467)
        return D.ModelScores(period, 99, dt.date(2021, 10, 27), dt.date(2022, 3, 16),
                             {"price": 0.7191, "sentiment": 0.6997, "analysis": 0.7032, "newsOnly": 0.5963}, 0.6014, 0.3467)

    def news_help(conn):
        guard("news_help")
        return D.NewsHelp((D.NewsDifference("sentiment", -0.04159, -0.07221, -0.01058, 42),
                           D.NewsDifference("analysis", -0.03162, -0.05528, -0.01036, 42),
                           D.NewsDifference("newsOnly", -0.31208, -0.3504, -0.27042, 42)), ())

    def company(conn, ticker):
        guard("company")
        ref_ = companies.refs[ticker]
        return D.CompanyFacts(ticker, ref_.name_en, ref_.name_ar, "Banking", 23.186339, dt.date(2022, 7, 31), -0.0944, 196,
                              108, 0.4388)

    def news(conn, ticker, date_from, date_to):
        guard("news")
        items = (D.Headline(dt.date(2022, 7, 31), "Al Mal", "شهادة إيداع «التجاري الدولي» تصعد", "ووصلت إلى …",
                            "https://almalnews.com/1319523/x/"),)
        return D.NewsList(ticker, date_from, date_to, 196, items)

    def available(conn, ref_):
        guard("available")
        return D.Available(dt.date(2021, 8, 1), dt.date(2022, 7, 31), 15, 4770, 1803, dt.date(2021, 8, 1),
                           dt.date(2022, 7, 31), tuple(D.ModelDays(k, len(v), v[0], v[-1]) for k, v in calendar.dates.items()))

    for name, fn in {"reference": lambda conn: ref, "day": day, "why": why, "rank_change": rank_change,
                     "model_scores": model_scores, "news_help": news_help, "company": company, "news": news,
                     "available": available}.items():
        monkeypatch.setattr(D, name, fn)
    return state
