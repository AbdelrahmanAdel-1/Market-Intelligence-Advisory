import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from egx_mi.api import companies
from egx_mi.api import risk_ranking as api


class FakeResult(list):
    def fetchone(self):
        return self[0] if self else None

    def fetchall(self):
        return list(self)


class Conn:
    """Answers each query by a word in its SQL, so one fake serves the whole request."""

    def __init__(self, answers):
        self.answers = answers

    def execute(self, sql, *args):
        for word, rows in self.answers.items():
            if word in sql:
                return FakeResult(rows)
        return FakeResult([])


def _client(answers):
    app = api.create_app(dsn="unused")
    app.dependency_overrides[api.connection] = lambda: Conn(answers)
    return TestClient(app)


def test_list_has_the_15_poc_companies_with_real_names_and_missing_values_null():
    body = _client({}).get("/v1/poc-companies").json()
    rows = body["data"]
    assert [r["ticker"] for r in rows] == list(companies.TICKERS)
    assert {r["nameEn"] for r in rows} >= {"Commercial International Bank", "Telecom Egypt"}
    comi = next(r for r in rows if r["ticker"] == "COMI")
    assert comi["isin"] == "EGS60121C018"
    # No prices, ranks or news loaded: unknown, never zero or neutral.
    assert comi["lastClose"] is None and comi["yearChange"] is None and comi["riskRank"] is None
    assert comi["negativeShare"] is None and comi["spark"] == []
    assert body["provenance"]["kind"] == "real"


def test_detail_counts_tone_by_month_and_keeps_no_news_months_empty():
    articles = [
        {"id": "1", "date": "2021-08-03", "source": "Al Mal", "title": "a", "url": "u1", "laya": {"label": "negative"}},
        {"id": "2", "date": "2021-08-04", "source": "Al Mal", "title": "b", "url": "u2", "laya": {"label": "positive"}},
        {"id": "3", "date": "2022-07-31", "source": "Al Mal", "title": "c", "url": "u3", "laya": {"label": "negative"}},
    ]
    body = _client({"'articles'": [{"a": articles}]}).get("/v1/poc-companies/comi").json()["data"]
    news = body["news"]
    assert news["articles"] == 3 and news["newsDays"] == 3
    assert news["negativeShare"] == pytest.approx(2 / 3)
    months = {m["month"]: m for m in news["months"]}
    assert len(months) == 12
    assert months["2021-08"] == {"month": "2021-08", "positive": 1, "neutral": 0, "negative": 1}
    assert months["2021-12"] == {"month": "2021-12", "positive": 0, "neutral": 0, "negative": 0}
    assert [a["id"] for a in news["latest"]] == ["3", "2", "1"]
    assert body["risk"] is None and body["prices"] == []


def test_unknown_ticker_is_404():
    assert _client({}).get("/v1/poc-companies/XXXX").status_code == 404


def test_daily_aligns_ranks_news_and_prices_and_keeps_no_news_null():
    import datetime as dt
    d1, d2 = dt.date(2022, 7, 28), dt.date(2022, 7, 31)
    comi = companies.TICKERS["COMI"]
    answers = {
        "FROM predictions": [{"company_id": comi, "trade_date": d1, "rank": 3}, {"company_id": comi, "trade_date": d2, "rank": 9}],
        "adjusted_close": [{"company_id": comi, "trade_date": d2, "adjusted_close": 21.0}],
        "'details'": [{"d": {"COMI": {"days": [{"date": "2022-07-31", "articles": 2, "netSentiment": -0.4}]}}}],
        "SELECT run_id": [{"run_id": 5}],
    }
    body = _client(answers).get("/v1/poc-companies/daily").json()["data"]
    assert body["dates"] == ["2022-07-28", "2022-07-31"]
    row = next(c for c in body["companies"] if c["ticker"] == "COMI")
    assert row["rank"] == [3, 9]
    assert row["net"] == [None, -0.4]  # no news on the first day: null, not 0
    assert row["articles"] == [0, 2]
    assert row["close"] == [None, 21.0]
    other = next(c for c in body["companies"] if c["ticker"] == "ETEL")
    assert other["rank"] == [None, None]
