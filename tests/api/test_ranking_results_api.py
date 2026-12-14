import json
import math

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from egx_mi.api.main import create_app
from egx_mi.evaluation import load_ranking_results as lrr


@pytest.fixture
def loaded(ranking_stage, pg_dsn):
    """Development and lockbox stages loaded into a throwaway schema."""
    import psycopg

    development = ranking_stage(with_dates=False, constant_first_date=True)
    lockbox = ranking_stage("lockbox", with_dates=True)
    with psycopg.connect(pg_dsn) as conn:
        lrr.load(lrr.read_stage(development), conn)
        lrr.load(lrr.read_stage(lockbox, allow_lockbox=True), conn)
    return {"dsn": pg_dsn, "development": development, "lockbox": lockbox}


def _client(loaded, include_lockbox=False):
    return TestClient(create_app(dsn=loaded["dsn"], include_lockbox=include_lockbox))


def _close(a, b):
    return (a is None and b is None) or (a is not None and b is not None and math.isclose(a, b, rel_tol=1e-12))


def test_results_list_development_only_by_default(loaded):
    body = _client(loaded).get("/v1/ranking-results").json()
    assert body["provenance"]["kind"] == "real"
    assert "R1-R4 were examined" in body["provenance"]["note"] and "lockbox" not in body["provenance"]["note"]
    stages = body["data"]["stages"]
    assert [stage["stage"] for stage in stages] == ["development"]
    development = stages[0]
    assert [r["round"] for r in development["rounds"]] == [1, 2, 3, 4]
    first = development["rounds"][0]
    assert first["label"] == "R1" and first["nDates"] == 3 and first["nObservations"] == 45
    assert first["modelIterations"] == 4 and first["firstDate"] < first["lastDate"]
    assert set(first["rankIc"]) == {"mean", "std", "tStat", "positiveShare", "definedDates", "undefinedDates", "ir"}
    assert first["ic"]["undefinedDates"] == 1  # the constant-score day is counted, not dropped
    assert development["note"] == "Synthetic development stage."


def test_mean_row_is_served_as_written(loaded):
    summary = json.loads((loaded["development"] / "summary.json").read_text(encoding="utf-8"))
    written = next(row for row in summary["rounds"] if row["round"] == "mean_R1_R4")
    mean = _client(loaded).get("/v1/ranking-results").json()["data"]["stages"][0]["mean"]
    assert mean["isMean"] and mean["round"] is None and mean["label"] == "Mean R1-R4"
    assert _close(mean["ndcgAt3"], written["ndcg_at_3"]) and _close(mean["ndcgAt10"], written["ndcg_at_10"])
    assert _close(mean["rankIc"]["mean"], written["rank_ic_mean"])
    assert _close(mean["spreadTarget"]["positiveShare"], written["spread_target_positive_share"])
    # Average counts and t-statistics mean nothing; they stay blank, as in report.md.
    assert mean["nDates"] is None and mean["modelIterations"] is None and mean["rankIc"]["tStat"] is None
    # report.md never shows an average of per-round standard deviations either.
    assert all(mean[name]["std"] is None for name in ("ic", "rankIc", "spreadTarget", "spreadReturn"))


def test_round_rows_match_round_reports(loaded):
    report = json.loads((loaded["development"] / "round_3" / "round_report.json").read_text(encoding="utf-8"))
    row = _client(loaded).get("/v1/ranking-results").json()["data"]["stages"][0]["rounds"][2]
    assert _close(row["ndcgAt3"], report["ndcg_at_3"]) and _close(row["ic"]["mean"], report["ic_mean"])
    assert _close(row["spreadReturnTieAware"]["mean"], report["spread_return_tie_aware_mean"])
    assert row["top3BoundaryTieDates"] == report["top3_boundary_tie_dates"]


def test_round_detail_has_daily_metrics_and_dates(loaded):
    body = _client(loaded).get("/v1/ranking-results/development/rounds/1").json()
    data = body["data"]
    assert data["stage"] == "development" and data["round"] == 1
    assert len(data["daily"]) == 3 and data["dates"] == [d["date"] for d in data["daily"]]
    first = data["daily"][0]
    assert first["ic"] is None and first["rankIc"] is None  # undefined, not 0
    assert first["nDistinctScores"] == 1 and first["top3BoundaryTie"] is True
    assert "R1-R4 were examined" in body["provenance"]["note"]


