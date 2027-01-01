import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from egx_mi.api import risk_ranking as api


class FakeResult(list):
    def fetchone(self):
        return self[0] if self else None

    def fetchall(self):
        return list(self)


def _client(rows):
    app = api.create_app(dsn="unused")

    class Conn:
        def execute(self, *args):
            return FakeResult(rows)

    app.dependency_overrides[api.connection] = lambda: Conn()
    return TestClient(app)


def test_day_lists_companies_with_lights_and_keeps_unknowns_null():
    rows = [{"rank": i, "name_en": None, "name_ar": None,
             "d": {"ticker": f"S{i}", "reason": "r", "evidence": "e", "daily_move_20": 0.02, "actual_rank": None, "largest_fall": None}}
            for i in range(1, 16)]
    body = _client(rows).get("/v1/risk-ranking/2022-07-31").json()
    assert [r["light"] for r in body["data"]["rows"]] == ["red"] * 5 + ["yellow"] * 5 + ["green"] * 5
    assert body["data"]["rows"][0]["actualRank"] is None
    assert body["provenance"]["kind"] == "real"


def test_missing_data_and_bad_dates():
    client = _client([])
    assert client.get("/v1/risk-ranking").status_code == 404
    assert client.get("/v1/risk-ranking/2022-01-01").status_code == 404
    assert client.get("/v1/risk-ranking/not-a-date").status_code == 422


def test_unreachable_database_is_reported_as_503():
    client = TestClient(api.create_app(dsn="postgresql://x:x@127.0.0.1:1/x"))
    assert client.get("/v1/risk-ranking").status_code == 503


def test_explanation_lists_each_companys_pushes():
    explain = {"groups": [{"id": "g", "label": "G", "share": 1.0}],
               "features": [{"id": "f", "label": "F", "unit": "pct", "group": "g", "size": 0.1}]}
    rows = [{"rank": i, "score": 0.0, "from_average": 0.2, "explain": explain,
             "d": {"ticker": f"S{i}", "reason": "r", "evidence": "e", "pushes": {"f": [0.2, i, 0.04, 0.02]},
                   "notes": {"g": {"headline": "H", "evidence": "E"}}}} for i in range(1, 16)]
    data = _client(rows).get("/v1/risk-ranking/2022-06-22/explanation").json()["data"]
    assert data["companies"][0]["pushes"] == [
        {"feature": "f", "push": 0.2, "place": 1, "value": 0.04, "median": 0.02}]
    assert data["companies"][0]["notes"] == [{"group": "g", "headline": "H", "evidence": "E"}]
    assert _client([]).get("/v1/risk-ranking/2022-06-22/explanation").status_code == 404


def test_sentiment_model_explanation_reads_its_own_run_and_keeps_no_news_empty():
    seen = []
    app = api.create_app(dsn="unused")
    explain = {"groups": [{"id": "news", "label": "News tone (Laya)", "share": 1.0}],
               "features": [{"id": "net_sentiment", "label": "Net tone", "unit": "num", "group": "news", "size": 0.01}]}
    rows = [{"rank": i, "score": 0.0, "from_average": 0.0, "explain": explain,
             "d": {"ticker": f"S{i}", "reason": "r", "evidence": "e", "pushes": {"net_sentiment": [-0.001, None, None, 0.1]},
                   "notes": {"news": {"headline": "No news this session", "evidence": "E"}}}} for i in range(1, 16)]

    class Conn:
        def execute(self, sql, params=None):
            seen.append(params)
            return FakeResult(rows)

    app.dependency_overrides[api.connection] = lambda: Conn()
    body = TestClient(app).get("/v1/risk-ranking/2022-06-22/explanation", params={"model": "sentiment"}).json()
    assert seen[-1]["label"] == api.LABELS["sentiment"]
    assert body["data"]["companies"][0]["pushes"][0] == {"feature": "net_sentiment", "push": -0.001, "place": None,
                                                         "value": None, "median": 0.1}
    assert "price + sentiment" in body["provenance"]["note"]
    assert TestClient(app).get("/v1/risk-ranking/2022-06-22/explanation", params={"model": "llm"}).status_code == 422


