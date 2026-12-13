"""Nested chronological Optuna selection for US-04 development rounds.

This module is isolated from the existing baseline/grid/Optuna workflows. Its
outer validation frames are deliberately loaded only after that round's inner
study has selected a configuration and its full-outer-training refit is done.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import math
import platform
import statistics
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import optuna
import pandas as pd

from egx_mi.config import ROOT
from egx_mi.evaluation.ranking_metrics import ndcg_at_k
from egx_mi.models import train_ranker

OUTPUT_DIR = ROOT / "data" / "processed" / "ranking" / "lambdamart_artifacts" / "nested_validation"
PLAN_VERSION = "us04-nested-chronological-v1"
N_INNER_FOLDS = 3
VALIDATION_GROUPS = 16
PURGE_GROUPS = 6
TRIALS_PER_OUTER_ROUND = 30
MODEL_SEED = 42
# Seeds are fixed by outer round. R5/R6 are reserved for the future lockbox
# runs and never used by the development experiment.
SAMPLER_SEEDS = {1: 4201, 2: 4202, 3: 4203, 4: 4204, 5: 4205, 6: 4206}

# Deliberately broad, predeclared search bounds. Trial 28 and previous winners
# are not enqueued or otherwise privileged.
SEARCH_SPACE = {
    "learning_rate": {"type": "float", "low": 0.01, "high": 0.05, "log": True},
    "num_leaves": {"type": "int", "low": 7, "high": 31, "constraint": "num_leaves <= min(31, 2 ** max_depth)"},
    "max_depth": {"type": "int", "low": 3, "high": 8},
    "n_estimators": {"type": "int", "low": 100, "high": 700},
    "min_child_samples": {"type": "int", "low": 20, "high": 80},
    "feature_fraction": {"type": "float", "low": 0.6, "high": 1.0},
    "bagging_fraction": {"type": "float", "low": 0.6, "high": 1.0},
    "lambda_l1": {"type": "float", "low": 1e-3, "high": 10.0, "log": True},
    "lambda_l2": {"type": "float", "low": 1e-3, "high": 10.0, "log": True},
}


@dataclass
class InnerFold:
    number: int
    train: train_ranker.RankingData
    valid: train_ranker.RankingData
    train_dates: list[pd.Timestamp]
    validation_dates: list[pd.Timestamp]
    purged_dates: list[pd.Timestamp]


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def suggest_parameters(trial: optuna.Trial) -> dict[str, Any]:
    depth = trial.suggest_int("max_depth", 3, 8)
    return {
        "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.05, log=True),
        "num_leaves": trial.suggest_int("num_leaves", 7, min(31, 2 ** depth)),
        "max_depth": depth,
        "n_estimators": trial.suggest_int("n_estimators", 100, 700),
        "min_child_samples": trial.suggest_int("min_child_samples", 20, 80),
        "feature_fraction": trial.suggest_float("feature_fraction", 0.6, 1.0),
        "bagging_fraction": trial.suggest_float("bagging_fraction", 0.6, 1.0),
        "lambda_l1": trial.suggest_float("lambda_l1", 1e-3, 10.0, log=True),
        "lambda_l2": trial.suggest_float("lambda_l2", 1e-3, 10.0, log=True),
    }


def trial_model_config(base_cfg: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    """Build a self-contained model config from sampled values, not baseline winners."""
    hp = {
        "learning_rate": params["learning_rate"],
        "num_leaves": params["num_leaves"],
        "max_depth": params["max_depth"],
        "n_estimators": params["n_estimators"],
        "min_child_samples": params["min_child_samples"],
        "colsample_bytree": params["feature_fraction"],
        "subsample": params["bagging_fraction"],
        "subsample_freq": 1,
        "reg_alpha": params["lambda_l1"],
        "reg_lambda": params["lambda_l2"],
        "random_state": MODEL_SEED,
    }
    cfg = dict(base_cfg)
    cfg["hyperparameters"] = hp
    return cfg


def _ranker_for_params(cfg: dict[str, Any], params: dict[str, Any], n_estimators: int | None = None):
    model_cfg = trial_model_config(cfg, params)
    hp = dict(model_cfg["hyperparameters"])
    if n_estimators is not None:
        hp["n_estimators"] = int(n_estimators)
    return lgb.LGBMRanker(objective="lambdarank", metric="ndcg", **hp)


def _subset(data: train_ranker.RankingData, dates: list[pd.Timestamp]) -> train_ranker.RankingData:
    mask = data.frame["trade_date"].isin(dates)
    frame = data.frame.loc[mask].copy().reset_index(drop=True)
    X = frame.loc[:, data.features].apply(pd.to_numeric, errors="raise")
    y = pd.to_numeric(frame["relevance_grade"], errors="raise").to_numpy(dtype=int)
    groups = frame.groupby("trade_date", sort=True).size().to_numpy(dtype=int)
    return train_ranker.RankingData(frame=frame, features=list(data.features), X=X, y=y, groups=groups)


def build_inner_folds(data: train_ranker.RankingData) -> list[InnerFold]:
    """Use the final 48 outer-train dates as three disjoint chronological blocks.

    For each validation block, the immediately preceding six date groups are
    purged; the training set is the expanding prefix before that purge. The
    common 15-instrument calendar is verified so six date steps implement the
    US-03 t+6 label-maturity rule exactly.
    """
    frame = data.frame
    if frame.duplicated(["trade_date", "instrument"]).any():
        raise ValueError("Outer training data contains duplicate date/instrument observations.")
    grouped = frame.groupby("trade_date", sort=True)
    sizes = grouped.size()
    if sizes.empty or not sizes.eq(15).all():
        raise ValueError("Every outer-training date must contain exactly 15 instruments.")
    dates = list(sizes.index)
    instrument_sets = [frozenset(group["instrument"].astype(str)) for _, group in grouped]
    if any(len(items) != 15 for items in instrument_sets) or any(items != instrument_sets[0] for items in instrument_sets[1:]):
        raise ValueError("Outer-training dates do not share the verified complete 15-instrument calendar.")
    needed = N_INNER_FOLDS * VALIDATION_GROUPS
    if len(dates) < needed + PURGE_GROUPS + 1:
        raise ValueError(f"Not enough outer-training groups for {N_INNER_FOLDS} purged folds.")

    folds: list[InnerFold] = []
    for fold_index in range(N_INNER_FOLDS):
        start = len(dates) - needed + fold_index * VALIDATION_GROUPS
        stop = start + VALIDATION_GROUPS
        train_stop = start - PURGE_GROUPS
        if train_stop <= 0:
            raise ValueError(f"Inner fold {fold_index + 1} has no eligible training dates after purge.")
        fold_train_dates = dates[:train_stop]
        purged_dates = dates[train_stop:start]
        validation_dates = dates[start:stop]
        validation_start = validation_dates[0]
        if len(validation_dates) != VALIDATION_GROUPS or len(purged_dates) != PURGE_GROUPS:
            raise ValueError("Inner fold has an incorrect validation or purge length.")
        if not max(fold_train_dates) < validation_start:
            raise ValueError("Inner training dates must precede validation dates.")
        if any(dates[dates.index(signal_date) + 6] >= validation_start for signal_date in fold_train_dates):
            raise ValueError("An inner-training target exits on/after its validation start.")
        if set(fold_train_dates).intersection(validation_dates):
            raise ValueError("Inner training and validation dates overlap.")
        folds.append(InnerFold(
            number=fold_index + 1,
            train=_subset(data, fold_train_dates),
            valid=_subset(data, validation_dates),
            train_dates=fold_train_dates,
            validation_dates=validation_dates,
            purged_dates=purged_dates,
        ))

    for previous, current in zip(folds, folds[1:]):
        if current.validation_dates[0] <= previous.validation_dates[-1]:
            raise ValueError("Inner validation folds are not strictly chronological and disjoint.")
        if not set(previous.train_dates).issubset(current.train_dates):
            raise ValueError("Inner training folds are not expanding.")
    return folds


def _fit_inner(model, fold: InnerFold, cfg: dict[str, Any]) -> tuple[float, dict[str, Any]]:
    model.fit(
        fold.train.X, fold.train.y, group=fold.train.groups,
        eval_X=fold.valid.X.to_numpy(), eval_y=fold.valid.y, eval_group=[fold.valid.groups],
        eval_at=[3], callbacks=[lgb.early_stopping(int(cfg["early_stopping_rounds"]), verbose=False)],
    )
    iteration = int(model.best_iteration_)
    if not 1 <= iteration <= int(model.get_params()["n_estimators"]):
        raise RuntimeError("Inner-fold best iteration is invalid.")
    prediction = model.predict(fold.valid.X, num_iteration=iteration)
    metrics = {f"ndcg_at_{k}": ndcg_at_k(fold.valid.y, prediction, fold.valid.groups, k=k) for k in (3, 5, 10)}
    _, history = train_ranker._validation_history(model)
    if not history or len(history) < iteration:
        raise RuntimeError("Inner-fold evaluation history is incomplete.")
    result = {
        "fold": fold.number,
        "best_iteration": iteration,
        "inner_validation_ndcg_at_3": metrics["ndcg_at_3"],
        "inner_validation_ndcg_at_5": metrics["ndcg_at_5"],
        "inner_validation_ndcg_at_10": metrics["ndcg_at_10"],
        "train_groups": int(len(fold.train.groups)),
        "validation_groups": int(len(fold.valid.groups)),
        "purged_groups": PURGE_GROUPS,
        "validation_history": history,
        "validation_history_length": len(history),
    }
    return metrics["ndcg_at_3"], result


def selected_iteration(best_iterations: list[int]) -> tuple[float, int]:
    """Return the median and integer count; an odd three-fold median is integral."""
    if len(best_iterations) != N_INNER_FOLDS or any(type(value) is not int or value < 1 for value in best_iterations):
        raise ValueError("Exactly three positive integer inner-fold best iterations are required.")
    median = float(statistics.median(best_iterations))
    return median, int(median)


def _study_protocol(round_number: int, fold_boundaries: list[dict[str, Any]], cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "plan_version": PLAN_VERSION,
        "outer_round": round_number,
        "study_name": f"us04_nested_outer_round_{round_number}",
        "sampler": "Optuna TPESampler",
        "sampler_seed": SAMPLER_SEEDS[round_number],
        "sampler_startup_trials": 10,
        "trial_budget": TRIALS_PER_OUTER_ROUND,
        "direction": "maximize",
        "objective": "arithmetic mean of exactly three inner-fold custom NDCG@3 values",
        "early_stopping_metric": "LightGBM NDCG@3; inner validation only",
        "early_stopping_rounds": int(cfg["early_stopping_rounds"]),
        "fold_design": "three expanding chronological folds; latest 48 outer-training groups partitioned into consecutive 16-group validation blocks; purge six immediately preceding groups before each fold training prefix",
        "selection_policy": "maximize mean inner-fold NDCG@3; exact ties choose lower trial number; selected iteration is median winning-fold best iteration (three integer values make the median integral; no rounding needed)",
        "search_space": SEARCH_SPACE,
        "model_seed": MODEL_SEED,
        "folds": fold_boundaries,
        "outer_validation_used_for_selection": False,
    }


def _fold_boundary(fold: InnerFold) -> dict[str, Any]:
    return {
        "fold": fold.number,
        "training_start": fold.train_dates[0].date().isoformat(),
        "training_end": fold.train_dates[-1].date().isoformat(),
        "training_groups": len(fold.train_dates),
        "training_observations": len(fold.train.y),
        "purged_dates": [day.date().isoformat() for day in fold.purged_dates],
        "purged_group_count": len(fold.purged_dates),
        "validation_start": fold.validation_dates[0].date().isoformat(),
        "validation_end": fold.validation_dates[-1].date().isoformat(),
        "validation_groups": len(fold.validation_dates),
        "validation_observations": len(fold.valid.y),
        "train_latest_t_plus_6_exit": fold.purged_dates[-1].date().isoformat(),
        "training_target_exit_strictly_before_validation": True,
        "group_sizes": sorted(set(map(int, fold.valid.groups))),
    }


def _protected_files() -> list[Path]:
    """Only enumerate known development artifacts; never traverse round_5/6."""
    base = ROOT / "data" / "processed" / "ranking" / "lambdamart_artifacts"
    paths = [
        ROOT / "config" / "lambdamart.yaml",
        ROOT / "config" / "walk_forward_splits.json",
        ROOT / "data" / "processed" / "ranking" / "ranking_features.txt",
        ROOT / "pyproject.toml",
        ROOT / "docs" / "us03_findings.md",
        ROOT / "docs" / "us04_findings.md",
        ROOT / "docs" / "us04_final_methodology_audit.md",
        ROOT / "src" / "egx_mi" / "models" / "train_ranker.py",
        ROOT / "src" / "egx_mi" / "models" / "hyperparameter_search.py",
        ROOT / "src" / "egx_mi" / "models" / "optuna_tuning.py",
        ROOT / "src" / "egx_mi" / "evaluation" / "ranking_metrics.py",
        ROOT / "src" / "egx_mi" / "evaluation" / "walk_forward_splits.py",
        ROOT / "tests" / "models" / "test_train_ranker.py",
        ROOT / "tests" / "models" / "test_hyperparameter_search.py",
        ROOT / "tests" / "models" / "test_optuna_tuning.py",
        ROOT / "tests" / "evaluation" / "test_ranking_metrics.py",
        ROOT / "tests" / "evaluation" / "test_walk_forward_splits.py",
        base / "development_report.json",
        base / "freeze_manifest.json",
    ]
    directories = ["round_1", "round_2", "round_3", "round_4", "hyperparameter_search",
                   "optuna_search", "optuna_iteration_sensitivity", "internal_validation_experiment",
                   "development_history_audit"]
    for name in directories:
        directory = base / name
        if directory.exists():
            paths.extend(path for path in directory.rglob("*") if path.is_file())
    return sorted(set(path for path in paths if path.is_file()))


def artifact_snapshot() -> dict[str, str]:
    return {path.relative_to(ROOT).as_posix(): file_sha256(path) for path in _protected_files()}


def prepare_experiment(output_dir: Path = OUTPUT_DIR) -> tuple[dict[str, Any], dict[int, train_ranker.RankingData], dict[int, list[InnerFold]]]:
    """Preflight all rounds, refuse overwrite, and persist plan before any fit."""
    if output_dir.exists():
        raise FileExistsError(f"Nested validation output already exists; refusing overwrite: {output_dir}")
    cfg = train_ranker.load_config()
    if cfg["development_rounds"] != [1, 2, 3, 4] or cfg["expected_group_size"] != 15:
        raise ValueError("Nested validation requires the existing four R1-R4 15-company splits.")
    if cfg["objective"] != "lambdarank" or cfg["eval_at"] != [3]:
        raise ValueError("Nested validation requires LambdaMART with NDCG@3.")
    before = artifact_snapshot()
    feature_path = ROOT / cfg["feature_file"]
    if len([line for line in feature_path.read_text(encoding="utf-8").splitlines() if line.strip()]) != 157:
        raise ValueError("Authoritative feature list must contain exactly 157 columns.")
    outer_train: dict[int, train_ranker.RankingData] = {}
    folds_by_round: dict[int, list[InnerFold]] = {}
    for round_number in (1, 2, 3, 4):
        train = train_ranker.load_ranking_data(
            train_ranker.SPLIT_DIR / f"round_{round_number}" / "train.csv", feature_path, cfg)
        folds = build_inner_folds(train)
        outer_train[round_number] = train
        folds_by_round[round_number] = folds

    plan: dict[str, Any] = {
        "plan_version": PLAN_VERSION,
        "predeclared_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "R1-R4 development nested chronological selection; R5/R6 prohibited",
        "outer_rounds": [1, 2, 3, 4],
        "fold_design": "three expanding chronological folds per outer round; use latest 48 outer-training trading-date groups as three consecutive 16-date validation blocks; training is the earlier expanding prefix excluding six immediately preceding groups; verify t+6 target exits strictly before validation starts",
        "inner_fold_count_per_outer_round": N_INNER_FOLDS,
        "validation_groups_per_fold": VALIDATION_GROUPS,
        "purge_groups": PURGE_GROUPS,
        "trial_budget_per_outer_round": TRIALS_PER_OUTER_ROUND,
        "total_planned_trials": TRIALS_PER_OUTER_ROUND * 4,
        "total_planned_inner_model_fits": TRIALS_PER_OUTER_ROUND * 4 * N_INNER_FOLDS,
        "sampler": "Optuna TPESampler with n_startup_trials=10",
        "sampler_seeds": {str(k): v for k, v in SAMPLER_SEEDS.items()},
        "model_random_state": MODEL_SEED,
        "search_space": SEARCH_SPACE,
        "fixed_settings": {"objective": "lambdarank", "metric": "ndcg", "eval_at": [3],
                           "early_stopping_rounds": int(cfg["early_stopping_rounds"]),
                           "feature_count": 157, "label_column": "relevance_grade",
                           "label_range": [0, 4], "group_column": "trade_date", "group_size": 15,
                           "subsample_freq": 1},
        "selection_policy": "maximize arithmetic mean of the three inner validation NDCG@3 scores; exact objective ties choose the lower trial number; use the median of the three winning-fold best iterations (integral; no rounding needed)",
        "outer_validation_policy": "not loaded until selection and full outer-training refit are finalized for that round; used once for final evaluation only",
        "outer_validation_used_for_selection": False,
        "trial28_or_prior_winner_enqueued": False,
        "existing_outer_split_definitions_modified": False,
        "freeze_manifest_modified": False,
        "fold_boundaries": {str(r): [_fold_boundary(fold) for fold in folds] for r, folds in folds_by_round.items()},
        "outer_training_group_counts": {str(r): int(len(data.groups)) for r, data in outer_train.items()},
        "outer_training_hashes": {f"round_{r}/train.csv": file_sha256(train_ranker.SPLIT_DIR / f"round_{r}" / "train.csv") for r in range(1, 5)},
        "configuration_sha256": file_sha256(train_ranker.CONFIG_PATH),
        "feature_list_sha256": file_sha256(feature_path),
        "walk_forward_split_config_sha256": file_sha256(ROOT / "config" / "walk_forward_splits.json"),
        "pre_experiment_artifact_snapshot": before,
        "pre_experiment_artifact_snapshot_sha256": canonical_sha256(before),
    }
    output_dir.mkdir(parents=True, exist_ok=False)
    (output_dir / "experiment_plan.json").write_text(json.dumps(plan, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (output_dir / "inner_fold_definitions.json").write_text(json.dumps(plan["fold_boundaries"], indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return plan, outer_train, folds_by_round


def _load_prepared_experiment(output_dir: Path) -> tuple[dict[str, Any], dict[int, train_ranker.RankingData], dict[int, list[InnerFold]]]:
    """Resume only the untouched predeclared plan; refuse partial study outputs."""
    required = {"experiment_plan.json", "inner_fold_definitions.json"}
    existing = {path.name for path in output_dir.iterdir()}
    if not required.issubset(existing) or existing != required:
        raise FileExistsError("Prepared nested output contains results or unexpected files; refusing overwrite/resume.")
    plan = json.loads((output_dir / "experiment_plan.json").read_text(encoding="utf-8"))
    if plan.get("plan_version") != PLAN_VERSION or plan.get("freeze_manifest_modified") is not False:
        raise RuntimeError("Prepared experiment plan is missing or has an unsupported version.")
    if artifact_snapshot() != plan.get("pre_experiment_artifact_snapshot"):
        raise RuntimeError("Protected prior artifacts changed after the plan was written; refusing to start fits.")
    cfg = train_ranker.load_config()
    feature_path = ROOT / cfg["feature_file"]
    if (file_sha256(train_ranker.CONFIG_PATH) != plan.get("configuration_sha256") or
            file_sha256(feature_path) != plan.get("feature_list_sha256") or
            file_sha256(ROOT / "config" / "walk_forward_splits.json") != plan.get("walk_forward_split_config_sha256")):
        raise RuntimeError("Configuration, feature list, or outer split config changed after plan predeclaration.")
    outer_train: dict[int, train_ranker.RankingData] = {}
    folds_by_round: dict[int, list[InnerFold]] = {}
    for round_number in (1, 2, 3, 4):
        path = train_ranker.SPLIT_DIR / f"round_{round_number}" / "train.csv"
        expected_hash = plan["outer_training_hashes"][f"round_{round_number}/train.csv"]
        if file_sha256(path) != expected_hash:
            raise RuntimeError(f"R{round_number} outer training input changed after preflight.")
        train = train_ranker.load_ranking_data(path, feature_path, cfg)
        folds = build_inner_folds(train)
        boundaries = [_fold_boundary(fold) for fold in folds]
        if boundaries != plan["fold_boundaries"][str(round_number)]:
            raise RuntimeError(f"R{round_number} inner fold definitions changed after predeclaration.")
        outer_train[round_number] = train
        folds_by_round[round_number] = folds
    return plan, outer_train, folds_by_round


def _run_study(round_number: int, cfg: dict[str, Any], folds: list[InnerFold], round_dir: Path) -> tuple[optuna.Study, list[dict[str, Any]], dict[str, Any]]:
    protocol = _study_protocol(round_number, [_fold_boundary(fold) for fold in folds], cfg)
    protocol["protocol_sha256"] = canonical_sha256(protocol)
    (round_dir / "study_protocol.json").write_text(json.dumps(protocol, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    db_path = round_dir / f"outer_round_{round_number}.sqlite3"
    sampler = optuna.samplers.TPESampler(seed=SAMPLER_SEEDS[round_number], n_startup_trials=10)
    study = optuna.create_study(study_name=f"us04_nested_outer_round_{round_number}",
                                storage=f"sqlite:///{db_path.resolve().as_posix()}",
                                sampler=sampler, pruner=optuna.pruners.NopPruner(), direction="maximize")

    def objective(trial: optuna.Trial) -> float:
        params = suggest_parameters(trial)
        fold_results = []
        try:
            for fold in folds:
                model = _ranker_for_params(cfg, params)
                _, record = _fit_inner(model, fold, cfg)
                fold_results.append(record)
                trial.set_user_attr("fold_results", fold_results)
        except Exception as exc:
            trial.set_user_attr("fold_results", fold_results)
            trial.set_user_attr("error", f"{type(exc).__name__}: {exc}")
            raise
        objective_value = float(statistics.mean(row["inner_validation_ndcg_at_3"] for row in fold_results))
        trial.set_user_attr("objective_definition", "arithmetic mean of exactly three custom inner-fold NDCG@3 values")
        trial.set_user_attr("mean_inner_ndcg_at_3", objective_value)
        return objective_value

    study.optimize(objective, n_trials=TRIALS_PER_OUTER_ROUND, n_jobs=1,
                   catch=(Exception,), gc_after_trial=True, show_progress_bar=False)
    records: list[dict[str, Any]] = []
    for trial in study.trials:
        records.append({
            "trial_number": trial.number,
            "state": trial.state.name,
            "objective_mean_inner_ndcg_at_3": trial.value,
            "parameters": trial.params,
            "fold_results": trial.user_attrs.get("fold_results", []),
            "error": trial.user_attrs.get("error"),
        })
    (round_dir / "trials.json").write_text(json.dumps(records, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    flat = []
    for record in records:
        if not record["fold_results"]:
            flat.append({"trial_number": record["trial_number"], "state": record["state"],
                         "objective_mean_inner_ndcg_at_3": record["objective_mean_inner_ndcg_at_3"],
                         "error": record["error"]})
        for fold in record["fold_results"]:
            flat.append({"trial_number": record["trial_number"], "state": record["state"],
                         "objective_mean_inner_ndcg_at_3": record["objective_mean_inner_ndcg_at_3"],
                         **{key: value for key, value in fold.items() if key != "validation_history"},
                         "validation_history": json.dumps(fold["validation_history"], separators=(",", ":"))})
    pd.DataFrame(flat).to_csv(round_dir / "trial_fold_results.csv", index=False)
    complete = [trial for trial in study.trials if trial.state == optuna.trial.TrialState.COMPLETE and trial.value is not None]
    if not complete:
        raise RuntimeError(f"Outer R{round_number} has no completed Optuna trials; inspect saved failures.")
    winner = max(complete, key=lambda trial: (float(trial.value), -trial.number))
    if len(winner.user_attrs.get("fold_results", [])) != N_INNER_FOLDS:
        raise RuntimeError("Winning trial lacks three complete inner-fold records.")
    expected_mean = statistics.mean(float(row["inner_validation_ndcg_at_3"]) for row in winner.user_attrs["fold_results"])
    if not math.isclose(float(winner.value), expected_mean, rel_tol=1e-12, abs_tol=1e-12):
        raise RuntimeError("Optuna objective does not equal the arithmetic mean of the three fold scores.")
    if winner.number != study.best_trial.number:
        raise RuntimeError("Deterministic trial-number tie policy conflicts with Optuna's best trial.")
    median, selected_iteration_count = selected_iteration(
        [int(row["best_iteration"]) for row in winner.user_attrs["fold_results"]])
    winner_result = {
        "outer_round": round_number,
        "study_name": study.study_name,
        "trial_budget": TRIALS_PER_OUTER_ROUND,
        "complete_trials": len(complete),
        "failed_trials": len(study.trials) - len(complete),
        "winning_trial_number": winner.number,
        "winning_inner_mean_ndcg_at_3": float(winner.value),
        "winning_inner_fold_results": winner.user_attrs["fold_results"],
        "selected_hyperparameters": winner.params,
        "winning_fold_best_iterations": [int(row["best_iteration"]) for row in winner.user_attrs["fold_results"]],
        "median_best_iteration_raw": median,
        "selected_iteration_count_half_up": selected_iteration_count,
        "selection_policy": protocol["selection_policy"],
        "protocol_sha256": protocol["protocol_sha256"],
    }
    (round_dir / "winning_configuration.json").write_text(json.dumps(winner_result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return study, records, winner_result


def run_nested_validation(output_dir: Path = OUTPUT_DIR) -> dict[str, Any]:
    """Run preflight, four independent inner studies, refits, and outer scoring."""
    if output_dir.exists():
        plan, outer_train, folds_by_round = _load_prepared_experiment(output_dir)
    else:
        plan, outer_train, folds_by_round = prepare_experiment(output_dir)
    cfg = train_ranker.load_config()
    feature_path = ROOT / cfg["feature_file"]
    outer_results: list[dict[str, Any]] = []
    for round_number in (1, 2, 3, 4):
        round_dir = output_dir / f"outer_round_{round_number}"
        round_dir.mkdir()
        study, trial_records, winner = _run_study(round_number, cfg, folds_by_round[round_number], round_dir)
        # No outer validation object/path is opened before this point.
        train = outer_train[round_number]
        refit = _ranker_for_params(cfg, winner["selected_hyperparameters"], winner["selected_iteration_count_half_up"])
        refit.fit(train.X, train.y, group=train.groups)
        actual_iterations = int(refit.booster_.current_iteration())
        tree_count = int(refit.booster_.num_trees())
        if actual_iterations != winner["selected_iteration_count_half_up"] or tree_count != actual_iterations:
            raise RuntimeError("Outer refit did not use exactly the selected fixed iteration count.")
        refit.booster_.save_model(str(round_dir / "refit_model.txt"), num_iteration=actual_iterations)
        importance = pd.DataFrame({
            "feature": train.features,
            "importance_gain": refit.booster_.feature_importance(importance_type="gain", iteration=actual_iterations),
            "importance_split": refit.booster_.feature_importance(importance_type="split", iteration=actual_iterations),
        }).sort_values(["importance_gain", "feature"], ascending=[False, True])
        importance.to_csv(round_dir / "feature_importance.csv", index=False)

        valid_path = train_ranker.SPLIT_DIR / f"round_{round_number}" / "validation.csv"
        outer_valid = train_ranker.load_ranking_data(valid_path, feature_path, cfg)
        if not len(outer_valid.groups) or not np.all(outer_valid.groups == 15):
            raise RuntimeError("Outer validation group sizes are invalid.")
        predictions = refit.predict(outer_valid.X, num_iteration=actual_iterations)
        metrics = {f"ndcg_at_{k}": ndcg_at_k(outer_valid.y, predictions, outer_valid.groups, k=k) for k in (3, 5, 10)}
        pred_frame = outer_valid.frame[["trade_date", "instrument", "relevance_grade"]].copy()
        if "company_id" in outer_valid.frame:
            pred_frame.insert(2, "company_id", outer_valid.frame["company_id"].to_numpy())
        pred_frame["prediction"] = predictions
        pred_frame["selected_iteration_count"] = actual_iterations
        pred_frame.to_csv(round_dir / "outer_validation_predictions.csv", index=False)
        result = {
            **{key: value for key, value in winner.items() if key != "winning_inner_fold_results"},
            "outer_train_observations": int(len(train.y)),
            "outer_train_groups": int(len(train.groups)),
            "refit_current_iteration": actual_iterations,
            "refit_tree_count": tree_count,
            "outer_validation_observations": int(len(outer_valid.y)),
            "outer_validation_groups": int(len(outer_valid.groups)),
            "outer_validation_group_sizes": sorted(set(map(int, outer_valid.groups))),
            "outer_validation_ndcg_at_3": metrics["ndcg_at_3"],
            "outer_validation_ndcg_at_5": metrics["ndcg_at_5"],
            "outer_validation_ndcg_at_10": metrics["ndcg_at_10"],
            "outer_validation_sha256_after_selection": file_sha256(valid_path),
            "outer_validation_passed_to_any_fit": False,
        }
        (round_dir / "outer_validation_metrics.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        outer_results.append(result)

    scores3 = [row["outer_validation_ndcg_at_3"] for row in outer_results]
    aggregate = {
        "round_results": outer_results,
        "mean_outer_validation_ndcg_at_3": statistics.mean(scores3),
        "population_sd_outer_validation_ndcg_at_3": statistics.pstdev(scores3),
        "mean_outer_validation_ndcg_at_5": statistics.mean(row["outer_validation_ndcg_at_5"] for row in outer_results),
        "mean_outer_validation_ndcg_at_10": statistics.mean(row["outer_validation_ndcg_at_10"] for row in outer_results),
        "warning": "Outer validation is not a fully independent final estimate: earlier development experiments already examined R1-R4 and influenced methodology decisions.",
    }
    (output_dir / "outer_validation_summary.json").write_text(json.dumps(aggregate, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    pd.DataFrame(outer_results).drop(columns=["winning_inner_fold_results"], errors="ignore").to_csv(output_dir / "outer_validation_summary.csv", index=False)
    after = artifact_snapshot()
    if after != plan["pre_experiment_artifact_snapshot"]:
        raise RuntimeError("A protected pre-existing experiment artifact changed during nested validation.")
    reproducibility = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "python": sys.version,
        "platform": platform.platform(),
        "packages": {name: _version(name) for name in ("optuna", "lightgbm", "pandas", "numpy", "PyYAML", "scikit-learn")},
        "lambdamart_config_sha256": file_sha256(train_ranker.CONFIG_PATH),
        "walk_forward_split_config_sha256": file_sha256(ROOT / "config" / "walk_forward_splits.json"),
        "feature_list_sha256": file_sha256(feature_path),
        "outer_train_hashes": plan["outer_training_hashes"],
        "outer_validation_hashes": {f"round_{r}/validation.csv": outer_results[r - 1]["outer_validation_sha256_after_selection"] for r in range(1, 5)},
        "pre_existing_artifact_snapshot_sha256": plan["pre_experiment_artifact_snapshot_sha256"],
        "pre_existing_artifacts_unchanged": True,
        "lockbox_csv_contents_accessed": [],
        "lockbox_predictions_or_metrics_accessed": False,
        "outer_validation_used_for_selection_or_fit": False,
        "manifest_modified_or_approved": False,
        "refit_iteration_counts_verified": True,
        "fold_group_maturity_checks_passed": True,
    }
    (output_dir / "reproducibility.json").write_text(json.dumps(reproducibility, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return {"plan": plan, "rounds": outer_results, "aggregate": aggregate, "reproducibility": reproducibility}


def lockbox_selection_protocol(round_number: int, cfg: dict[str, Any]) -> dict[str, Any]:
    """Return the frozen, round-specific selector protocol for R5 or R6."""
    if round_number not in (5, 6):
        raise ValueError("Lockbox selection is only defined for rounds 5 and 6.")
    protocol = {
        "plan_version": PLAN_VERSION,
        "outer_round": round_number,
        "study_name": f"us04_nested_outer_round_{round_number}",
        "sampler": "Optuna TPESampler",
        "sampler_seed": SAMPLER_SEEDS[round_number],
        "sampler_startup_trials": 10,
        "trial_budget": TRIALS_PER_OUTER_ROUND,
        "direction": "maximize",
        "objective": "arithmetic mean of exactly three inner-fold custom NDCG@3 values",
        "early_stopping_metric": "LightGBM NDCG@3; inner validation only",
        "early_stopping_rounds": int(cfg["early_stopping_rounds"]),
        "fold_design": "three expanding chronological folds; latest 48 outer-training groups partitioned into consecutive 16-group validation blocks; purge six immediately preceding groups before each fold training prefix",
        "selection_policy": "maximize mean inner-fold NDCG@3; exact ties choose lower trial number; selected iteration is median winning-fold best iteration",
        "search_space": SEARCH_SPACE,
        "model_seed": MODEL_SEED,
        "outer_validation_used_for_selection": False,
    }
    protocol["protocol_sha256"] = canonical_sha256(protocol)
    return protocol


def _version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "not-installed"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()
    result = run_nested_validation(args.output_dir)
    print(json.dumps(result["aggregate"], indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
