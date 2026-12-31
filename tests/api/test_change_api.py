"""Tests for /v1/models/{model}/change: the score change splits exactly into parts, for every model."""
import json
import math

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from egx_mi.api import change as ch
from egx_mi.api import risk_ranking as api

# Synthetic parts: two fits (refitted between the days), three companies, two features (one price, one news).
SYNTH = {
    "features": ["vol", "tone"],
    "fits": [
        {"intercept": 0.10, "coef": [0.5, -0.2], "trainedThrough": "2022-01-01", "trainDays": 40},
        {"intercept": 0.05, "coef": [0.7, 0.1], "trainedThrough": "2022-02-01", "trainDays": 60},
    ],
    "rows": {
        "2022-03-01": {"AAA": [0, 0.30, 1.0], "BBB": [0, 0.10, 0.0], "CCC": [0, -0.20, 0.5]},
        "2022-03-02": {"AAA": [0, 0.25, 0.8], "BBB": [0, 0.15, 0.2], "CCC": [0, -0.10, 0.4]},
        "2022-03-08": {"AAA": [1, 0.40, -1.0], "BBB": [1, 0.35, 0.5], "CCC": [1, 0.45, 0.1]},
    },
}
META = {"vol": {"id": "vol", "label": "Recent volatility", "group": "recent", "unit": "pct"},
        "tone": {"id": "tone", "label": "News tone", "group": "news", "unit": "num"}}


def _exact(part, ticker, d1, d2):
    parts, change, inputs, weights, intercept = ch.decompose(part, META, ticker, d1, d2)
    assert math.isclose(change, inputs + weights + intercept, rel_tol=0, abs_tol=1e-12)
    assert math.isclose(sum(p.total for p in parts) + intercept, change, rel_tol=0, abs_tol=1e-12)
    return parts, change, inputs, weights, intercept


def test_decompose_same_fit_has_no_weight_or_intercept_part():
    parts, change, inputs, weights, intercept = _exact(SYNTH, "AAA", "2022-03-01", "2022-03-02")
    assert weights == 0 and intercept == 0
    assert math.isclose(inputs, change, abs_tol=1e-15)
    assert {p.kind for p in parts} == {"price", "news"}


def test_decompose_refitted_splits_inputs_weights_and_intercept():
    parts, _change, _inputs, weights, intercept = _exact(SYNTH, "AAA", "2022-03-01", "2022-03-08")
    assert math.isclose(intercept, -0.05)
    vol = next(p for p in parts if p.feature == "vol")
    assert math.isclose(vol.inputPart, 0.5 * (0.40 - 0.30))
    assert math.isclose(vol.weightPart, (0.7 - 0.5) * 0.40)
    assert weights != 0


def test_split_rank_others_own_and_none():
    before = {"AAA": 3.0, "BBB": 2.0, "CCC": 1.0}
    # AAA's own score is unchanged; the others overtake it.
    r = ch.split_rank("AAA", before, {"AAA": 3.0, "BBB": 4.0, "CCC": 5.0})
    assert (r.before, r.after, r.counterfactual, r.own, r.others, r.mainly) == (1, 3, 1, 0, -2, "others")
    # CCC overtakes everyone on its own score.
    r = ch.split_rank("CCC", before, {"AAA": 3.0, "BBB": 2.0, "CCC": 9.0})
    assert (r.own, r.others, r.mainly) == (2, 0, "own")
    r = ch.split_rank("BBB", before, before)
    assert r.mainly == "none"


def test_ranks_break_ties_by_ticker():
    assert ch.ranks({"BBB": 1.0, "AAA": 1.0, "CCC": 2.0}) == {"CCC": 1, "AAA": 2, "BBB": 3}


def _client(tmp_path, monkeypatch, data):
    path = tmp_path / "score_parts.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(ch, "PARTS", path)
    ch._CACHE.clear()
    app = api.create_app(dsn="unused")

    class Result(list):
        def fetchone(self):
            return self[0] if self else None

    class Conn:
        def execute(self, sql, params=None):
            return Result([{"features": list(META.values()), "a": None, "b": None}])

    app.dependency_overrides[api.connection] = lambda: Conn()
    return TestClient(app)


def test_endpoint_defaults_and_sums_exactly(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, {"models": {"sentiment": SYNTH}})
    res = client.get("/v1/models/sentiment/change", params={"company": "aaa"})
    assert res.status_code == 200
    data = res.json()["data"]
    # Default: the latest day, and the earliest available when fewer than 5 days precede it.
    assert data["after"]["date"] == "2022-03-08" and data["before"]["date"] == "2022-03-01"
    assert data["refitted"] is True
    assert abs(data["residual"]) < 1e-12
    assert data["summary"][-1] == "These figures describe the model's arithmetic, not real-world causes."
    assert any("refitted" in s for s in data["summary"])
    assert any("price inputs add" in s for s in data["summary"])
    assert {g["kind"] for g in data["groups"]} == {"price", "news"}


def test_endpoint_explicit_dates_and_404s(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, {"models": {"sentiment": SYNTH}})
    ok = client.get("/v1/models/sentiment/change", params={"company": "BBB", "from": "2022-03-01", "to": "2022-03-02"})
    assert ok.status_code == 200 and ok.json()["data"]["refitted"] is False
    assert any("same fit" in s for s in ok.json()["data"]["summary"])
    assert client.get("/v1/models/price/change", params={"company": "AAA"}).status_code == 404
    assert client.get("/v1/models/sentiment/change", params={"company": "ZZZ"}).status_code == 404
    assert client.get("/v1/models/sentiment/change", params={"company": "AAA", "to": "2022-03-05"}).status_code == 404
    assert client.get("/v1/models/sentiment/change", params={"company": "AAA", "to": "2022-03-01"}).status_code == 404


def test_endpoint_without_parts_file_says_how_to_build(tmp_path, monkeypatch):
    monkeypatch.setattr(ch, "PARTS", tmp_path / "missing.json")
    ch._CACHE.clear()
    app = api.create_app(dsn="unused")
    app.dependency_overrides[api.connection] = lambda: None
    res = TestClient(app).get("/v1/models/price/change", params={"company": "AAA"})
    assert res.status_code == 404 and "score_parts" in res.json()["detail"]


REAL = ch.PARTS


@pytest.mark.skipif(not REAL.exists(), reason="score_parts.json not built (python -m egx_mi.models.score_parts)")
@pytest.mark.parametrize("model", ["price", "sentiment", "analysis", "newsOnly"])
def test_real_parts_sum_exactly_for_every_model(model):
    """Every company, every pair of days 5 prediction days apart (and every refit boundary): parts add up."""
    part = json.loads(REAL.read_text(encoding="utf-8"))["models"][model]
    days = sorted(part["rows"])
    worst, checked, refits = 0.0, 0, 0
    for i in range(ch.DEFAULT_GAP, len(days)):
        d1, d2 = days[i - ch.DEFAULT_GAP], days[i]
        for ticker in part["rows"][d2]:
            if ticker not in part["rows"][d1]:
                continue
            _parts, change, inputs, weights, intercept = ch.decompose(part, {}, ticker, d1, d2)
            worst = max(worst, abs(change - (inputs + weights + intercept)))
            checked += 1
            refits += part["rows"][d1][ticker][0] != part["rows"][d2][ticker][0]
    assert checked > 1000
    assert refits > 0
    assert worst < 1e-12
