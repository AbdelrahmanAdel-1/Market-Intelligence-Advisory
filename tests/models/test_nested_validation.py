from __future__ import annotations

import inspect
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from egx_mi.models import nested_validation, train_ranker

# Split CSVs and nested artifacts live under the git-ignored data/ tree and are
# only available from the team's authorized storage (never in CI).
requires_local_splits = pytest.mark.skipif(
    not all((train_ranker.SPLIT_DIR / f"round_{r}" / f"{segment}.csv").is_file()
            for r in (1, 2, 3, 4) for segment in ("train", "validation")),
    reason="needs the authorized R1-R4 ranking split CSVs (not in git)",
)
requires_nested_artifacts = pytest.mark.skipif(
    not all((train_ranker.NESTED_ARTIFACT_DIR / name).is_file()
            for name in ("experiment_plan.json", "outer_validation_summary.json")),
    reason="needs the saved R1-R4 nested validation artifacts (not in git)",
)


def _synthetic_ranking_data(date_count: int = 100) -> train_ranker.RankingData:
    dates = pd.bdate_range("2021-01-01", periods=date_count)
    instruments = [f"S{i:02d}" for i in range(15)]
    rows = []
    for date in dates:
        for index, instrument in enumerate(instruments):
            rows.append({"trade_date": date, "instrument": instrument,
                         "relevance_grade": index % 5, "f0": float(index)})
    frame = pd.DataFrame(rows).sort_values(["trade_date", "instrument"], kind="mergesort").reset_index(drop=True)
    groups = frame.groupby("trade_date", sort=True).size().to_numpy(dtype=int)
    return train_ranker.RankingData(frame, ["f0"], frame[["f0"]], frame["relevance_grade"].to_numpy(), groups)


def test_three_expanding_folds_apply_six_date_maturity_purge():
    folds = nested_validation.build_inner_folds(_synthetic_ranking_data())
    assert len(folds) == 3
    assert [len(fold.valid.groups) for fold in folds] == [16, 16, 16]
    assert [len(fold.purged_dates) for fold in folds] == [6, 6, 6]
    for fold in folds:
        assert np.all(fold.train.groups == 15)
        assert np.all(fold.valid.groups == 15)
        assert max(fold.train_dates) < min(fold.validation_dates)
        dates = sorted(_synthetic_ranking_data().frame.trade_date.unique())
        val_start = fold.validation_dates[0]
        assert all(dates[dates.index(date) + 6] < val_start for date in fold.train_dates)
        assert not set(fold.train_dates).intersection(fold.validation_dates)
    assert set(folds[0].train_dates).issubset(folds[1].train_dates)
    assert set(folds[1].train_dates).issubset(folds[2].train_dates)
    assert folds[0].validation_dates[-1] < folds[1].validation_dates[0]
    assert folds[1].validation_dates[-1] < folds[2].validation_dates[0]


def test_inner_fold_builder_rejects_incomplete_or_duplicate_daily_groups():
    data = _synthetic_ranking_data()
    with pytest.raises(ValueError, match="exactly 15"):
        nested_validation.build_inner_folds(data.__class__(
            data.frame.iloc[:-1].copy(), data.features, data.X.iloc[:-1].copy(), data.y[:-1], data.groups))

    duplicated = pd.concat([data.frame, data.frame.iloc[[0]]], ignore_index=True)
    with pytest.raises(ValueError, match="duplicate"):
        nested_validation.build_inner_folds(data.__class__(duplicated, data.features, data.X, data.y, data.groups))


@pytest.mark.parametrize(("iterations", "median", "selected"), [
    ([2, 3, 4], 3.0, 3),
    ([2, 3, 5], 3.0, 3),
    ([2, 3, 6], 3.0, 3),
])
def test_iteration_selection_uses_integer_median_of_three_fold_counts(iterations, median, selected):
    assert nested_validation.selected_iteration(iterations) == (median, selected)


def test_iteration_selection_rejects_wrong_count_and_invalid_values():
    with pytest.raises(ValueError):
        nested_validation.selected_iteration([1, 2])
    with pytest.raises(ValueError):
        nested_validation.selected_iteration([1, 0, 3])


def test_frozen_lockbox_protocol_has_independent_deterministic_round_seeds():
    cfg = train_ranker.load_config()
    protocol5 = nested_validation.lockbox_selection_protocol(5, cfg)
    protocol6 = nested_validation.lockbox_selection_protocol(6, cfg)
    assert protocol5["sampler_seed"] == 4205
    assert protocol6["sampler_seed"] == 4206
    assert protocol5["sampler_seed"] != protocol6["sampler_seed"]
    assert protocol5["trial_budget"] == protocol6["trial_budget"] == 30
    assert protocol5["outer_validation_used_for_selection"] is False
    assert protocol6["outer_validation_used_for_selection"] is False
    with pytest.raises(ValueError):
        nested_validation.lockbox_selection_protocol(4, cfg)


