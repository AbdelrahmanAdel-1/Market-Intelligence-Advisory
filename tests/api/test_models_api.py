import datetime as dt
import math

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from egx_mi.api import models_api as m
from egx_mi.api import risk_ranking as api

D = dt.date


class FakeResult(list):
    def fetchone(self):
        return self[0] if self else None

    def fetchall(self):
        return list(self)


METRICS = {"development": {"first": "2021-10-27", "last": "2022-03-16", "dates": 2},
           "final_test": {"first": "2022-04-17", "last": "2022-06-22", "dates": 1}}


def _client(handler):
    app = api.create_app(dsn="unused")

    class Conn:
        def execute(self, sql, params=None):
            return FakeResult(handler(sql, params))

    app.dependency_overrides[api.connection] = lambda: Conn()
    return TestClient(app)


def test_period_of_labels_development_unseen_and_outside():
    periods = m.period_bounds(METRICS)
    assert m.period_of(D(2021, 10, 27), periods) == "development"
    assert m.period_of(D(2022, 4, 1), periods) is None
    assert m.period_of(D(2022, 6, 22), periods) == "final_test"
    assert m.period_of(D(2022, 7, 31), periods) is None


def test_shared_dates_are_the_intersection():
    a = m.ModelEntry(key="price", runLabel="a", dates=[D(2022, 1, 2), D(2022, 1, 3), D(2022, 7, 1)], periods=[])
    b = m.ModelEntry(key="sentiment", runLabel="b", dates=[D(2022, 1, 3), D(2022, 1, 2)], periods=[])
    assert m.shared_dates([a, b]) == [D(2022, 1, 2), D(2022, 1, 3)]


def test_history_keeps_one_fixed_ticker_order_and_unknown_outcomes():
    rows = [{"trade_date": D(2022, 6, 22), "ticker": "B", "rank": 1, "score": 0.9, "actual": 2},
            {"trade_date": D(2022, 6, 22), "ticker": "A", "rank": 2, "score": 0.1, "actual": 1},
            {"trade_date": D(2022, 7, 31), "ticker": "A", "rank": 1, "score": 0.5, "actual": None},
            {"trade_date": D(2022, 7, 31), "ticker": "B", "rank": 2, "score": 0.4, "actual": None}]
    h = m.build_history("price", rows, m.period_bounds(METRICS))
    assert h.tickers == ["A", "B"]
    assert [d.date for d in h.days] == [D(2022, 6, 22), D(2022, 7, 31)]
    assert h.days[0].ranks == [2, 1] and h.days[0].actual == [1, 2] and h.days[0].period == "final_test"
    assert h.days[1].actual == [None, None] and h.days[1].period is None


def test_history_refuses_a_day_that_does_not_rank_every_company():
    rows = [{"trade_date": D(2022, 6, 22), "ticker": "A", "rank": 1, "score": 0.9, "actual": None},
            {"trade_date": D(2022, 6, 23), "ticker": "B", "rank": 1, "score": 0.9, "actual": None}]
    with pytest.raises(ValueError):
        m.build_history("price", rows, [])


def test_week_starts_on_sunday():
    assert m.week_start(D(2022, 5, 12)) == D(2022, 5, 8)  # Thursday -> Sunday
    assert m.week_start(D(2022, 5, 8)) == D(2022, 5, 8)


def test_weekly_volatility_is_the_sample_spread_and_leaves_short_weeks_empty():
    week = [D(2022, 5, 8) + dt.timedelta(days=i) for i in range(5)]
    rows = [{"ticker": "A", "trade_date": d, "ret": r} for d, r in zip(week, [0.01, -0.01, 0.02, 0.0, -0.02], strict=True)]
    rows += [{"ticker": "B", "trade_date": week[0], "ret": 0.05}, {"ticker": "B", "trade_date": week[1], "ret": None}]
    out = m.weekly_volatility(rows)
    assert out.tickers == ["A", "B"]
    assert out.weeks[0].start == D(2022, 5, 8) and out.weeks[0].sessions == 5
    values = [0.01, -0.01, 0.02, 0.0, -0.02]
    mean = sum(values) / 5
    assert out.values[0][0] == pytest.approx(math.sqrt(sum((v - mean) ** 2 for v in values) / 4))
    assert out.values[0][1] is None  # one return only: no value, not zero


def test_catalogue_and_history_endpoints():
    def handler(sql, params):
        if "FROM model_runs" in sql and "LIMIT 1" in sql:
            label = params[0]
            return [{"run_id": 1 if label == api.MODEL_LABEL else 2, "metrics": METRICS, "horizon": 20}]
        if "SELECT DISTINCT trade_date" in sql:
            base = [D(2021, 10, 27), D(2022, 6, 22)]
            return [{"trade_date": d} for d in (base + [D(2022, 7, 31)] if params[0] == 1 else base)]
        if "jsonb_each" in sql:
            return [{"trade_date": D(2022, 6, 22), "ticker": "A", "rank": 1, "score": 0.2, "actual": 1}]
        return []

    client = _client(handler)
    body = client.get("/v1/models").json()["data"]
    assert [x["key"] for x in body["models"]] == ["price", "sentiment", "analysis", "newsOnly"]
    assert len(body["models"][0]["dates"]) == 3 and len(body["models"][1]["dates"]) == 2
    assert body["sharedDates"] == ["2021-10-27", "2022-06-22"]
    assert body["studyStart"] == "2021-08-01" and body["studyEnd"] == "2022-07-31"
    hist = client.get("/v1/models/newsOnly/history").json()["data"]
    assert hist["model"] == "newsOnly" and hist["days"][0]["period"] == "final_test"
    assert client.get("/v1/models/other/history").status_code == 422


def test_day_endpoint_reads_the_named_model():
    seen = {}

    def handler(sql, params):
        seen["label"] = params["label"]
        return [{"rank": i, "score": 1 - i / 100, "name_en": None, "name_ar": None,
                 "d": {"ticker": f"S{i}", "reason": "r", "evidence": "e", "daily_move_20": None, "actual_rank": None,
                       "largest_fall": None}} for i in range(1, 16)]

    body = _client(handler).get("/v1/risk-ranking/2022-05-10?model=analysis").json()
    assert seen["label"] == api.LABELS["analysis"]
    assert body["data"]["rows"][0]["score"] == pytest.approx(0.99)