def test_news_note_says_no_news_and_reads_the_tone():
    from egx_mi.models.sentiment_daily import news_note, plain_value, unit

    quiet = news_note({"news_intensity": 0.0, "net_sentiment": float("nan"), "negative_sentiment": float("nan"),
                       "sentiment_trend": float("nan")}, 0.002)
    assert quiet["headline"] == "No news this session" and quiet["side"] == 0
    busy = news_note({"news_intensity": 1.0986, "net_sentiment": -0.5, "negative_sentiment": 0.7,
                      "sentiment_trend": -0.2}, 0.03)
    assert busy["headline"] == "Negative news" and busy["side"] == 1 and busy["evidence"].startswith("2 articles")
    assert plain_value("net_sentiment", float("nan")) is None and plain_value("news_intensity", 1.0986) == 2.0
    assert unit("news_intensity") == "count" and unit("traded_value_20") == "egp"


def test_scorecard_scores_known_days_and_keeps_periods_in_order():
    api._SCORECARDS.clear()
    published = {"final_test": {"first": "2022-06-01", "last": "2022-06-30"},
                 "development": {"first": "2022-01-01", "last": "2022-03-16"}}
    run = [{"run_id": 99, "metrics": published}]
    perfect = [{"trade_date": __import__("datetime").date(2022, 1, 5), "rank": i, "actual": i} for i in range(1, 16)]
    unknown = [{"trade_date": __import__("datetime").date(2022, 7, 1), "rank": i, "actual": None} for i in range(1, 16)]

    class Conn:
        calls = 0

        def execute(self, sql, params=None):
            Conn.calls += 1
            return FakeResult(run if Conn.calls == 1 else perfect + unknown)

    app = api.create_app(dsn="unused")
    app.dependency_overrides[api.connection] = lambda: Conn()
    data = TestClient(app).get("/v1/risk-ranking/scorecard").json()["data"]
    assert [p["key"] for p in data["periods"]] == ["development"]
    assert len(data["daily"]) == 1
    s = data["periods"][0]["scores"]
    assert s["ndcg_3"] == pytest.approx(1.0) and s["hits_3"] == 1.0 and s["rank_ic"] == pytest.approx(1.0) and s["rank_error"] == 0.0
    assert data["periods"][0]["random"]["hits_3"] == pytest.approx(0.2)
    assert data["lowerIsBetter"] == ["rank_error"]


def test_baseline_endpoint_serves_the_comparison_and_every_interval():
    methods = [{"key": "block_20", "label": "20-day blocks (main)", "block": 20, "wrap": True},
               {"key": "block_20_no_wrap", "label": "no wrap", "block": 20, "wrap": False}]
    metric = {"baseline": 0.59, "price": 0.74, "random": 0.35, "difference": 0.15, "low": 0.10, "high": 0.21,
              "daysBetter": 0.6, "daysSame": 0.2, "daysWorse": 0.2}
    config = {"rule": "Rank by trailing volatility.", "horizon_sessions": 20,
              "bootstrap": {"samples": 5000, "seed": 0, "methods": methods, "metric": "ndcg_3"},
              "compare": {"periods": [{"key": "final_test", "label": "Unseen test", "first": "2022-04-17",
                                       "last": "2022-06-22", "dates": 42, "metrics": {"ndcg_3": metric}}]},
              "sensitivity": [{"comparison": "price_vs_baseline", "label": "Price model vs baseline",
                               "period": "final_test", "periodLabel": "Unseen test", "days": 42, "mean": 0.15,
                               "block_20": [0.10, 0.21], "block_20_no_wrap": [0.09, 0.21]}]}
    data = _client([{"config": config}]).get("/v1/baseline").json()["data"]
    assert data["periods"][0]["metrics"]["ndcg_3"]["difference"] == 0.15
    assert data["sensitivity"][0]["intervals"] == {"block_20": [0.10, 0.21], "block_20_no_wrap": [0.09, 0.21]}
    assert _client([]).get("/v1/baseline").status_code == 404