def test_ranked_list_has_fifteen_ordered_rows_with_identifiers(loaded):
    client = _client(loaded)
    date = client.get("/v1/ranking-results/development/rounds/2").json()["data"]["dates"][1]
    data = client.get(f"/v1/ranking-results/development/rounds/2/ranked-lists/{date}").json()["data"]
    rows = data["rows"]
    assert [row["rank"] for row in rows] == list(range(1, 16))
    scores = [row["score"] for row in rows]
    assert scores == sorted(scores, reverse=True)
    assert all(row["companyId"].startswith("EGXCO_T") and row["instrument"].startswith("T") for row in rows)
    assert rows[0]["nameEn"].startswith("Company ") and rows[0]["nameAr"] is None
    assert [row["isTop3"] for row in rows] == [True] * 3 + [False] * 12
    assert [row["isBottom3"] for row in rows] == [False] * 12 + [True] * 3
    assert rows[0]["targetEntryDate"] is None and rows[0]["targetExitDate"] is None
    assert set(rows[0]) >= {"relevanceGrade", "riskAdjustedReturn", "forwardReturn5d", "scoreTieSize"}


def test_lockbox_is_hidden_unless_enabled(loaded):
    hidden = _client(loaded)
    assert hidden.get("/v1/ranking-results/lockbox/rounds/5").status_code == 404
    assert hidden.get("/v1/ranking-results/lockbox/rounds/5/ranked-lists/2022-06-01").status_code == 404

    shown = _client(loaded, include_lockbox=True)
    listed = shown.get("/v1/ranking-results").json()
    assert "never used for tuning" in listed["provenance"]["note"]
    stages = listed["data"]["stages"]
    assert [stage["stage"] for stage in stages] == ["development", "lockbox"]
    lockbox = stages[1]
    assert [r["round"] for r in lockbox["rounds"]] == [5, 6] and lockbox["mean"] is None
    detail = shown.get("/v1/ranking-results/lockbox/rounds/5")
    assert detail.status_code == 200 and "never used for tuning" in detail.json()["provenance"]["note"]
    date = detail.json()["data"]["dates"][0]
    rows = shown.get(f"/v1/ranking-results/lockbox/rounds/5/ranked-lists/{date}").json()["data"]["rows"]
    assert rows[0]["targetEntryDate"] is not None


@pytest.mark.parametrize("path", [
    "/v1/ranking-results/validation/rounds/1",
    "/v1/ranking-results/development/rounds/5",
    "/v1/ranking-results/development/rounds/1/ranked-lists/2030-01-01",
])
def test_unknown_stage_round_or_date_is_404(loaded, path):
    assert _client(loaded).get(path).status_code == 404


def test_requests_run_read_only(loaded):
    import psycopg
    from fastapi import Request

    from egx_mi.api import ranking_results

    app = create_app(dsn=loaded["dsn"])
    scope = {"type": "http", "app": app}
    connection = ranking_results.connection(Request(scope))
    conn = next(connection)
    try:
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute("DELETE FROM model_runs")
    finally:
        connection.close()


def test_unreachable_database_is_503():
    client = TestClient(create_app(dsn="postgresql://nobody:nothing@127.0.0.1:1/none"))
    assert client.get("/v1/ranking-results").status_code == 503
    assert client.get("/health").status_code == 503


def test_connections_never_wait_without_a_timeout(monkeypatch):
    import psycopg

    from egx_mi.api import ranking_results

    timeouts = []

    def refuse(dsn, **kwargs):
        timeouts.append(kwargs.get("connect_timeout"))
        raise psycopg.OperationalError("unreachable")

    monkeypatch.setattr(psycopg, "connect", refuse)
    client = TestClient(create_app(dsn="postgresql://nobody@unreachable.invalid/none"))
    assert client.get("/v1/ranking-results").status_code == 503
    assert client.get("/health").status_code == 503
    assert timeouts == [ranking_results.CONNECT_TIMEOUT_SECONDS] * 2


def test_importing_the_app_module_needs_no_database():
    import importlib

    from egx_mi.api import main

    importlib.reload(main)
    assert callable(main.create_app)
