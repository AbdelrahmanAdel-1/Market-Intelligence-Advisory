import json
import shutil

import pandas as pd
import pytest

from egx_mi.evaluation import load_ranking_results as lrr
from egx_mi.evaluation.load_ranking_results import RankingResultsError, read_stage


def _edit_csv(path, change):
    frame = pd.read_csv(path)
    change(frame).to_csv(path, index=False, lineterminator="\n")


def _edit_json(path, change):
    record = json.loads(path.read_text(encoding="utf-8"))
    change(record)
    path.write_text(json.dumps(record), encoding="utf-8")


# ── parsing (no database) ────────────────────────────────────────────────────

@pytest.mark.parametrize("with_dates", [False, True])
def test_reads_development_stage_with_or_without_target_dates(ranking_stage, with_dates):
    data = read_stage(ranking_stage(with_dates=with_dates))
    assert data.stage == "development"
    assert [r.round_number for r in data.rounds] == [1, 2, 3, 4]
    for r in data.rounds:
        assert len(r.ranked) == 45 and r.ranked.groupby("trade_date").size().eq(15).all()
        assert ("target_entry_date" in r.ranked.columns) is with_dates
        assert list(r.daily.columns) == lrr.DAILY_COLUMNS
    assert len({r.source_sha256 for r in data.rounds}) == 4


def test_undefined_ic_is_kept_as_missing(ranking_stage):
    data = read_stage(ranking_stage(constant_first_date=True))
    first = data.rounds[0].daily.iloc[0]
    assert pd.isna(first["ic"]) and pd.isna(first["rank_ic"])
    assert first["n_distinct_scores"] == 1


def test_identical_files_give_identical_hashes(ranking_stage):
    assert read_stage(ranking_stage()).source_sha256 == read_stage(ranking_stage()).source_sha256


def _drop_column(frame):
    return frame.drop(columns=["score_tie_size"])


def _extra_column(frame):
    return frame.assign(leaked_feature=1.0)


def _drop_row(frame):
    return frame.iloc[1:]


def _rank_gap(frame):
    frame.loc[0, "rank"] = 99
    return frame


def _wrong_top_flag(frame):
    frame.loc[frame["rank"] == 4, "is_top3"] = True
    return frame


def _only_entry_date(frame):
    return frame.assign(target_entry_date="2022-01-04")


def _blank_round(frame):
    frame["round"] = frame["round"].astype(float)
    frame.loc[0, "round"] = float("nan")
    return frame


def _bad_date(frame):
    frame.loc[0, "trade_date"] = "2022-13-45"
    return frame


def _fractional_grade(frame):
    frame["relevance_grade"] = frame["relevance_grade"].astype(float)
    frame.loc[0, "relevance_grade"] = 2.5
    return frame


def _infinite_score(frame):
    frame["predicted_score"] = frame["predicted_score"].astype(object)
    frame.loc[0, "predicted_score"] = "inf"
    return frame


def _nan_text_return(frame):
    frame["forward_return_5d"] = frame["forward_return_5d"].astype(object)
    frame.loc[0, "forward_return_5d"] = "nan"
    return frame


def _zero_tie_size(frame):
    frame.loc[0, "score_tie_size"] = 0
    return frame


def _date_in_the_lockbox_window(frame):
    first = frame["trade_date"].min()
    frame.loc[frame["trade_date"] == first, "trade_date"] = "2022-06-01"
    return frame


@pytest.mark.parametrize("change, message", [
    (_drop_column, "columns differ"),
    (_extra_column, "columns differ"),
    (_drop_row, "ranks must be exactly"),
    (_rank_gap, "ranks must be exactly"),
    (_wrong_top_flag, "top/bottom-3 flags"),
    (_only_entry_date, "has only"),
    (_blank_round, "empty required values"),
    (_bad_date, "malformed value"),
    (_fractional_grade, "malformed value"),
    (_infinite_score, "non-finite"),
    (_nan_text_return, "non-finite"),
    (_zero_tie_size, "score_tie_size outside"),
    (_date_in_the_lockbox_window, "outside its development window"),
])
def test_rejects_ranked_lists_that_do_not_match_the_report(ranking_stage, change, message):
    stage_dir = ranking_stage()
    _edit_csv(stage_dir / "round_2" / "ranked_lists.csv", change)
    with pytest.raises(RankingResultsError, match=message):
        read_stage(stage_dir)


def test_rejects_daily_metrics_for_other_dates(ranking_stage):
    stage_dir = ranking_stage()
    _edit_csv(stage_dir / "round_1" / "daily_metrics.csv", lambda f: f.assign(trade_date="2030-01-01"))
    with pytest.raises(RankingResultsError, match="dates differ"):
        read_stage(stage_dir)


