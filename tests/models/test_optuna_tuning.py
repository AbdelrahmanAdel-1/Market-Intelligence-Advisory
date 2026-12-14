import json

import numpy as np
import optuna
import pandas as pd

from egx_mi.models import optuna_tuning
from egx_mi.models.train_ranker import RankingData


def _config():
    return {
        "objective": "lambdarank",
        "metric": "ndcg",
        "eval_at": [3],
        "development_rounds": [1, 2, 3, 4],
        "expected_group_size": 15,
        "feature_file": "data/processed/ranking/ranking_features.txt",
        "hyperparameters": {
            "learning_rate": 0.03, "num_leaves": 7, "min_child_samples": 50,
            "colsample_bytree": 0.8, "subsample": 0.8, "subsample_freq": 1,
            "reg_lambda": 1.0, "n_estimators": 500, "random_state": 42,
            "num_leaves_selection": "unused metadata",
        },
    }


def test_suggested_search_space_respects_ranges_and_depth_constraint():
    fixed = {
        "max_depth": 3, "learning_rate": 0.02, "num_leaves": 8,
        "n_estimators": 300, "min_child_samples": 40, "feature_fraction": 0.7,
        "bagging_fraction": 0.75, "lambda_l1": 0.1, "lambda_l2": 1.5,
    }
    params = optuna_tuning.suggest_parameters(optuna.trial.FixedTrial(fixed))
    assert 0.01 <= params["learning_rate"] <= 0.05
    assert 7 <= params["num_leaves"] <= min(31, 2 ** params["max_depth"])
    assert 3 <= params["max_depth"] <= 8
    assert 100 <= params["n_estimators"] <= 700
    assert 20 <= params["min_child_samples"] <= 80
    assert 0.6 <= params["feature_fraction"] <= 1.0
    assert 0.6 <= params["bagging_fraction"] <= 1.0
    assert 1e-3 <= params["lambda_l1"] <= 10
    assert 1e-3 <= params["lambda_l2"] <= 10


def test_trial_config_maps_tuned_aliases_and_preserves_fixed_settings():
    params = {
        "learning_rate": 0.02, "num_leaves": 12, "max_depth": 4, "n_estimators": 400,
        "min_child_samples": 35, "feature_fraction": 0.7, "bagging_fraction": 0.9,
        "lambda_l1": 0.2, "lambda_l2": 2.0,
    }
    cfg = optuna_tuning.build_trial_config(_config(), params)
    hp = cfg["hyperparameters"]
    assert hp["colsample_bytree"] == 0.7
    assert hp["subsample"] == 0.9
    assert hp["subsample_freq"] == 1
    assert hp["reg_alpha"] == 0.2
    assert hp["reg_lambda"] == 2.0
    assert hp["random_state"] == 42
    assert cfg["objective"] == "lambdarank"
    assert cfg["eval_at"] == [3]


def test_shared_metric_records_ndcg3_ndcg5_and_ndcg10():
    labels = np.asarray([4, 3, 2, 1, 0, 4, 3, 2, 1, 0])
    predictions = np.asarray([5, 4, 3, 2, 1, 1, 2, 3, 4, 5])
    frame = pd.DataFrame({"trade_date": ["d1"] * 5 + ["d2"] * 5})
    data = RankingData(frame, [], pd.DataFrame(index=range(10)), labels, np.asarray([5, 5]))
    metrics = optuna_tuning.calculate_round_metrics(data, predictions)
    assert set(metrics) == {"ndcg_at_3", "ndcg_at_5", "ndcg_at_10"}
    assert all(0.0 <= score <= 1.0 for score in metrics.values())


def test_objective_mean_uses_four_independent_rounds():
    rows = [{"round": round_number, "ndcg_at_3": score}
            for round_number, score in enumerate([0.2, 0.4, 0.6, 0.8], start=1)]
    assert optuna_tuning.mean_ndcg3_objective(rows) == 0.5


def test_development_loader_enumerates_only_r1_to_r4_train_validation(tmp_path, monkeypatch):
    cfg = _config()
    calls = []
    monkeypatch.setattr(optuna_tuning.train_ranker, "load_config", lambda _path: cfg)
    monkeypatch.setattr(optuna_tuning.train_ranker, "sha256_file", lambda _path: "a" * 64)

    def fake_loader(path, feature_path, loaded_cfg):
        calls.append(path)
        return object()

    monkeypatch.setattr(optuna_tuning.train_ranker, "load_ranking_data", fake_loader)
    loaded_cfg, data, hashes = optuna_tuning.load_development_data(
        config_path=tmp_path / "config.yaml", split_dir=tmp_path / "splits"
    )
    assert loaded_cfg is cfg
    assert len(data) == 4
    assert len(calls) == 8
    assert all(path.parent.name in {"round_1", "round_2", "round_3", "round_4"} for path in calls)
    assert all(path.name in {"train.csv", "validation.csv"} for path in calls)
    assert len(hashes) == 8


def test_tpe_sampler_seed_is_reproducible_for_fresh_sequential_studies(tmp_path):
    def params_for(path):
        study = optuna_tuning.create_persistent_study(
            path, sampler=optuna.samplers.TPESampler(seed=42), study_name="seed-check"
        )
        study.optimize(lambda trial: trial.suggest_float("x", 0.01, 1.0, log=True), n_trials=5)
        return [trial.params["x"] for trial in study.trials]

    assert params_for(tmp_path / "first.sqlite3") == params_for(tmp_path / "second.sqlite3")


def test_sqlite_study_resumes_without_losing_completed_trials(tmp_path):
    db = tmp_path / "persistent.sqlite3"
    first = optuna_tuning.create_persistent_study(db, study_name="resume-check")
    first.optimize(lambda trial: trial.suggest_int("x", 1, 5), n_trials=3)
    original = [(trial.number, trial.value, trial.params) for trial in first.trials]

    resumed = optuna_tuning.create_persistent_study(
        db, sampler=optuna.samplers.TPESampler(seed=42), study_name="resume-check"
    )
    assert [(trial.number, trial.value, trial.params) for trial in resumed.trials] == original
    resumed.optimize(lambda trial: trial.suggest_int("x", 1, 5), n_trials=1)
    assert len(resumed.trials) == 4
    assert [(trial.number, trial.value, trial.params) for trial in resumed.trials[:3]] == original


def test_canonical_configuration_hash_is_key_order_independent():
    assert optuna_tuning._canonical_json_hash({"b": 2, "a": 1}) == optuna_tuning._canonical_json_hash({"a": 1, "b": 2})