@requires_nested_artifacts
def test_saved_r1_r4_nested_evidence_is_validated_for_freeze():
    cfg = train_ranker.load_config()
    decision = train_ranker.build_nested_freeze_decision(cfg)
    assert decision["schema_version"] == train_ranker.NESTED_FREEZE_SCHEMA_VERSION
    assert decision["methodology"]["trial_budget_per_round"] == 30
    assert decision["methodology"]["inner_fold_count"] == 3
    assert decision["methodology"]["validation_groups_per_fold"] == 16
    assert decision["methodology"]["purge_sessions"] == 6
    assert set(decision["development_round_decisions"]) == {"1", "2", "3", "4"}
    assert [decision["development_round_decisions"][str(i)]["selected_iteration_count"]
            for i in range(1, 5)] == [10, 6, 1, 8]


@requires_nested_artifacts
def test_nested_freeze_schema_and_trusted_hash_validate_without_test_access(tmp_path):
    cfg = train_ranker.load_config()
    manifest = train_ranker.build_nested_proposed_manifest(cfg)
    assert manifest["approved"] is False
    assert "selected_iteration_count" not in manifest
    manifest["approved"] = True  # Synthetic copy only; never changes the saved proposal.
    manifest["status"] = "approved"
    path = tmp_path / "synthetic-approved-manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    _, validated = train_ranker.validate_freeze(
        train_ranker.CONFIG_PATH, path, manifest["freeze_decision_sha256"])
    assert validated["freeze_decision"]["methodology"]["independent_selection_per_round"] is True


def test_trial_parameters_are_sampled_space_not_trial28_values():
    cfg = {"hyperparameters": {"random_state": 42}}
    params = {"learning_rate": 0.021, "num_leaves": 9, "max_depth": 4, "n_estimators": 321,
              "min_child_samples": 33, "feature_fraction": 0.77, "bagging_fraction": 0.71,
              "lambda_l1": 0.12, "lambda_l2": 2.1}
    model_cfg = nested_validation.trial_model_config(cfg, params)
    assert model_cfg["hyperparameters"]["learning_rate"] == 0.021
    assert model_cfg["hyperparameters"]["num_leaves"] == 9
    assert model_cfg["hyperparameters"]["n_estimators"] == 321
    assert model_cfg["hyperparameters"]["random_state"] == 42
    assert model_cfg["hyperparameters"]["subsample_freq"] == 1
    assert "feature_fraction" not in model_cfg["hyperparameters"]


def test_study_objective_accepts_only_inner_folds_and_predeclares_fold_scores(tmp_path, monkeypatch):
    folds = nested_validation.build_inner_folds(_synthetic_ranking_data())
    seen = []

    class FakeTrial:
        number = 0
        params = {}
        user_attrs = {}

        def set_user_attr(self, key, value):
            self.user_attrs[key] = value

    class FakeStudy:
        study_name = "fake-inner-study"
        trials = []
        best_trial = None

        def optimize(self, objective, **kwargs):
            trial = FakeTrial()
            score = objective(trial)
            trial.value = score
            from optuna.trial import TrialState
            trial.state = TrialState.COMPLETE
            self.trials = [trial]
            self.best_trial = trial

    study = FakeStudy()
    monkeypatch.setattr(nested_validation.optuna, "create_study", lambda **kwargs: study)
    monkeypatch.setattr(nested_validation, "TRIALS_PER_OUTER_ROUND", 1)
    monkeypatch.setattr(nested_validation, "suggest_parameters", lambda trial: {
        "learning_rate": 0.02, "num_leaves": 7, "max_depth": 3, "n_estimators": 100,
        "min_child_samples": 20, "feature_fraction": 0.8, "bagging_fraction": 0.8,
        "lambda_l1": 0.1, "lambda_l2": 1.0})
    monkeypatch.setattr(nested_validation, "_ranker_for_params", lambda *args, **kwargs: object())

    def fake_fit(model, fold, cfg):
        seen.append(fold.number)
        result = {"fold": fold.number, "best_iteration": fold.number,
                  "inner_validation_ndcg_at_3": 0.4 + fold.number / 100,
                  "inner_validation_ndcg_at_5": 0.5, "inner_validation_ndcg_at_10": 0.6,
                  "train_groups": len(fold.train.groups), "validation_groups": len(fold.valid.groups),
                  "purged_groups": 6, "validation_history": [0.4], "validation_history_length": 1}
        return result["inner_validation_ndcg_at_3"], result

    monkeypatch.setattr(nested_validation, "_fit_inner", fake_fit)
    cfg = {"early_stopping_rounds": 50}
    actual, _, winner = nested_validation._run_study(1, cfg, folds, tmp_path)
    assert seen == [1, 2, 3]
    assert winner["winning_trial_number"] == actual.best_trial.number
    assert winner["winning_inner_mean_ndcg_at_3"] == pytest.approx((0.41 + 0.42 + 0.43) / 3)
    assert "outer_validation" not in inspect.signature(nested_validation._run_study).parameters