def test_rejects_daily_metrics_with_another_layout(ranking_stage):
    stage_dir = ranking_stage()
    _edit_csv(stage_dir / "round_1" / "daily_metrics.csv", lambda f: f.drop(columns=["stage"]))
    with pytest.raises(RankingResultsError, match="columns differ"):
        read_stage(stage_dir)


def test_rejects_missing_round(ranking_stage):
    stage_dir = ranking_stage()
    shutil.rmtree(stage_dir / "round_3")
    with pytest.raises(RankingResultsError, match=r"needs rounds \[1, 2, 3, 4\]"):
        read_stage(stage_dir)


def test_rejects_round_from_another_stage(ranking_stage):
    stage_dir = ranking_stage()
    shutil.copytree(stage_dir / "round_4", stage_dir / "round_5")
    with pytest.raises(RankingResultsError, match="needs rounds"):
        read_stage(stage_dir)


def test_rejects_other_report_version(ranking_stage):
    stage_dir = ranking_stage()
    _edit_json(stage_dir / "round_2" / "round_report.json", lambda r: r.update(report_version="ranking-report-v0"))
    with pytest.raises(RankingResultsError, match="report_version"):
        read_stage(stage_dir)


@pytest.mark.parametrize("name", ["summary.json", "reproducibility.json"])
@pytest.mark.parametrize("text, message", [("{not json", "not valid JSON"), ("[1, 2]", "JSON object")])
def test_rejects_unreadable_report_records(ranking_stage, name, text, message):
    stage_dir = ranking_stage()
    (stage_dir / name).write_text(text, encoding="utf-8")
    with pytest.raises(RankingResultsError, match=message):
        read_stage(stage_dir)


def test_rejects_summary_without_round_objects(ranking_stage):
    stage_dir = ranking_stage()
    _edit_json(stage_dir / "summary.json", lambda r: r.update(rounds=[1, 2]))
    with pytest.raises(RankingResultsError, match="list of round objects"):
        read_stage(stage_dir)


def test_rejects_counts_that_differ_from_the_files(ranking_stage):
    stage_dir = ranking_stage()
    _edit_json(stage_dir / "round_2" / "round_report.json", lambda r: r.update(n_dates=99))
    with pytest.raises(RankingResultsError, match="counts differ"):
        read_stage(stage_dir)


def test_rejects_directory_named_for_the_other_stage(ranking_stage, tmp_path):
    stage_dir = ranking_stage()
    moved = stage_dir.rename(stage_dir.parent / "lockbox")
    with pytest.raises(RankingResultsError, match="holds a 'development' report"):
        read_stage(moved)


def test_lockbox_needs_explicit_permission(ranking_stage):
    stage_dir = ranking_stage("lockbox")
    with pytest.raises(RankingResultsError, match="--allow-lockbox"):
        read_stage(stage_dir)
    data = read_stage(stage_dir, allow_lockbox=True)
    assert [r.round_number for r in data.rounds] == [5, 6]


def test_command_line_refuses_lockbox_without_the_flag(ranking_stage, monkeypatch, capsys):
    stage_dir = ranking_stage("lockbox")
    monkeypatch.setattr("sys.argv", ["load_ranking_results", str(stage_dir), "--dsn", "host=unused"])
    with pytest.raises(SystemExit) as exit_info:
        lrr.main()
    assert exit_info.value.code == 2
    assert "--allow-lockbox" in capsys.readouterr().err


def test_lockbox_needs_the_approved_report_record(ranking_stage):
    stage_dir = ranking_stage("lockbox")
    _edit_json(stage_dir / "reproducibility.json", lambda r: r.pop("manifest_sha256"))
    with pytest.raises(RankingResultsError, match="manifest_sha256"):
        read_stage(stage_dir, allow_lockbox=True)


# ── database (needs EGX_TEST_PG_DSN) ─────────────────────────────────────────

def _count(conn, table):
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_load_writes_every_row_once(ranking_stage, pg_dsn, stored_exactly):
    import psycopg

    stage_dir = ranking_stage(with_dates=True, constant_first_date=True)
    data = read_stage(stage_dir)
    with psycopg.connect(pg_dsn) as conn:
        result = lrr.load(data, conn)
        assert result.status == "loaded" and sorted(result.run_ids) == [1, 2, 3, 4]
        assert _count(conn, "model_runs") == 4
        assert _count(conn, "predictions") == 4 * 45
        assert _count(conn, "prediction_outcomes") == 4 * 45
        assert _count(conn, "ranking_daily_metrics") == 4 * 3
        assert _count(conn, "ranking_evaluation_stages") == 1
        stored = conn.execute(
            "SELECT p.score, p.rank, o.relevance_grade, o.target_exit_date FROM predictions p "
            "JOIN prediction_outcomes o USING (run_id, company_id, trade_date) "
            "WHERE p.run_id = %s ORDER BY p.trade_date, p.rank LIMIT 1", (result.run_ids[2],)).fetchone()
        first = data.rounds[1].ranked.iloc[0]
        assert stored[0] == first["predicted_score"] and stored[1] == first["rank"]
        assert stored[2] == first["relevance_grade"] and stored[3] == first["target_exit_date"].date()
        undefined = conn.execute("SELECT count(*) FROM ranking_daily_metrics WHERE ic IS NULL").fetchone()[0]
        assert undefined == 4
        stored_exactly(conn, stage_dir, result.run_ids)
        labels = {row[0] for row in conn.execute("SELECT model_label FROM model_runs")}
        assert labels == {"A_quant_only_evaluation"}


