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