@requires_local_splits
def test_prepare_experiment_loads_only_outer_training_before_selection(tmp_path, monkeypatch):
    real_loader = train_ranker.load_ranking_data
    loaded = []

    def tracked_loader(path, *args, **kwargs):
        loaded.append(Path(path).as_posix())
        assert Path(path).name == "train.csv"
        assert Path(path).parent.name in {"round_1", "round_2", "round_3", "round_4"}
        return real_loader(path, *args, **kwargs)

    monkeypatch.setattr(train_ranker, "load_ranking_data", tracked_loader)
    output = tmp_path / "nested_validation"
    plan, _, folds = nested_validation.prepare_experiment(output)
    assert len(loaded) == 4
    assert sum(len(value) for value in folds.values()) == 12
    assert plan["total_planned_trials"] == 120
    assert plan["outer_validation_used_for_selection"] is False
    assert (output / "experiment_plan.json").is_file()
    assert not list(output.glob("*.sqlite3"))


def test_prepare_refuses_existing_output_without_touching_it(tmp_path):
    output = tmp_path / "nested_validation"
    output.mkdir()
    sentinel = output / "keep.txt"
    sentinel.write_text("keep", encoding="utf-8")
    with pytest.raises(FileExistsError):
        nested_validation.prepare_experiment(output)
    assert sentinel.read_text(encoding="utf-8") == "keep"


@requires_local_splits
def test_outer_validation_is_loaded_only_after_selection_and_refit(tmp_path, monkeypatch):
    real_loader = train_ranker.load_ranking_data
    loaded_segments: list[tuple[int, str]] = []
    fit_rounds: list[int] = []

    def tracked_loader(path, *args, **kwargs):
        path = Path(path)
        round_number = int(path.parent.name.removeprefix("round_"))
        segment = path.stem
        loaded_segments.append((round_number, segment))
        assert round_number in {1, 2, 3, 4}
        assert segment in {"train", "validation"}
        return real_loader(path, *args, **kwargs)

    class FakeBooster:
        def __init__(self, iterations):
            self.iterations = iterations

        def current_iteration(self):
            return self.iterations

        def num_trees(self):
            return self.iterations

        def save_model(self, path, num_iteration):
            Path(path).write_text(str(num_iteration), encoding="utf-8")

        def feature_importance(self, importance_type, iteration):
            assert iteration == self.iterations
            return np.zeros(157)

    class FakeRanker:
        def __init__(self, iterations):
            self.iterations = iterations
            self.booster_ = FakeBooster(iterations)

        def fit(self, X, y, group):
            assert len(y) == len(X)
            assert sum(group) == len(y)
            assert self.iterations > 0
            fit_rounds.append(len(group))

        def predict(self, X, num_iteration):
            assert num_iteration == self.iterations
            return np.arange(len(X), dtype=float)

    def fake_study(round_number, cfg, folds, round_dir):
        assert len(folds) == 3
        assert (round_number, "validation") not in loaded_segments
        return None, [], {
            "outer_round": round_number,
            "winning_trial_number": 0,
            "winning_inner_mean_ndcg_at_3": 0.5,
            "winning_inner_fold_results": [],
            "selected_hyperparameters": {"n_estimators": 11},
            "winning_fold_best_iterations": [10, 11, 12],
            "median_best_iteration_raw": 11.0,
            "selected_iteration_count_half_up": 11,
        }

    monkeypatch.setattr(train_ranker, "load_ranking_data", tracked_loader)
    monkeypatch.setattr(nested_validation, "_run_study", fake_study)
    monkeypatch.setattr(nested_validation, "_ranker_for_params", lambda cfg, params, n_estimators=None: FakeRanker(n_estimators))
    result = nested_validation.run_nested_validation(tmp_path / "nested")
    assert len(fit_rounds) == 4
    for round_number in range(1, 5):
        selection_index = loaded_segments.index((round_number, "train"))
        outer_validation_index = loaded_segments.index((round_number, "validation"))
        assert selection_index < outer_validation_index
        assert result["rounds"][round_number - 1]["outer_validation_passed_to_any_fit"] is False
        assert result["rounds"][round_number - 1]["refit_current_iteration"] == 11