def test_reloading_identical_files_changes_nothing(ranking_stage, pg_dsn):
    import psycopg

    stage_dir = ranking_stage()
    with psycopg.connect(pg_dsn) as conn:
        first = lrr.load(read_stage(stage_dir), conn)
        again = lrr.load(read_stage(stage_dir), conn)
        assert again.status == "unchanged" and again.run_ids == first.run_ids
        assert _count(conn, "predictions") == 4 * 45


def test_different_files_need_replace(ranking_stage, pg_dsn):
    import psycopg

    with psycopg.connect(pg_dsn) as conn:
        first = lrr.load(read_stage(ranking_stage(seed=1)), conn)
        changed = read_stage(ranking_stage(seed=2))
        with pytest.raises(RankingResultsError, match="--replace"):
            lrr.load(changed, conn)
        replaced = lrr.load(changed, conn, replace=True)
        assert replaced.status == "replaced"
        assert set(replaced.run_ids.values()).isdisjoint(first.run_ids.values())
        assert _count(conn, "model_runs") == 4 and _count(conn, "predictions") == 4 * 45


def test_development_and_lockbox_are_stored_apart(ranking_stage, pg_dsn):
    import psycopg

    with psycopg.connect(pg_dsn) as conn:
        lrr.load(read_stage(ranking_stage()), conn)
        lrr.load(read_stage(ranking_stage("lockbox"), allow_lockbox=True), conn)
        rounds = conn.execute("SELECT stage, array_agg(walk_forward_round ORDER BY walk_forward_round) "
                              "FROM model_runs GROUP BY stage ORDER BY stage").fetchall()
        assert rounds == [("development", [1, 2, 3, 4]), ("lockbox", [5, 6])]


def test_replacing_development_leaves_lockbox_untouched(ranking_stage, pg_dsn):
    import psycopg

    def lockbox_rows(conn):
        return conn.execute(
            "SELECT r.run_id, r.walk_forward_round, r.source_sha256, p.company_id, p.trade_date, p.score "
            "FROM model_runs r JOIN predictions p USING (run_id) WHERE r.stage = 'lockbox' "
            "ORDER BY r.run_id, p.trade_date, p.rank").fetchall()

    with psycopg.connect(pg_dsn) as conn:
        lrr.load(read_stage(ranking_stage(seed=1)), conn)
        lrr.load(read_stage(ranking_stage("lockbox"), allow_lockbox=True), conn)
        before = lockbox_rows(conn)
        stage_before = conn.execute("SELECT source_sha256, loaded_at FROM ranking_evaluation_stages "
                                    "WHERE stage = 'lockbox'").fetchone()
        lrr.load(read_stage(ranking_stage(seed=2)), conn, replace=True)
        assert lockbox_rows(conn) == before and len(before) == 2 * 45
        assert conn.execute("SELECT source_sha256, loaded_at FROM ranking_evaluation_stages "
                            "WHERE stage = 'lockbox'").fetchone() == stage_before


def test_unknown_companies_are_listed_and_nothing_is_written(ranking_stage, pg_dsn):
    import psycopg

    with psycopg.connect(pg_dsn) as conn:
        conn.execute("DELETE FROM companies WHERE company_id = 'EGXCO_T07'")
        conn.commit()
        with pytest.raises(RankingResultsError, match="EGXCO_T07"):
            lrr.load(read_stage(ranking_stage()), conn)
        assert _count(conn, "model_runs") == 0 and _count(conn, "ranking_evaluation_stages") == 0


def test_failure_midway_rolls_everything_back(ranking_stage, pg_dsn, monkeypatch):
    import psycopg

    data = read_stage(ranking_stage())
    real_rows = lrr._rows
    calls = {"n": 0}

    def failing_rows(frame, columns, prefix=()):
        calls["n"] += 1
        if calls["n"] == 5:  # after round 1 is fully written
            raise RuntimeError("simulated failure")
        return real_rows(frame, columns, prefix)

    monkeypatch.setattr(lrr, "_rows", failing_rows)
    with psycopg.connect(pg_dsn) as conn:
        with pytest.raises(RuntimeError, match="simulated"):
            lrr.load(data, conn)
        for table in ("model_runs", "predictions", "prediction_outcomes", "ranking_daily_metrics",
                      "ranking_evaluation_stages"):
            assert _count(conn, table) == 0, table
