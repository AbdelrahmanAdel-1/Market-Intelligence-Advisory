"""Persistent Optuna TPE tuning for the US-04 R1-R4 LambdaMART workflow."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import math
import platform
import statistics
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import optuna
import pandas as pd

from egx_mi.config import ROOT
from egx_mi.evaluation.ranking_metrics import ndcg_at_k
from egx_mi.models import train_ranker

STUDY_NAME = "us04_lambdamart_optuna"
N_TRIALS = 50
SEED = 42
OUTPUT_DIR = ROOT / "data" / "processed" / "ranking" / "lambdamart_artifacts" / "optuna_search"
GRID_OUTPUT_DIR = ROOT / "data" / "processed" / "ranking" / "lambdamart_artifacts" / "hyperparameter_search"

SEARCH_SPACE = {
    "learning_rate": {"type": "float", "low": 0.01, "high": 0.05, "log": True},
    "num_leaves": {"type": "int", "low": 7, "high": 31, "constraint": "num_leaves <= 2 ** max_depth"},
    "max_depth": {"type": "int", "low": 3, "high": 8},
    "n_estimators": {"type": "int", "low": 100, "high": 700},
    "min_child_samples": {"type": "int", "low": 20, "high": 80},
    "feature_fraction": {"type": "float", "low": 0.6, "high": 1.0, "log": False},
    "bagging_fraction": {"type": "float", "low": 0.6, "high": 1.0, "log": False},
    "lambda_l1": {"type": "float", "low": 1e-3, "high": 10.0, "log": True},
    "lambda_l2": {"type": "float", "low": 1e-3, "high": 10.0, "log": True},
}


def _canonical_json_hash(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def _package_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "not-installed"


def _git_metadata() -> dict[str, Any]:
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                                capture_output=True, text=True).stdout.strip()
        status = subprocess.run(["git", "status", "--short"], cwd=ROOT, check=True,
                                capture_output=True, text=True).stdout.splitlines()
        return {"commit": commit, "working_tree_dirty": bool(status), "working_tree_status_lines": status}
    except (OSError, subprocess.CalledProcessError) as exc:
        return {"commit": None, "working_tree_dirty": None, "git_metadata_error": str(exc)}


def suggest_parameters(trial: optuna.Trial) -> dict[str, Any]:
    """Sample only the documented space; constrain leaves to depth feasibility."""
    max_depth = trial.suggest_int("max_depth", 3, 8)
    return {
        "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.05, log=True),
        "num_leaves": trial.suggest_int("num_leaves", 7, min(31, 2 ** max_depth)),
        "max_depth": max_depth,
        "n_estimators": trial.suggest_int("n_estimators", 100, 700),
        "min_child_samples": trial.suggest_int("min_child_samples", 20, 80),
        "feature_fraction": trial.suggest_float("feature_fraction", 0.6, 1.0),
        "bagging_fraction": trial.suggest_float("bagging_fraction", 0.6, 1.0),
        "lambda_l1": trial.suggest_float("lambda_l1", 1e-3, 10.0, log=True),
        "lambda_l2": trial.suggest_float("lambda_l2", 1e-3, 10.0, log=True),
    }


def build_trial_config(base_cfg: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    """Map Optuna names to LightGBM aliases while preserving fixed parameters."""
    cfg = dict(base_cfg)
    hp = dict(base_cfg["hyperparameters"])
    hp.pop("num_leaves_selection", None)
    for alias in ("colsample_bytree", "subsample", "reg_alpha", "reg_lambda"):
        hp.pop(alias, None)
    hp.update({
        "learning_rate": params["learning_rate"],
        "num_leaves": params["num_leaves"],
        "max_depth": params["max_depth"],
        "n_estimators": params["n_estimators"],
        "min_child_samples": params["min_child_samples"],
        "colsample_bytree": params["feature_fraction"],
        "subsample": params["bagging_fraction"],
        "subsample_freq": int(base_cfg["hyperparameters"]["subsample_freq"]),
        "reg_alpha": params["lambda_l1"],
        "reg_lambda": params["lambda_l2"],
        "random_state": SEED,
    })
    cfg["hyperparameters"] = hp
    return cfg


def calculate_round_metrics(valid: train_ranker.RankingData, predictions: np.ndarray) -> dict[str, float]:
    """Use the shared mean-per-daily-group metric implementation for all cutoffs."""
    return {f"ndcg_at_{k}": ndcg_at_k(valid.y, predictions, valid.groups, k=k) for k in (3, 5, 10)}


def mean_ndcg3_objective(round_results: list[dict[str, Any]]) -> float:
    """Require four independent R1-R4 scores and average them equally."""
    ordered = sorted(round_results, key=lambda row: row["round"])
    if [row["round"] for row in ordered] != [1, 2, 3, 4]:
        raise ValueError("Optuna objective requires exactly one score from each of R1-R4.")
    return float(statistics.mean(float(row["ndcg_at_3"]) for row in ordered))


def load_development_data(config_path: Path = train_ranker.CONFIG_PATH,
                          split_dir: Path = train_ranker.SPLIT_DIR) -> tuple[dict, dict[int, dict[str, Any]], dict[str, str]]:
    cfg = train_ranker.load_config(config_path)
    if cfg["development_rounds"] != [1, 2, 3, 4] or cfg["expected_group_size"] != 15:
        raise ValueError("Optuna requires the existing R1-R4 Option B 15-company daily grouping.")
    if cfg["hyperparameters"].get("random_state") != SEED:
        raise ValueError("The baseline random_state must remain 42 for this study.")
    feature_path = ROOT / cfg["feature_file"]
    round_data: dict[int, dict[str, Any]] = {}
    split_hashes: dict[str, str] = {}
    for round_number in (1, 2, 3, 4):
        round_data[round_number] = {}
        for segment in ("train", "validation"):
            path = split_dir / f"round_{round_number}" / f"{segment}.csv"
            split_hashes[f"round_{round_number}/{segment}.csv"] = train_ranker.sha256_file(path)
            round_data[round_number][segment] = train_ranker.load_ranking_data(path, feature_path, cfg)
    return cfg, round_data, split_hashes


def _study_protocol(cfg: dict, config_path: Path, feature_path: Path,
                    split_hashes: dict[str, str], target_trials: int) -> dict[str, Any]:
    fixed = dict(cfg["hyperparameters"])
    fixed.pop("num_leaves_selection", None)
    for key in ("learning_rate", "num_leaves", "min_child_samples", "reg_lambda", "n_estimators"):
        fixed.pop(key, None)
    for key in ("colsample_bytree", "subsample", "reg_alpha"):
        fixed.pop(key, None)
    return {
        "study_name": STUDY_NAME,
        "target_total_trials": target_trials,
        "sampler": "TPESampler",
        "sampler_seed": SEED,
        "pruner": "NopPruner; no partial-round pruning",
        "objective": cfg["objective"],
        "primary_objective": "mean validation NDCG@3 over independent R1-R4 round fits",
        "supplementary_metrics": ["NDCG@3", "NDCG@5", "NDCG@10"],
        "eval_at": [3],
        "early_stopping_rounds": cfg["early_stopping_rounds"],
        "development_rounds": [1, 2, 3, 4],
        "data_segments": [f"round_{r}/{s}.csv" for r in range(1, 5) for s in ("train", "validation")],
        "feature_count": 157,
        "feature_list_sha256": train_ranker.sha256_file(feature_path),
        "development_split_sha256": split_hashes,
        "base_configuration_sha256": train_ranker.sha256_file(config_path),
        "fixed_model_parameters": fixed,
        "search_space": SEARCH_SPACE,
        "num_leaves_depth_constraint": "7 <= num_leaves <= min(31, 2 ** max_depth)",
        "bagging_frequency": int(cfg["hyperparameters"]["subsample_freq"]),
        "missing_values": "native NaN; no imputation",
        "resumption": "SQLite study; preserve completed trial records and sample until total trial count reaches 50",
        "lockbox_restriction": "R5/R6 are never enumerated or loaded by this module.",
    }


def create_persistent_study(database_path: Path, sampler: optuna.samplers.BaseSampler | None = None,
                            study_name: str = STUDY_NAME) -> optuna.Study:
    """Create or reopen a single-objective SQLite study without dropping trials."""
    database_path.parent.mkdir(parents=True, exist_ok=True)
    if sampler is None:
        sampler = optuna.samplers.TPESampler(seed=SEED)
    storage_url = f"sqlite:///{database_path.resolve().as_posix()}"
    return optuna.create_study(study_name=study_name, storage=storage_url, sampler=sampler,
                               pruner=optuna.pruners.NopPruner(), direction="maximize",
                               load_if_exists=True)


def _objective_factory(cfg: dict, round_data: dict[int, dict[str, Any]]):
    def objective(trial: optuna.Trial) -> float:
        params = suggest_parameters(trial)
        trial_cfg = build_trial_config(cfg, params)
        round_results = []
        try:
            for round_number in (1, 2, 3, 4):
                train = round_data[round_number]["train"]
                valid = round_data[round_number]["validation"]
                model = train_ranker._ranker(trial_cfg)
                train_ranker._fit_development_model(model, train, valid, cfg)
                best_iteration = int(model.best_iteration_)
                if not 1 <= best_iteration <= int(params["n_estimators"]):
                    raise RuntimeError(f"Invalid best_iteration {best_iteration} for trial {trial.number} round {round_number}.")
                prediction = model.predict(valid.X, num_iteration=best_iteration)
                metrics = calculate_round_metrics(valid, prediction)
                round_results.append({
                    "round": round_number,
                    "best_iteration": best_iteration,
                    "best_validation_ndcg_at_3": metrics["ndcg_at_3"],
                    "ndcg_at_3": metrics["ndcg_at_3"],
                    "ndcg_at_5": metrics["ndcg_at_5"],
                    "ndcg_at_10": metrics["ndcg_at_10"],
                    "train_observations": int(len(train.y)),
                    "train_groups": int(len(train.groups)),
                    "validation_observations": int(len(valid.y)),
                    "validation_groups": int(len(valid.groups)),
                    "feature_count": len(train.features),
                    "validation_history_length": len(train_ranker._validation_history(model)[1]),
                })
                trial.set_user_attr("round_results", list(round_results))
                trial.report(statistics.mean(row["ndcg_at_3"] for row in round_results), step=round_number)
            objective_value = mean_ndcg3_objective(round_results)
            trial.set_user_attr("objective_definition", "arithmetic mean of R1-R4 custom mean-daily-group NDCG@3")
            trial.set_user_attr("failed", False)
            return float(objective_value)
        except Exception as exc:
            trial.set_user_attr("round_results", list(round_results))
            trial.set_user_attr("failed", True)
            trial.set_user_attr("error", f"{type(exc).__name__}: {exc}")
            raise
    return objective


def _trial_records(study: optuna.Study) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    trials = []
    round_metrics = []
    history = []
    for trial in sorted(study.trials, key=lambda item: item.number):
        state = trial.state.name
        record = {
            "number": trial.number,
            "state": state,
            "value": trial.value,
            "params": trial.params,
            "user_attrs": trial.user_attrs,
            "duration_seconds": trial.duration.total_seconds() if trial.duration else None,
            "datetime_start": trial.datetime_start.isoformat() if trial.datetime_start else None,
            "datetime_complete": trial.datetime_complete.isoformat() if trial.datetime_complete else None,
        }
        trials.append(record)
        history.append({"trial": trial.number, "state": state, "objective_mean_ndcg_at_3": trial.value})
        for result in trial.user_attrs.get("round_results", []):
            round_metrics.append({"trial": trial.number, **result, **trial.params, "trial_state": state})
    return trials, round_metrics, history


def _baseline_metrics(cfg: dict, round_data: dict[int, dict[str, Any]], artifacts_dir: Path) -> list[dict[str, Any]]:
    rows = []
    for round_number in (1, 2, 3, 4):
        valid = round_data[round_number]["validation"]
        prediction_path = artifacts_dir / f"round_{round_number}" / "validation_predictions.csv"
        saved = pd.read_csv(prediction_path)
        expected = valid.frame[["trade_date", "instrument", cfg["label_column"]]].reset_index(drop=True)
        saved_dates = pd.to_datetime(saved["trade_date"], errors="raise").dt.normalize()
        expected_dates = pd.to_datetime(expected["trade_date"], errors="raise").dt.normalize()
        aligned = (saved_dates.equals(expected_dates) and
                   saved["instrument"].astype(str).reset_index(drop=True).equals(
                       expected["instrument"].astype(str).reset_index(drop=True)) and
                   np.array_equal(pd.to_numeric(saved[cfg["label_column"]]).to_numpy(),
                                  pd.to_numeric(expected[cfg["label_column"]]).to_numpy()))
        if not aligned:
            raise ValueError(f"Baseline validation predictions do not align with R{round_number} validation rows.")
        metrics = calculate_round_metrics(valid, saved["prediction"].to_numpy(dtype=float))
        baseline_round = json.loads((artifacts_dir / f"round_{round_number}" / "metrics.json").read_text(encoding="utf-8"))
        rows.append({"round": round_number, "best_iteration": int(baseline_round["best_iteration"]), **metrics})
    return rows


def _grid_winner_metrics(cfg: dict, round_data: dict[int, dict[str, Any]], grid_winner_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    grid_artifact = json.loads(grid_winner_path.read_text(encoding="utf-8"))
    grid_winner = grid_artifact.get("winner", grid_artifact)
    if grid_winner.get("status") != "complete" or len(grid_winner.get("round_results", [])) != 4:
        raise ValueError("The saved grid-search winner is incomplete; cannot produce a three-way comparison.")
    grid_cfg = dict(cfg)
    grid_cfg["hyperparameters"] = dict(cfg["hyperparameters"])
    grid_cfg["hyperparameters"].update(grid_winner["hyperparameters"])
    rows = []
    for round_number in (1, 2, 3, 4):
        train = round_data[round_number]["train"]
        valid = round_data[round_number]["validation"]
        model = train_ranker._ranker(grid_cfg)
        train_ranker._fit_development_model(model, train, valid, cfg)
        best_iteration = int(model.best_iteration_)
        prediction = model.predict(valid.X, num_iteration=best_iteration)
        metrics = calculate_round_metrics(valid, prediction)
        rows.append({"round": round_number, "best_iteration": best_iteration, **metrics})
    return grid_winner, rows


def _aggregate_experiment(name: str, rounds: list[dict[str, Any]], params: dict[str, Any], source: str) -> dict[str, Any]:
    if len(rounds) != 4:
        raise ValueError(f"Comparison experiment {name} must provide exactly four round results.")
    return {
        "experiment": name,
        "source": source,
        "parameters": params,
        "rounds": sorted(rounds, key=lambda row: row["round"]),
        "mean_ndcg_at_3": statistics.mean(float(row["ndcg_at_3"]) for row in rounds),
        "population_std_ndcg_at_3": statistics.pstdev(float(row["ndcg_at_3"]) for row in rounds),
        "mean_ndcg_at_5": statistics.mean(float(row["ndcg_at_5"]) for row in rounds),
        "mean_ndcg_at_10": statistics.mean(float(row["ndcg_at_10"]) for row in rounds),
        "best_iterations": [int(row["best_iteration"]) for row in sorted(rounds, key=lambda row: row["round"])],
    }


def _comparison_report(comparisons: list[dict[str, Any]], best_average: str, best_consistency: str,
                       pareto: list[str], proposed_hash: str, best_trial_number: int) -> str:
    lines = [
        "# US-04 Baseline, Grid Search, and Optuna Comparison",
        "",
        "This comparison uses only the same R1-R4 validation periods and the shared `ndcg_at_k` definition (gain `2^grade - 1`, mean across daily ranking groups). It does not use or report lockbox metrics.",
        "",
        "## Aggregate comparison",
        "",
        "| Experiment | Mean NDCG@3 | Population SD NDCG@3 | Mean NDCG@5 | Mean NDCG@10 | Best iterations R1-R4 | Parameters |",
        "|---|---:|---:|---:|---:|---|---|",
    ]
    for item in comparisons:
        lines.append("| " + " | ".join([
            item["experiment"], f"{item['mean_ndcg_at_3']:.6f}", f"{item['population_std_ndcg_at_3']:.6f}",
            f"{item['mean_ndcg_at_5']:.6f}", f"{item['mean_ndcg_at_10']:.6f}",
            ", ".join(map(str, item["best_iterations"])),
            "`" + json.dumps(item["parameters"], sort_keys=True, separators=(",", ":")) + "`",
        ]) + " |")
    lines += ["", "## Round-level results", ""]
    lines.append("| Experiment | Round | Best iteration | NDCG@3 | NDCG@5 | NDCG@10 |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for item in comparisons:
        for row in item["rounds"]:
            lines.append(f"| {item['experiment']} | {row['round']} | {row['best_iteration']} | "
                         f"{row['ndcg_at_3']:.6f} | {row['ndcg_at_5']:.6f} | {row['ndcg_at_10']:.6f} |")
    lines += [
        "",
        "## Interpretation for human review",
        "",
        f"- Best average NDCG@3: **{best_average}**.",
        f"- Best consistency (lowest population standard deviation of R1-R4 NDCG@3): **{best_consistency}**.",
        f"- Pareto candidates on mean NDCG@3 versus its population SD: **{', '.join(pareto) if pareto else 'none'}**. There is no weighted composite score; these are trade-offs for review.",
        f"- The Optuna best objective belongs to trial {best_trial_number}. This does not automatically make it the final selected model.",
        "- Compare per-round values: a high mean can be driven by one period, and four validation blocks provide a small sample for stability claims.",
        "- The grid winner required four R1-R4 supplementary-metric refits because its saved search artifacts contain NDCG@3 but not validation predictions or NDCG@5/@10. Those refits are comparison-only and not counted as Optuna trials.",
        "- Baseline NDCG@5/@10 were computed from its already-saved R1-R4 validation predictions. No baseline files were overwritten.",
        "",
        "## Proposed configuration and freeze status",
        "",
        f"Canonical SHA-256 of `proposed_configuration.json`'s `configuration` object: `{proposed_hash}`. This is a proposal only. The existing freeze manifest was not changed or approved.",
        "",
        "## Limitations and reproducibility",
        "",
        "The SQLite study is persistent and can resume completed trial history. A seeded TPE sampler makes a fresh run reproducible for a fixed package/runtime; restarting a process without a serialized sampler state may change future suggestions even though completed trials remain. This implementation checkpoints sampler state and records the Optuna version. Pickle state must be treated as a trusted local artifact.",
        "",
        "No R5/R6 test CSV was loaded, and no lockbox evaluation was run.",
        "",
    ]
    return "\n".join(lines)


def _save_plots(study: optuna.Study, output_dir: Path) -> list[str]:
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        return []
    complete = [trial for trial in study.trials if trial.state == optuna.trial.TrialState.COMPLETE and trial.value is not None]
    if not complete:
        return []
    created = []
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.plot([trial.number for trial in complete], [trial.value for trial in complete], marker="o", linewidth=1)
    ax.set(xlabel="Trial number", ylabel="Mean validation NDCG@3", title="Optuna optimization history")
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    path = output_dir / "optimization_history.png"
    fig.savefig(path, dpi=150)
    plt.close(fig)
    created.append(path.name)

    try:
        importances = optuna.importance.get_param_importances(study)
        _atomic_json(output_dir / "parameter_importance.json", importances)
        fig, ax = plt.subplots(figsize=(7, 4.5))
        names = list(importances)
        ax.barh(names[::-1], [importances[name] for name in names[::-1]])
        ax.set(xlabel="Importance", title="Optuna parameter importance")
        fig.tight_layout()
        path = output_dir / "parameter_importance.png"
        fig.savefig(path, dpi=150)
        plt.close(fig)
        created.append(path.name)
    except (ValueError, RuntimeError, ImportError) as exc:
        _atomic_json(output_dir / "parameter_importance_unavailable.json", {"reason": str(exc)})

    param_names = list(SEARCH_SPACE)
    fig, axes = plt.subplots(3, 3, figsize=(12, 10))
    for ax, name in zip(axes.flat, param_names):
        xs = [trial.params[name] for trial in complete if name in trial.params]
        ys = [trial.value for trial in complete if name in trial.params]
        ax.scatter(xs, ys, s=18, alpha=0.7)
        ax.set(xlabel=name, ylabel="Mean NDCG@3")
        if name in {"learning_rate", "lambda_l1", "lambda_l2"}:
            ax.set_xscale("log")
    for ax in axes.flat[len(param_names):]:
        ax.set_visible(False)
    fig.suptitle("Hyperparameter relationships")
    fig.tight_layout()
    path = output_dir / "parameter_relationships.png"
    fig.savefig(path, dpi=150)
    plt.close(fig)
    created.append(path.name)
    return created


def run_optuna_search(config_path: Path = train_ranker.CONFIG_PATH,
                      split_dir: Path = train_ranker.SPLIT_DIR,
                      output_dir: Path = OUTPUT_DIR,
                      n_trials: int = N_TRIALS) -> dict[str, Any]:
    cfg = train_ranker.load_config(config_path)
    if cfg["objective"] != "lambdarank" or cfg["metric"] != "ndcg" or cfg["eval_at"] != [3]:
        raise ValueError("Optuna must preserve the existing LambdaMART NDCG@3 development objective.")
    if int(cfg["hyperparameters"].get("subsample_freq", 0)) <= 0:
        raise ValueError("bagging_fraction tuning requires a nonzero subsample_freq.")
    feature_path = ROOT / cfg["feature_file"]
    cfg, round_data, split_hashes = load_development_data(config_path, split_dir)
    protocol = _study_protocol(cfg, config_path, feature_path, split_hashes, n_trials)
    protocol_hash = _canonical_json_hash(protocol)
    output_dir.mkdir(parents=True, exist_ok=True)
    _atomic_json(output_dir / "search_space.json", {**protocol, "protocol_sha256": protocol_hash})
    database_path = output_dir / "study.sqlite3"
    sampler_state_path = output_dir / "tpe_sampler.pkl"
    sampler_meta_path = output_dir / "tpe_sampler_metadata.json"
    sampler = None
    if sampler_state_path.exists() and sampler_meta_path.exists():
        sampler_meta = json.loads(sampler_meta_path.read_text(encoding="utf-8"))
        if (sampler_meta.get("optuna_version") == optuna.__version__ and
                sampler_meta.get("seed") == SEED and sampler_meta.get("protocol_sha256") == protocol_hash):
            import pickle
            with sampler_state_path.open("rb") as stream:
                sampler = pickle.load(stream)
            if not isinstance(sampler, optuna.samplers.TPESampler):
                raise RuntimeError("Persisted Optuna sampler state is not a TPESampler.")
    study = create_persistent_study(database_path, sampler=sampler)
    old_protocol = study.user_attrs.get("protocol_sha256")
    if old_protocol is not None and old_protocol != protocol_hash:
        raise RuntimeError("Existing SQLite study uses a different search protocol; refusing to mix trials.")
    if old_protocol is None and study.trials:
        raise RuntimeError("Existing SQLite study has trials but no protocol attestation; refusing unsafe resume.")
    study.set_user_attr("protocol_sha256", protocol_hash)
    study.set_user_attr("protocol", protocol)
    if sampler is None:
        sampler = study.sampler
    remaining = max(0, n_trials - len(study.trials))

    def checkpoint_sampler(_study: optuna.Study, _trial: optuna.trial.FrozenTrial) -> None:
        import pickle
        temporary = sampler_state_path.with_suffix(".pkl.tmp")
        with temporary.open("wb") as stream:
            pickle.dump(sampler, stream, protocol=pickle.HIGHEST_PROTOCOL)
        temporary.replace(sampler_state_path)
        _atomic_json(sampler_meta_path, {"optuna_version": optuna.__version__, "seed": SEED,
                                        "protocol_sha256": protocol_hash,
                                        "updated_at_utc": datetime.now(timezone.utc).isoformat()})

    if remaining:
        study.optimize(_objective_factory(cfg, round_data), n_trials=remaining, n_jobs=1,
                       catch=(Exception,), callbacks=[checkpoint_sampler], gc_after_trial=True)

    trials, round_metrics, history = _trial_records(study)
    completed = [trial for trial in study.trials
                 if trial.state == optuna.trial.TrialState.COMPLETE and trial.value is not None]
    states = {state.name: sum(trial.state == state for trial in study.trials)
              for state in (optuna.trial.TrialState.COMPLETE, optuna.trial.TrialState.FAIL,
                            optuna.trial.TrialState.PRUNED, optuna.trial.TrialState.RUNNING)}
    _atomic_json(output_dir / "trials.json", trials)
    _atomic_json(output_dir / "trial_round_metrics.json", round_metrics)
    _atomic_json(output_dir / "optimization_history.json", history)
    pd.DataFrame(trials).drop(columns=["user_attrs"], errors="ignore").to_csv(output_dir / "trials.csv", index=False)
    pd.DataFrame(round_metrics).to_csv(output_dir / "trial_round_metrics.csv", index=False)
    pd.DataFrame(history).to_csv(output_dir / "optimization_history.csv", index=False)

    if not completed:
        best_trial = None
        best_metrics = []
    else:
        best_trial = study.best_trial
        best_metrics = best_trial.user_attrs.get("round_results", [])
    best_params = dict(best_trial.params) if best_trial else None
    if best_trial and len(best_metrics) != 4:
        raise RuntimeError("Best Optuna trial is missing one or more independent round metrics.")

    completed_at = datetime.now(timezone.utc).isoformat()
    study_meta = {
        "study_name": STUDY_NAME,
        "storage_backend": "SQLite",
        "storage_file": str(database_path.relative_to(ROOT)),
        "direction": "maximize",
        "target_trial_count": n_trials,
        "trial_count_total": len(study.trials),
        "trial_states": {"complete": states["COMPLETE"], "failed": states["FAIL"],
                          "pruned": states["PRUNED"], "running": states["RUNNING"]},
        "best_trial_number": best_trial.number if best_trial else None,
        "best_objective_mean_ndcg_at_3": best_trial.value if best_trial else None,
        "best_params": best_params,
        "best_round_metrics": best_metrics,
        "protocol_sha256": protocol_hash,
        "created_or_resumed_at_utc": completed_at,
    }
    _atomic_json(output_dir / "best_trial.json", study_meta)

    comparison = []
    baseline_rows = _baseline_metrics(cfg, round_data, ROOT / cfg["output_dir"])
    baseline_params = {key: value for key, value in cfg["hyperparameters"].items()
                       if key != "num_leaves_selection"}
    comparison.append(_aggregate_experiment("Original baseline", baseline_rows, baseline_params,
                                             "saved R1-R4 validation predictions and per-round metrics"))

    grid_winner, grid_rows = _grid_winner_metrics(
        cfg, round_data, GRID_OUTPUT_DIR / "winning_configuration.json"
    )
    grid_refit_path = output_dir / "grid_winner_comparison_refits.json"
    _atomic_json(grid_refit_path, {"source_grid_winner": grid_winner, "comparison_only_round_refits": grid_rows})
    comparison.append(_aggregate_experiment("16-point grid winner", grid_rows, grid_winner["hyperparameters"],
                                             "saved grid winner parameters plus four separate R1-R4 refits for NDCG@5/@10"))

    if best_trial:
        comparison.append(_aggregate_experiment("Optuna best trial", best_metrics, best_params,
                                                 f"SQLite study trial {best_trial.number}"))
    best_average = max(comparison, key=lambda row: row["mean_ndcg_at_3"])["experiment"]
    best_consistency = min(comparison, key=lambda row: row["population_std_ndcg_at_3"])["experiment"]
    pareto = [candidate["experiment"] for candidate in comparison if not any(
        other["mean_ndcg_at_3"] >= candidate["mean_ndcg_at_3"] and
        other["population_std_ndcg_at_3"] <= candidate["population_std_ndcg_at_3"] and
        (other["mean_ndcg_at_3"] > candidate["mean_ndcg_at_3"] or
         other["population_std_ndcg_at_3"] < candidate["population_std_ndcg_at_3"])
        for other in comparison if other is not candidate
    )]
    _atomic_json(output_dir / "three_way_comparison.json", {
        "experiments": comparison,
        "best_average_ndcg_at_3": best_average,
        "best_consistency_lowest_ndcg_at_3_population_sd": best_consistency,
        "pareto_candidates_mean_ndcg_at_3_vs_population_sd": pareto,
        "human_selection_required": True,
    })

    proposed = None
    proposed_hash = None
    if best_trial:
        proposed_cfg = json.loads(json.dumps(cfg))
        proposed_cfg["hyperparameters"] = dict(cfg["hyperparameters"])
        hp = proposed_cfg["hyperparameters"]
        for key in ("colsample_bytree", "subsample", "reg_alpha", "reg_lambda", "num_leaves_selection"):
            hp.pop(key, None)
        hp.update({
            "learning_rate": best_params["learning_rate"], "num_leaves": best_params["num_leaves"],
            "max_depth": best_params["max_depth"], "n_estimators": best_params["n_estimators"],
            "min_child_samples": best_params["min_child_samples"],
            "colsample_bytree": best_params["feature_fraction"],
            "subsample": best_params["bagging_fraction"],
            "subsample_freq": int(cfg["hyperparameters"]["subsample_freq"]),
            "reg_alpha": best_params["lambda_l1"], "reg_lambda": best_params["lambda_l2"],
            "random_state": SEED,
        })
        median_iteration = statistics.median(int(row["best_iteration"]) for row in best_metrics)
        proposed_iteration = int(math.floor(median_iteration + 0.5))
        proposed_cfg["hyperparameters"]["n_estimators"] = proposed_iteration
        proposed = {"configuration": proposed_cfg,
                    "proposed_fixed_iteration_count": proposed_iteration,
                    "median_best_iteration_raw": median_iteration,
                    "source_trial": best_trial.number,
                    "search_trial_n_estimators_cap": best_params["n_estimators"],
                    "freeze_status": "proposed_not_approved"}
        proposed_hash = _canonical_json_hash(proposed_cfg)
        proposed["configuration_sha256_canonical_json"] = proposed_hash
        _atomic_json(output_dir / "proposed_configuration.json", proposed)

    reproducibility = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "python": sys.version,
        "platform": platform.platform(),
        "packages": {name: _package_version(name) for name in
                     ("optuna", "lightgbm", "pandas", "numpy", "PyYAML", "scikit-learn")},
        "repository": _git_metadata(),
        "study_name": STUDY_NAME,
        "sampler": "TPESampler(seed=42)",
        "storage": str(database_path.relative_to(ROOT)),
        "protocol_sha256": protocol_hash,
        "base_configuration_sha256": train_ranker.sha256_file(config_path),
        "feature_list_sha256": train_ranker.sha256_file(feature_path),
        "development_split_sha256": split_hashes,
        "development_segments_loaded": sorted(split_hashes),
        "r5_r6_test_files_read": [],
        "trial_states": study_meta["trial_states"],
        "proposed_configuration_sha256": proposed_hash,
        "freeze_manifest_modified": False,
    }
    _atomic_json(output_dir / "reproducibility.json", reproducibility)
    plots = _save_plots(study, output_dir)
    comparison_report = _comparison_report(comparison, best_average, best_consistency, pareto,
                                           proposed_hash or "not available",
                                           best_trial.number if best_trial else -1)
    search_report = [
        "# US-04 Optuna LambdaMART Search",
        "",
        f"Study `{STUDY_NAME}` completed/resumed with {len(study.trials)} total trials: {states['COMPLETE']} complete, {states['FAIL']} failed, {states['PRUNED']} pruned, {states['RUNNING']} running.",
        "",
        "## Method",
        "",
        "The objective is the arithmetic mean of custom NDCG@3 over four independent R1-R4 fits. Each round uses its existing training and validation CSVs, 15-stock daily groups, and validation-only 50-round early stopping. NDCG@3 drives early stopping and the trial objective; NDCG@5/@10 are supplementary. No random splits or pooled-round fit is used.",
        "",
        "The search space and all fixed settings are recorded in `search_space.json`. `bagging_fraction` maps to LightGBM `subsample` and uses the existing nonzero `subsample_freq=1`; `feature_fraction` maps to `colsample_bytree`; lambda L1/L2 map to `reg_alpha`/`reg_lambda`.",
        "",
        "## Best trial",
        "",
        f"Best trial: {best_trial.number if best_trial else 'none'}; objective mean NDCG@3: "
        f"{format(best_trial.value, '.8f') if best_trial else 'unavailable'}.",
        "",
        "```json",
        json.dumps({"params": best_params, "round_metrics": best_metrics}, indent=2, allow_nan=False),
        "```",
        "",
        f"Proposed configuration SHA-256: `{proposed_hash or 'not available'}`. No freeze approval or manifest update was performed.",
        "",
        "## Comparison report",
        "",
        "See `three_way_comparison.md` for baseline, grid-winner, and Optuna comparisons.",
        "",
        "## Plots",
        "",
        ", ".join(plots) if plots else "Plotting unavailable (matplotlib is not installed or there are no completed trials).",
        "",
        "## Safety and resume notes",
        "",
        "SQLite is the source of truth for trial history. Re-running the module adds trials only until the study reaches 50 total trials; it does not discard completed trials. It enumerates only R1-R4 train/validation paths. It never accesses R5/R6 test files or calls the lockbox workflow.",
        "",
        "The sampler checkpoint is a local pickle to preserve TPE RNG state across resumes. Load only trusted files from this experiment directory. No existing baseline, grid-search, split, prediction, report, or freeze artifacts are written by this module.",
        "",
        "Failed and pruned trials are retained in `trials.json`/`trials.csv`; round-level details and error attributes are exported in the accompanying artifacts.",
        "",
    ]
    (output_dir / "findings_report.md").write_text("\n".join(search_report), encoding="utf-8")
    (output_dir / "three_way_comparison.md").write_text(comparison_report, encoding="utf-8")
    return {"study": study_meta, "best_trial": best_trial, "comparison": comparison,
            "proposed_configuration": proposed, "plots": plots, "output_dir": output_dir}


if __name__ == "__main__":
    outcome = run_optuna_search()
    print(json.dumps({
        "study": outcome["study"],
        "best_trial_params": outcome["best_trial"].params if outcome["best_trial"] else None,
        "proposed_fixed_iteration_count": outcome["proposed_configuration"]["proposed_fixed_iteration_count"]
        if outcome["proposed_configuration"] else None,
        "output_dir": str(outcome["output_dir"]),
    }, indent=2, allow_nan=False))
