import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import pytest
import yaml

from egx_mi.evaluation.ranking_metrics import ndcg_at_k
from egx_mi.models import nested_validation as nested
from egx_mi.models import ranking_report, train_ranker

FEATURES = [f"f{i}" for i in range(157)]
APPROVAL = "a" * 64
MODEL_PARAMS = {"objective": "lambdarank", "n_estimators": 4, "num_leaves": 3, "min_child_samples": 5,
                "learning_rate": 0.1, "random_state": 0, "verbose": -1}


def _segment(start: str, n_dates: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for day in pd.bdate_range(start, periods=n_dates):
        values = rng.normal(size=(15, len(FEATURES)))
        target = values[:, 0] + 0.5 * rng.normal(size=15)
        grades = np.empty(15, dtype=int)
        grades[np.argsort(-target, kind="mergesort")] = np.repeat([4, 3, 2, 1, 0], 3)
        for i in range(15):
            row = {"company_id": f"C{i:02d}", "instrument": f"T{i:02d}", "trade_date": day.strftime("%Y-%m-%d"),
                   "forward_return_5d": float(target[i] / 20), "risk_adjusted_return": float(target[i]),
                   "target_entry_date": (day + pd.offsets.BDay(1)).strftime("%Y-%m-%d"),
                   "target_exit_date": (day + pd.offsets.BDay(6)).strftime("%Y-%m-%d"),
                   "relevance_grade": int(grades[i])}
            row.update(zip(FEATURES, values[i].tolist()))
            rows.append(row)
    return pd.DataFrame(rows).sort_values(["trade_date", "instrument"], kind="mergesort").reset_index(drop=True)


def _write_artifacts(segment: pd.DataFrame, csv_path: Path, model: lgb.LGBMRanker, iterations: int,
                     model_dir: Path, predictions_name: str) -> dict[str, float]:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    segment.to_csv(csv_path, index=False)
    model.booster_.save_model(str(model_dir / "refit_model.txt"), num_iteration=iterations)
    predictions = model.predict(segment[FEATURES], num_iteration=iterations)
    saved = segment[["trade_date", "instrument", "relevance_grade"]].copy()
    saved["prediction"] = predictions
    saved.to_csv(model_dir / predictions_name, index=False)
    groups = [15] * segment["trade_date"].nunique()
    return {k: ndcg_at_k(segment["relevance_grade"], predictions, groups, k=k) for k in (3, 5, 10)}


def _selection_record(round_number: int, iterations: int, feature_sha: str) -> dict:
    """Same shape as train_ranker.run_lockbox's selection_and_refit.json."""
    configuration = {"round": round_number, "objective": "lambdarank", "metric": "ndcg", "eval_at": [3],
                     "feature_list_sha256": feature_sha, "selected_hyperparameters": {"num_leaves": 3},
                     "selected_iteration_count": iterations, "sampler_seed": nested.SAMPLER_SEEDS[round_number],
                     "trial_budget": nested.TRIALS_PER_OUTER_ROUND, "winning_trial_number": 0,
                     "winning_fold_best_iterations": [iterations] * 3}
    return {"round": round_number, "sampler_seed": nested.SAMPLER_SEEDS[round_number],
            "selected_hyperparameters": {"num_leaves": 3}, "selected_iteration_count": iterations,
            "winning_trial_number": 0, "winning_inner_mean_ndcg_at_3": 0.5,
            "winning_fold_best_iterations": [iterations] * 3, "inner_validation_results": [],
            "outer_or_test_data_used_for_selection_or_fit": False, "refit_training_groups": 20,
            "refit_observations": 300, "selected_configuration": configuration,
            "selected_configuration_sha256": train_ranker.canonical_sha256(configuration),
            "refit_iteration_count": iterations}


@pytest.fixture
def env(tmp_path):
    feature_path = tmp_path / "features.txt"
    feature_path.write_text("\n".join(FEATURES) + "\n", encoding="utf-8")
    config_path = tmp_path / "lambdamart.yaml"
    config_path.write_text(yaml.safe_dump({
        "feature_file": str(feature_path), "label_column": "relevance_grade", "label_min": 0,
        "label_max": 4, "expected_group_size": 15, "objective": "lambdarank", "metric": "ndcg",
        "eval_at": [3], "output_dir": str(tmp_path / "artifacts")}), encoding="utf-8")
    config_sha, feature_sha = train_ranker.sha256_file(config_path), train_ranker.sha256_file(feature_path)
    train = _segment("2021-09-01", 20, seed=1)
    model = lgb.LGBMRanker(**MODEL_PARAMS)
    model.fit(train[FEATURES], train["relevance_grade"], group=[15] * 20)
    iterations = int(model.booster_.current_iteration())
    split_dir, nested_dir = tmp_path / "splits", tmp_path / "nested"
    lockbox_dir = tmp_path / "artifacts" / "nested_lockbox_execution"
    for round_number in (1, 2, 3, 4):
        segment = _segment(f"2022-0{round_number}-03", 4, seed=10 + round_number)
        round_dir = nested_dir / f"outer_round_{round_number}"
        ndcg = _write_artifacts(segment, split_dir / f"round_{round_number}" / "validation.csv", model,
                                iterations, round_dir, "outer_validation_predictions.csv")
        (round_dir / "outer_validation_metrics.json").write_text(json.dumps({
            "refit_current_iteration": iterations,
            **{f"outer_validation_ndcg_at_{k}": value for k, value in ndcg.items()}}), encoding="utf-8")
    for round_number in (5, 6):
        segment = _segment(f"2022-0{round_number + 1}-01", 4, seed=20 + round_number)
        round_dir = lockbox_dir / f"round_{round_number}"
        ndcg = _write_artifacts(segment, split_dir / f"round_{round_number}" / "test.csv", model,
                                iterations, round_dir, "test_predictions.csv")
        selection = _selection_record(round_number, iterations, feature_sha)
        (round_dir / "selection_and_refit.json").write_text(json.dumps(selection), encoding="utf-8")
        (round_dir / "lockbox_metrics.json").write_text(json.dumps({
            **selection, **{f"test_ndcg_at_{k}": value for k, value in ndcg.items()},
            "configuration_sha256": config_sha, "feature_list_sha256": feature_sha,
            "test_observations": len(segment), "test_groups": int(segment["trade_date"].nunique()),
            "test_data_used_for_selection_or_fit": False}), encoding="utf-8")
    manifest_path = tmp_path / "approved_manifest.json"
    manifest_path.write_text("{}", encoding="utf-8")
    return {"tmp": tmp_path, "config": config_path, "splits": split_dir, "nested": nested_dir,
            "lockbox": lockbox_dir, "manifest": manifest_path, "train": train, "iterations": iterations}


def _edit_json(path: Path, change) -> None:
    record = json.loads(path.read_text(encoding="utf-8"))
    change(record)
    path.write_text(json.dumps(record), encoding="utf-8")


def _approve(monkeypatch):
    """Stand in for a reviewer-approved freeze; the real check is covered in test_train_ranker."""
    monkeypatch.setattr(train_ranker, "validate_freeze",
                        lambda config_path=None, manifest_path=None, approved=None:
                        (train_ranker.load_config(config_path), {}))


def _spy_reads(monkeypatch) -> list[str]:
    reads: list[str] = []
    real = pd.read_csv

    def spy(path, *args, **kwargs):
        reads.append(Path(path).as_posix())
        return real(path, *args, **kwargs)

    monkeypatch.setattr(pd, "read_csv", spy)
    return reads


def _development(env, output: Path):
    return ranking_report.evaluate_development(env["nested"], env["splits"], output, env["config"])


def _lockbox(env, output: Path, manifest: Path | None = None):
    return ranking_report.evaluate_lockbox(manifest or env["manifest"], APPROVAL, env["splits"], output,
                                           env["config"])


def test_development_report_ranks_every_date_and_preserves_identifiers(env, monkeypatch):
    reads = _spy_reads(monkeypatch)
    output = env["tmp"] / "out" / "development"
    _development(env, output)
    assert not any("round_5" in path or "round_6" in path for path in reads)
    for round_number in (1, 2, 3, 4):
        ranked = pd.read_csv(output / f"round_{round_number}" / "ranked_lists.csv")
        source = pd.read_csv(env["splits"] / f"round_{round_number}" / "validation.csv")
        assert set(ranked["stage"]) == {"development"} and set(ranked["round"]) == {round_number}
        assert set(zip(ranked.trade_date, ranked.instrument, ranked.company_id)) == \
            set(zip(source.trade_date, source.instrument, source.company_id))
        for _, day in ranked.groupby("trade_date"):
            assert day["rank"].tolist() == list(range(1, 16))
            assert day["predicted_score"].is_monotonic_decreasing
            assert day["is_top3"].sum() == 3 and day["is_bottom3"].sum() == 3
            assert (day["score_tie_size"] >= 1).all()
        daily = pd.read_csv(output / f"round_{round_number}" / "daily_metrics.csv")
        assert len(daily) == 4
        report = json.loads((output / f"round_{round_number}" / "round_report.json").read_text(encoding="utf-8"))
        for key in ("ndcg_at_3", "ndcg_at_5", "ndcg_at_10", "ic_mean", "rank_ic_mean", "spread_target_mean",
                    "spread_target_tie_aware_mean", "top3_boundary_tie_dates"):
            assert key in report
    summary = pd.read_csv(output / "summary.csv")
    assert summary["round"].astype(str).tolist() == ["1", "2", "3", "4", "mean_R1_R4"]
    assert summary["ndcg_at_3"].iloc[-1] == pytest.approx(summary["ndcg_at_3"].iloc[:4].mean())
    markdown = (output / "report.md").read_text(encoding="utf-8")
    assert "Development" in markdown and "Tied scores" in markdown
    reproducibility = json.loads((output / "reproducibility.json").read_text(encoding="utf-8"))
    assert reproducibility["models_refit_or_tuned"] is False
    assert "R1/model" in reproducibility["input_sha256"]


def test_development_rerun_is_byte_identical(env):
    first, second = env["tmp"] / "first", env["tmp"] / "second"
    _development(env, first)
    _development(env, second)
    files = sorted(path.relative_to(first) for path in first.rglob("*") if path.is_file())
    assert files == sorted(path.relative_to(second) for path in second.rglob("*") if path.is_file())
    for relative in files:
        assert b"\r\n" not in (first / relative).read_bytes(), relative
        if relative.name != "reproducibility.json":
            assert (first / relative).read_bytes() == (second / relative).read_bytes(), relative


def test_development_refuses_existing_output(env):
    output = env["tmp"] / "existing"
    output.mkdir()
    with pytest.raises(FileExistsError):
        _development(env, output)


def test_development_rejects_predictions_that_differ_from_saved_us04_output(env):
    path = env["nested"] / "outer_round_2" / "outer_validation_predictions.csv"
    saved = pd.read_csv(path)
    saved.loc[0, "prediction"] += 1e-6
    saved.to_csv(path, index=False)
    output = env["tmp"] / "tampered"
    with pytest.raises(RuntimeError, match="differ"):
        _development(env, output)
    assert not output.exists()


def _drop_saved_row(saved: pd.DataFrame) -> pd.DataFrame:
    return saved.iloc[:-1]


def _change_saved_grade(saved: pd.DataFrame) -> pd.DataFrame:
    saved.loc[0, "relevance_grade"] = (saved.loc[0, "relevance_grade"] + 1) % 5
    return saved


@pytest.mark.parametrize("change, message", [
    (_drop_saved_row, "same company-date rows"),
    (_change_saved_grade, "relevance grades differ"),
])
def test_development_rejects_saved_predictions_for_other_rows_or_grades(env, change, message):
    path = env["nested"] / "outer_round_3" / "outer_validation_predictions.csv"
    change(pd.read_csv(path)).to_csv(path, index=False)
    output = env["tmp"] / "tampered"
    with pytest.raises(RuntimeError, match=message):
        _development(env, output)
    assert not output.exists()


def test_development_rejects_ndcg_that_differs_from_recorded_us04_value(env):
    _edit_json(env["nested"] / "outer_round_4" / "outer_validation_metrics.json",
               lambda record: record.update(outer_validation_ndcg_at_5=record["outer_validation_ndcg_at_5"] + 1e-6))
    output = env["tmp"] / "tampered"
    with pytest.raises(RuntimeError, match="NDCG@5 does not match"):
        _development(env, output)
    assert not output.exists()


def test_development_rejects_model_with_other_iteration_count(env):
    _edit_json(env["nested"] / "outer_round_1" / "outer_validation_metrics.json",
               lambda record: record.update(refit_current_iteration=env["iterations"] + 1))
    with pytest.raises(RuntimeError, match="iterations"):
        _development(env, env["tmp"] / "out")


def test_development_rejects_model_with_other_feature_count(env):
    model = lgb.LGBMRanker(**MODEL_PARAMS)
    model.fit(env["train"][FEATURES[:156]], env["train"]["relevance_grade"], group=[15] * 20)
    model.booster_.save_model(str(env["nested"] / "outer_round_2" / "refit_model.txt"),
                              num_iteration=env["iterations"])
    with pytest.raises(RuntimeError, match="expects 156 features"):
        _development(env, env["tmp"] / "out")


def test_development_rejects_data_without_actual_outcomes(env):
    path = env["splits"] / "round_3" / "validation.csv"
    pd.read_csv(path).drop(columns=["forward_return_5d"]).to_csv(path, index=False)
    with pytest.raises(ValueError, match="actual outcome columns"):
        _development(env, env["tmp"] / "out")


def test_lockbox_without_approved_freeze_never_reads_test_data(env, monkeypatch):
    reads = _spy_reads(monkeypatch)
    output = env["tmp"] / "lockbox_out"
    with pytest.raises(RuntimeError, match="Freeze manifest is missing"):
        _lockbox(env, output, manifest=env["tmp"] / "missing_manifest.json")
    assert not any(path.endswith("test.csv") for path in reads)
    assert not output.exists()


def test_lockbox_requires_completed_execution_for_both_rounds(env, monkeypatch):
    _approve(monkeypatch)
    reads = _spy_reads(monkeypatch)
    (env["lockbox"] / "round_6" / "test_predictions.csv").unlink()
    output = env["tmp"] / "lockbox_out"
    with pytest.raises(RuntimeError, match="completed US-04 lockbox execution"):
        _lockbox(env, output)
    assert not any(path.endswith("test.csv") for path in reads)
    assert not output.exists()


def test_lockbox_report_is_separate_and_never_pooled(env, monkeypatch):
    _approve(monkeypatch)
    root = env["tmp"] / "ranking_evaluation"
    _development(env, root / "development")
    _lockbox(env, root / "lockbox")
    summary = pd.read_csv(root / "lockbox" / "summary.csv")
    assert summary["round"].astype(str).tolist() == ["5", "6"]
    assert sorted(path.name for path in (root / "lockbox").iterdir() if path.is_dir()) == ["round_5", "round_6"]
    assert sorted(path.name for path in (root / "development").iterdir() if path.is_dir()) == \
        ["round_1", "round_2", "round_3", "round_4"]
    ranked = pd.read_csv(root / "lockbox" / "round_5" / "ranked_lists.csv")
    assert set(ranked["stage"]) == {"lockbox"}
    assert "Final lockbox" in (root / "lockbox" / "report.md").read_text(encoding="utf-8")
    reproducibility = json.loads((root / "lockbox" / "reproducibility.json").read_text(encoding="utf-8"))
    assert "manifest_sha256" in reproducibility


def _set_metrics(**values):
    return "lockbox_metrics.json", lambda record: record.update(values)


def _set_selection(**values):
    return "selection_and_refit.json", lambda record: record.update(values)


def _change_selected_configuration(record):
    record["selected_configuration"]["selected_hyperparameters"] = {"num_leaves": 31}


def _change_configuration_seed(record):
    record["selected_configuration"]["sampler_seed"] += 1


LOCKBOX_RECORD_CORRUPTIONS = {
    "test data used": (*_set_metrics(test_data_used_for_selection_or_fit=True), "no test data used"),
    "other config": (*_set_metrics(configuration_sha256="0" * 64), "configuration hash"),
    "other features": (*_set_metrics(feature_list_sha256="0" * 64), "feature list hash"),
    "edited configuration": ("selection_and_refit.json", _change_selected_configuration,
                             "selected configuration hash"),
    "other seed": ("selection_and_refit.json", _change_configuration_seed, "frozen seed"),
    "other round": (*_set_selection(round=5), "round number"),
    "refit iterations": (*_set_selection(refit_iteration_count=99), "iteration count"),
    "metrics iterations": (*_set_metrics(selected_iteration_count=99), "iteration count"),
    "missing test metric": (*_set_metrics(test_ndcg_at_10=None), "recorded test metrics"),
}


@pytest.mark.parametrize("name", sorted(LOCKBOX_RECORD_CORRUPTIONS))
def test_lockbox_verifies_both_rounds_before_reading_any_test_data(env, monkeypatch, name):
    """A bad R6 record must stop the run before R5's test file is read."""
    _approve(monkeypatch)
    reads = _spy_reads(monkeypatch)
    file_name, change, message = LOCKBOX_RECORD_CORRUPTIONS[name]
    _edit_json(env["lockbox"] / "round_6" / file_name, change)
    output = env["tmp"] / "lockbox_out"
    with pytest.raises(RuntimeError, match=f"R6 lockbox execution record failed verification: .*{message}"):
        _lockbox(env, output)
    assert not any(path.endswith("test.csv") for path in reads)
    assert not output.exists()


def test_lockbox_requires_loadable_models_before_reading_any_test_data(env, monkeypatch):
    _approve(monkeypatch)
    reads = _spy_reads(monkeypatch)
    (env["lockbox"] / "round_6" / "refit_model.txt").write_text("not a model\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="not a loadable LightGBM model"):
        _lockbox(env, env["tmp"] / "lockbox_out")
    assert not any(path.endswith("test.csv") for path in reads)


def test_lockbox_reads_only_the_configured_execution_directory(env, monkeypatch):
    """Artifacts are found where run_lockbox writes them, from the frozen config's output_dir."""
    _approve(monkeypatch)
    cfg = train_ranker.load_config(env["config"])
    assert ranking_report.lockbox_execution_dir(cfg) == env["lockbox"]
    moved = env["tmp"] / "elsewhere"
    env["lockbox"].rename(moved)
    with pytest.raises(RuntimeError, match="completed US-04 lockbox execution"):
        _lockbox(env, env["tmp"] / "lockbox_out")


def _report_for_loader(env, with_target_dates):
    if not with_target_dates:  # like the real US-03 split CSVs
        for path in env["splits"].glob("round_*/validation.csv"):
            frame = pd.read_csv(path)
            frame.drop(columns=["target_entry_date", "target_exit_date"]).to_csv(path, index=False)
    output = env["tmp"] / "ranking_evaluation" / "development"
    _development(env, output)
    return output


@pytest.mark.parametrize("with_target_dates", [False, True])
def test_report_output_is_accepted_by_the_results_loader(env, with_target_dates):
    """The PostgreSQL loader reads exactly what the report writes, including real splits without target dates."""
    from egx_mi.evaluation.load_ranking_results import read_stage

    data = read_stage(_report_for_loader(env, with_target_dates))
    assert data.stage == "development" and [r.round_number for r in data.rounds] == [1, 2, 3, 4]
    for loaded in data.rounds:
        assert ("target_entry_date" in loaded.ranked.columns) is with_target_dates
        assert loaded.report["model_iterations"] == env["iterations"]


@pytest.mark.parametrize("with_target_dates", [False, True])
def test_report_output_loads_into_postgres_exactly(env, pg_dsn, stored_exactly, with_target_dates):
    """Report -> loader -> PostgreSQL on the training stack: the database holds the report's numbers exactly."""
    import psycopg

    from egx_mi.evaluation import load_ranking_results as lrr

    output = _report_for_loader(env, with_target_dates)
    data = lrr.read_stage(output)
    companies = sorted({company for r in data.rounds for company in r.ranked["company_id"]})
    with psycopg.connect(pg_dsn) as conn:
        conn.execute("INSERT INTO companies (company_id) SELECT unnest(%s::text[]) ON CONFLICT DO NOTHING",
                     (companies,))
        result = lrr.load(data, conn)
        assert result.status == "loaded" and sorted(result.run_ids) == [1, 2, 3, 4]
        stored_exactly(conn, output, result.run_ids)
        missing_dates = conn.execute("SELECT count(*) FROM prediction_outcomes WHERE target_exit_date IS NULL")
        assert (missing_dates.fetchone()[0] == 0) is with_target_dates
