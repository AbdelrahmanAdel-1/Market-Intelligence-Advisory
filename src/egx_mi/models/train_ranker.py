"""US-04 LightGBM LambdaMART development and guarded lockbox workflows."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import statistics
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
import yaml

from egx_mi.config import ROOT
from egx_mi.evaluation.ranking_metrics import ndcg_at_k

CONFIG_PATH = ROOT / "config" / "lambdamart.yaml"
SPLIT_DIR = ROOT / "data" / "processed" / "ranking" / "splits"
FREEZE_SCHEMA_VERSION = "us04-freeze-decision-v1"
NESTED_FREEZE_SCHEMA_VERSION = "us04-nested-freeze-decision-v1"
NESTED_ARTIFACT_DIR = ROOT / "data" / "processed" / "ranking" / "lambdamart_artifacts" / "nested_validation"
NESTED_PROPOSAL_PATH = NESTED_ARTIFACT_DIR / "freeze_manifest.proposed.json"
_LOCKBOX_TEST_ACCESS_TOKEN = object()
ID_AND_TARGET_METADATA = {
    "company_id", "instrument", "trade_date", "relevance_grade", "daily_adjusted_return",
    "volatility_20d", "volatility_floor_p20", "adjusted_volatility", "forward_return_5d",
    "risk_adjusted_return", "target_entry_date", "target_exit_date", "LABEL0",
}


@dataclass
class RankingData:
    frame: pd.DataFrame
    features: list[str]
    X: pd.DataFrame
    y: np.ndarray
    groups: np.ndarray


def load_config(path: Path = CONFIG_PATH) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_sha256(value: dict) -> str:
    """Hash canonical UTF-8 JSON, independent of whitespace and key ordering."""
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _is_lockbox_test_path(csv_path: Path | str) -> bool:
    """Identify lockbox paths after resolving relative paths and symlink aliases."""
    try:
        canonical_path = Path(csv_path).resolve(strict=False)
    except (OSError, RuntimeError, ValueError) as exc:
        raise RuntimeError("Could not canonicalize ranking CSV path; data access is prohibited.") from exc
    parts = [part.casefold() for part in canonical_path.parts]
    return len(parts) >= 2 and parts[-1] == "test.csv" and parts[-2] in {"round_5", "round_6"}


def load_ranking_data(
    csv_path: Path,
    feature_path: Path | None = None,
    config: dict | None = None,
    *,
    config_path: Path | None = None,
    manifest_path: Path | None = None,
    approved_freeze_decision_sha256: str | None = None,
    _lockbox_access_token: object | None = None,
) -> RankingData:
    """Read and validate a ranking segment; group rows are sorted and contiguous."""
    config_path = config_path or CONFIG_PATH
    if _is_lockbox_test_path(csv_path):
        validate_freeze(config_path, manifest_path, approved_freeze_decision_sha256)
        if _lockbox_access_token is not _LOCKBOX_TEST_ACCESS_TOKEN:
            raise RuntimeError("Lockbox test data may only be read by the guarded nested workflow after both refits.")
    cfg = config or load_config(config_path)
    feature_path = feature_path or (ROOT / cfg["feature_file"])
    features = [line.strip() for line in feature_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(features) != 157 or len(set(features)) != 157:
        raise ValueError(f"Expected exactly 157 unique authoritative features, found {len(features)}.")
    if ID_AND_TARGET_METADATA.intersection(features):
        raise ValueError("Feature whitelist contains identifier or target metadata columns.")
    frame = pd.read_csv(csv_path)
    required = {"trade_date", "instrument", cfg["label_column"], *features}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")
    if frame["trade_date"].isna().any() or frame["instrument"].isna().any():
        raise ValueError("Missing date or instrument identifier.")
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="raise").dt.normalize()
    frame["instrument"] = frame["instrument"].astype(str)
    frame = frame.sort_values(["trade_date", "instrument"], kind="mergesort").reset_index(drop=True)
    if frame.duplicated(["trade_date", "instrument"]).any():
        raise ValueError("Duplicate company/date observations.")
    if "company_id" in frame and frame.duplicated(["trade_date", "company_id"]).any():
        raise ValueError("Duplicate company/date observations.")
    if frame[cfg["label_column"]].isna().any():
        raise ValueError("Missing relevance labels.")
    numeric_y = pd.to_numeric(frame[cfg["label_column"]], errors="raise")
    if not np.equal(numeric_y, np.floor(numeric_y)).all() or not numeric_y.between(cfg["label_min"], cfg["label_max"]).all():
        raise ValueError("Relevance labels must be integers in the configured range 0–4.")
    sizes = frame.groupby("trade_date", sort=True).size().to_numpy(dtype=int)
    if not len(sizes) or not np.all(sizes == cfg["expected_group_size"]):
        raise ValueError(f"Every date must contain exactly {cfg['expected_group_size']} observations.")
    X = frame.loc[:, features].apply(pd.to_numeric, errors="raise")
    # LightGBM consumes NaN directly; no imputation is performed.
    return RankingData(frame, features, X, numeric_y.to_numpy(dtype=int), sizes)


def _ranker(cfg: dict, n_estimators: int | None = None) -> lgb.LGBMRanker:
    hp = {key: value for key, value in cfg["hyperparameters"].items() if key != "num_leaves_selection"}
    hp["n_estimators"] = n_estimators if n_estimators is not None else hp["n_estimators"]
    return lgb.LGBMRanker(objective=cfg["objective"], metric=cfg["metric"], **hp)


def _fit_development_model(model: lgb.LGBMRanker, train: RankingData,
                           valid: RankingData, cfg: dict) -> lgb.LGBMRanker:
    """Fit with validation-only early stopping; never used by lockbox."""
    model.fit(train.X, train.y, group=train.groups,
              eval_X=valid.X.to_numpy(), eval_y=valid.y, eval_group=[valid.groups],
              eval_at=cfg["eval_at"], callbacks=[lgb.early_stopping(cfg["early_stopping_rounds"], verbose=False)])
    return model


def _validation_history(model: lgb.LGBMRanker) -> tuple[str, list[float]]:
    """Return the single validation NDCG@3 series collected by LightGBM."""
    results = model.evals_result_
    matching = [(dataset, values["ndcg@3"]) for dataset, values in results.items()
                if "ndcg@3" in values]
    if len(matching) != 1:
        raise RuntimeError(f"Expected one NDCG@3 validation history, found {len(matching)}.")
    dataset, values = matching[0]
    return dataset, [float(value) for value in values]


def _development_validation_history(model: lgb.LGBMRanker, round_number: int) -> list[dict]:
    """Format the full evaluation trace without changing normal run artifacts."""
    _, values = _validation_history(model)
    best_iteration = int(model.best_iteration_)
    if not 1 <= best_iteration <= len(values):
        raise RuntimeError("LightGBM best_iteration_ is outside the recorded validation history.")
    best_score = float(values[best_iteration - 1])
    return [{"round": round_number, "iteration": iteration, "training_iteration": iteration,
             "validation_ndcg_at_3": score, "best_iteration": best_iteration,
             "best_validation_score": best_score}
            for iteration, score in enumerate(values, start=1)]


def _feature_importance(booster, features: list[str], best_iteration: int) -> pd.DataFrame:
    """Compute importance only over the same prefix saved as the best model."""
    return pd.DataFrame({
        "feature": features,
        "importance_gain": booster.feature_importance(importance_type="gain", iteration=best_iteration),
        "importance_split": booster.feature_importance(importance_type="split", iteration=best_iteration),
    })


def collect_development_histories(
    config_path: Path = CONFIG_PATH,
    split_dir: Path = SPLIT_DIR,
    output_path: Path | None = None,
) -> list[dict]:
    """Re-fit development rounds only to recover per-iteration traces.

    Writes a new history artifact and deliberately does not overwrite existing
    models, predictions, per-round metrics, report, or freeze manifest.
    """
    cfg = load_config(config_path)
    output_path = output_path or (ROOT / cfg["output_dir"] / "development_history_audit" / "validation_history.csv")
    feature_path = ROOT / cfg["feature_file"]
    rows: list[dict] = []
    for round_number in cfg["development_rounds"]:
        train = load_ranking_data(split_dir / f"round_{round_number}" / "train.csv", feature_path, cfg)
        valid = load_ranking_data(split_dir / f"round_{round_number}" / "validation.csv", feature_path, cfg)
        model = _ranker(cfg)
        _fit_development_model(model, train, valid, cfg)
        rows.extend(_development_validation_history(model, round_number))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=["round", "iteration", "training_iteration", "validation_ndcg_at_3",
                                "best_iteration", "best_validation_score"]).to_csv(output_path, index=False)
    return rows


def _freeze_decision(cfg: dict, config_path: Path, feature_path: Path, summary: dict) -> dict:
    rounds = summary["rounds"]
    selected = int(statistics.median(int(row["best_iteration"]) for row in rounds))
    if selected != int(summary["proposed_fixed_iteration_count"]):
        raise ValueError("Proposed iteration count must equal the development median best iteration.")
    return {
        "schema_version": FREEZE_SCHEMA_VERSION,
        "configuration_sha256": sha256_file(config_path),
        "feature_list_sha256": sha256_file(feature_path),
        "selected_iteration_count": selected,
        "objective": cfg["objective"],
        "relevance_labels": {"column": cfg["label_column"], "minimum": cfg["label_min"],
                             "maximum": cfg["label_max"], "integer": True},
        "training_procedure": {
            "version": cfg["training_procedure_version"],
            "development_rounds": list(cfg["development_rounds"]),
            "lockbox_rounds": list(cfg["lockbox_rounds"]),
            "early_stopping_rounds": int(cfg["early_stopping_rounds"]),
            "validation_metric": cfg["metric"],
            "validation_cutoff": list(cfg["eval_at"]),
        },
        "development_model_selection": {
            "criterion": "median_best_iteration_across_development_rounds_1_to_4",
            "selected_hyperparameter_rationale": cfg["hyperparameters"]["num_leaves_selection"],
            "development_round_results": rounds,
            "mean_validation_ndcg_at_3": float(summary["mean_validation_ndcg_at_3"]),
            "std_validation_ndcg_at_3_population": float(summary["std_validation_ndcg_at_3"]),
            "median_best_iteration": selected,
        },
    }


def build_proposed_manifest(cfg: dict, config_path: Path, feature_path: Path, summary: dict) -> dict:
    decision = _freeze_decision(cfg, config_path, feature_path, summary)
    return {
        "approved": False,
        "status": "proposed_pending_human_approval",
        "configuration_sha256": decision["configuration_sha256"],
        "feature_list_sha256": decision["feature_list_sha256"],
        "selected_iteration_count": decision["selected_iteration_count"],
        "objective": decision["objective"],
        "relevance_labels": decision["relevance_labels"],
        "training_procedure_version": cfg["training_procedure_version"],
        "development_round_results": summary["rounds"],
        "development_model_selection": decision["development_model_selection"],
        "freeze_decision": decision,
        "freeze_decision_sha256": canonical_sha256(decision),
        "freeze_timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }


def write_proposed_manifest(cfg: dict, config_path: Path, feature_path: Path,
                            summary: dict, manifest_path: Path) -> dict:
    """Write (or refresh) an explicitly unapproved proposed manifest."""
    manifest = build_proposed_manifest(cfg, config_path, feature_path, summary)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return manifest


def _nested_implementation_hashes() -> dict[str, str]:
    paths = {
        "train_ranker": ROOT / "src" / "egx_mi" / "models" / "train_ranker.py",
        "nested_validation": ROOT / "src" / "egx_mi" / "models" / "nested_validation.py",
        "ranking_metrics": ROOT / "src" / "egx_mi" / "evaluation" / "ranking_metrics.py",
        "walk_forward_splits": ROOT / "src" / "egx_mi" / "evaluation" / "walk_forward_splits.py",
    }
    return {name: sha256_file(path) for name, path in paths.items()}


def _validated_nested_development_evidence(
    cfg: dict, config_path: Path, feature_path: Path, split_config_path: Path,
    artifact_dir: Path,
) -> tuple[dict, dict[str, dict]]:
    """Validate and hash saved R1-R4 nested evidence without fitting models."""
    from egx_mi.models import nested_validation as nested

    plan_path = artifact_dir / "experiment_plan.json"
    summary_path = artifact_dir / "outer_validation_summary.json"
    if not plan_path.is_file() or not summary_path.is_file():
        raise RuntimeError("Nested development plan/summary is missing; cannot propose a freeze.")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    expected_seeds = {str(round_number): nested.SAMPLER_SEEDS[round_number] for round_number in (1, 2, 3, 4)}
    current_hashes = {
        "configuration_sha256": sha256_file(config_path),
        "feature_list_sha256": sha256_file(feature_path),
        "walk_forward_split_config_sha256": sha256_file(split_config_path),
    }
    expected_plan = {
        "plan_version": nested.PLAN_VERSION,
        "outer_rounds": [1, 2, 3, 4],
        "inner_fold_count_per_outer_round": 3,
        "validation_groups_per_fold": 16,
        "purge_groups": 6,
        "trial_budget_per_outer_round": 30,
        "total_planned_trials": 120,
        "sampler": "Optuna TPESampler with n_startup_trials=10",
        "model_random_state": nested.MODEL_SEED,
        "sampler_seeds": expected_seeds,
        "search_space": nested.SEARCH_SPACE,
        **current_hashes,
    }
    for key, expected in expected_plan.items():
        if plan.get(key) != expected:
            raise RuntimeError(f"Nested development plan has an invalid {key}.")
    if plan.get("outer_validation_used_for_selection") is not False:
        raise RuntimeError("Nested plan does not attest that outer validation was excluded from selection.")
    fixed = plan.get("fixed_settings", {})
    if (fixed.get("early_stopping_rounds") != int(cfg["early_stopping_rounds"]) or
            fixed.get("objective") != cfg["objective"] or fixed.get("metric") != cfg["metric"] or
            fixed.get("eval_at") != cfg["eval_at"] or fixed.get("feature_count") != 157 or
            fixed.get("group_size") != cfg["expected_group_size"] or fixed.get("group_column") != cfg["group_column"]):
        raise RuntimeError("Nested plan has invalid early-stopping settings or scope.")
    results = summary.get("round_results")
    if not isinstance(results, list) or [row.get("outer_round") for row in results] != [1, 2, 3, 4]:
        raise RuntimeError("Nested summary must contain exactly R1-R4 in order.")
    if summary.get("warning") is None:
        raise RuntimeError("Nested summary is missing its historical outer-validation limitation.")

    decisions: dict[str, dict] = {}
    for result in results:
        round_number = result["outer_round"]
        round_dir = artifact_dir / f"outer_round_{round_number}"
        protocol_path = round_dir / "study_protocol.json"
        winner_path = round_dir / "winning_configuration.json"
        if not protocol_path.is_file() or not winner_path.is_file():
            raise RuntimeError(f"Nested R{round_number} protocol or winning configuration is missing.")
        protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
        protocol_digest = protocol.pop("protocol_sha256", None)
        if protocol_digest != nested.canonical_sha256(protocol):
            raise RuntimeError(f"Nested R{round_number} protocol digest is invalid.")
        protocol["protocol_sha256"] = protocol_digest
        winner = json.loads(winner_path.read_text(encoding="utf-8"))
        if (protocol.get("outer_round") != round_number or protocol.get("trial_budget") != 30 or
                protocol.get("sampler_seed") != nested.SAMPLER_SEEDS[round_number] or
                protocol.get("sampler") != "Optuna TPESampler" or
                protocol.get("sampler_startup_trials") != 10 or
                protocol.get("direction") != "maximize" or
                protocol.get("objective") != "arithmetic mean of exactly three inner-fold custom NDCG@3 values" or
                protocol.get("early_stopping_metric") != "LightGBM NDCG@3; inner validation only" or
                protocol.get("early_stopping_rounds") != int(cfg["early_stopping_rounds"]) or
                protocol.get("search_space") != nested.SEARCH_SPACE or
                protocol.get("model_seed") != nested.MODEL_SEED or
                protocol.get("outer_validation_used_for_selection") is not False or
                protocol.get("fold_design") is None):
            raise RuntimeError(f"Nested R{round_number} protocol does not match the frozen procedure.")
        if (result.get("trial_budget") != 30 or result.get("complete_trials") != 30 or
                result.get("failed_trials") != 0 or result.get("outer_validation_passed_to_any_fit") is not False):
            raise RuntimeError(f"Nested R{round_number} does not have 30 successful trials or clean outer isolation.")
        fold_results = winner.get("winning_inner_fold_results")
        if not isinstance(fold_results, list) or len(fold_results) != 3:
            raise RuntimeError(f"Nested R{round_number} winner must contain three fold records.")
        iterations = []
        scores = []
        fold_decisions = []
        for fold_index, fold in enumerate(fold_results, start=1):
            iteration = fold.get("best_iteration")
            history = fold.get("validation_history")
            score = fold.get("inner_validation_ndcg_at_3")
            if (fold.get("fold") != fold_index or type(iteration) is not int or iteration < 1 or
                    fold.get("validation_groups") != 16 or fold.get("purged_groups") != 6 or
                    not isinstance(history, list) or len(history) < iteration or
                    not isinstance(score, (int, float)) or not math.isfinite(score) or not 0 <= score <= 1 or
                    not math.isclose(float(history[iteration - 1]), float(score), rel_tol=1e-12, abs_tol=1e-12)):
                raise RuntimeError(f"Nested R{round_number} fold {fold_index} evidence is invalid.")
            iterations.append(iteration)
            scores.append(float(score))
            fold_decisions.append({key: fold[key] for key in (
                "fold", "best_iteration", "inner_validation_ndcg_at_3", "inner_validation_ndcg_at_5",
                "inner_validation_ndcg_at_10", "train_groups", "validation_groups", "purged_groups",
                "validation_history_length")})
        expected_mean = statistics.mean(scores)
        selected_iteration = int(statistics.median(iterations))
        if (not math.isclose(float(winner.get("winning_inner_mean_ndcg_at_3", math.nan)), expected_mean,
                             rel_tol=1e-12, abs_tol=1e-12) or
                winner.get("winning_fold_best_iterations") != iterations or
                winner.get("selected_iteration_count_half_up") != selected_iteration or
                result.get("selected_iteration_count_half_up") != selected_iteration or
                result.get("winning_trial_number") != winner.get("winning_trial_number") or
                result.get("selected_hyperparameters") != winner.get("selected_hyperparameters") or
                result.get("refit_current_iteration") != selected_iteration or
                result.get("refit_tree_count") != selected_iteration):
            raise RuntimeError(f"Nested R{round_number} winner aggregate is inconsistent with its folds.")
        artifact_files = [
            protocol_path, winner_path, round_dir / f"outer_round_{round_number}.sqlite3",
            round_dir / "trials.json", round_dir / "trial_fold_results.csv", round_dir / "refit_model.txt",
            round_dir / "feature_importance.csv", round_dir / "outer_validation_metrics.json",
            round_dir / "outer_validation_predictions.csv",
        ]
        if any(not path.is_file() for path in artifact_files):
            raise RuntimeError(f"Nested R{round_number} is missing one or more required persisted artifacts.")
        if winner.get("protocol_sha256") != protocol_digest or result.get("protocol_sha256") != protocol_digest:
            raise RuntimeError(f"Nested R{round_number} protocol hash references do not match.")
        decisions[str(round_number)] = {
            "winning_trial_number": int(winner["winning_trial_number"]),
            "winning_inner_mean_ndcg_at_3": expected_mean,
            "selected_hyperparameters": winner["selected_hyperparameters"],
            "inner_fold_results": fold_decisions,
            "winning_fold_best_iterations": iterations,
            "selected_iteration_count": selected_iteration,
            "protocol_sha256": protocol_digest,
            "artifact_sha256": {path.name: sha256_file(path) for path in artifact_files},
        }
    historical_snapshot = plan.get("pre_experiment_artifact_snapshot", {})
    historical_source_paths = [
        "src/egx_mi/models/train_ranker.py",
        "src/egx_mi/models/nested_validation.py",
        "src/egx_mi/evaluation/ranking_metrics.py",
        "src/egx_mi/evaluation/walk_forward_splits.py",
    ]
    return {"plan_sha256": sha256_file(plan_path), "summary_sha256": sha256_file(summary_path),
            "pre_experiment_artifact_snapshot_sha256": plan["pre_experiment_artifact_snapshot_sha256"],
            "historical_implementation_hashes_from_pre_experiment_snapshot": {
                name: historical_snapshot.get(name) for name in historical_source_paths},
            "rounds": decisions}, summary


def build_nested_freeze_decision(
    cfg: dict, config_path: Path = CONFIG_PATH, feature_path: Path | None = None,
    split_config_path: Path | None = None, artifact_dir: Path = NESTED_ARTIFACT_DIR,
) -> dict:
    """Create a complete canonical decision from saved R1-R4 nested evidence."""
    from egx_mi.models import nested_validation as nested

    feature_path = feature_path or (ROOT / cfg["feature_file"])
    split_config_path = split_config_path or (ROOT / "config" / "walk_forward_splits.json")
    evidence, summary = _validated_nested_development_evidence(
        cfg, config_path, feature_path, split_config_path, artifact_dir)
    return {
        "schema_version": NESTED_FREEZE_SCHEMA_VERSION,
        "model": {"library": "lightgbm", "estimator": "LGBMRanker", "objective": cfg["objective"],
                  "metric": cfg["metric"], "eval_at": list(cfg["eval_at"]), "feature_count": 157,
                  "feature_set": "Alpha158EGX",
                  "feature_list_sha256": sha256_file(feature_path),
                  "label": {"column": cfg["label_column"], "minimum": cfg["label_min"],
                            "maximum": cfg["label_max"], "integer": True},
                  "ranking_group": {"column": cfg["group_column"], "size": cfg["expected_group_size"]}},
        "integrity": {"configuration_sha256": sha256_file(config_path),
                      "feature_list_sha256": sha256_file(feature_path),
                      "walk_forward_split_config_sha256": sha256_file(split_config_path),
                      "implementation_sha256": _nested_implementation_hashes(),
                      "development_evidence": evidence},
        "methodology": {
            "version": "us04-nested-independent-round-selection-v1",
            "outer_development_rounds": [1, 2, 3, 4],
            "lockbox_rounds": [5, 6],
            "independent_selection_per_round": True,
            "sampler": "Optuna TPESampler",
            "trial_budget_per_round": nested.TRIALS_PER_OUTER_ROUND,
            "sampler_startup_trials": 10,
            "sampler_seeds_by_round": {str(k): v for k, v in nested.SAMPLER_SEEDS.items()},
            "model_random_state": nested.MODEL_SEED,
            "pruner": "Optuna NopPruner",
            "search_space": nested.SEARCH_SPACE,
            "inner_fold_count": nested.N_INNER_FOLDS,
            "fold_design": "expanding chronological; latest 48 eligible outer-training date groups partitioned into three consecutive 16-group validation blocks",
            "validation_groups_per_fold": nested.VALIDATION_GROUPS,
            "purge_sessions": nested.PURGE_GROUPS,
            "maturity_rule": "training target exit dates strictly before validation start; purge six complete trading-date groups",
            "group_size": cfg["expected_group_size"],
            "objective": "arithmetic mean of exactly three inner-validation NDCG@3 scores",
            "selection_tie_break": "lower Optuna trial number",
            "iteration_policy": "median winning-configuration inner-fold best iteration; three values yield integer median",
            "early_stopping_rounds": int(cfg["early_stopping_rounds"]),
            "early_stopping_scope": "corresponding inner validation fold only",
            "refit_policy": "fresh model fit on complete round training window at selected fixed iteration count; no outer/test data passed to fit",
            "test_access_policy": "all round-specific selection and refits complete before either test CSV is read",
            "split_config_compatibility_note": (
                "The existing walk-forward freeze metadata's shared-configuration wording means the same "
                "frozen selection/training procedure for both lockbox rounds; selected hyperparameters and "
                "iteration counts remain independently derived from each round's training data."),
            "outer_validation_historical_limitation": summary["warning"],
        },
        "development_round_decisions": evidence["rounds"],
    }


def build_nested_proposed_manifest(cfg: dict, config_path: Path = CONFIG_PATH,
                                   feature_path: Path | None = None,
                                   split_config_path: Path | None = None,
                                   artifact_dir: Path = NESTED_ARTIFACT_DIR) -> dict:
    decision = build_nested_freeze_decision(cfg, config_path, feature_path, split_config_path, artifact_dir)
    return {"approved": False, "status": "proposed_pending_human_approval",
            "schema_version": NESTED_FREEZE_SCHEMA_VERSION,
            "configuration_sha256": decision["integrity"]["configuration_sha256"],
            "feature_list_sha256": decision["integrity"]["feature_list_sha256"],
            "walk_forward_split_config_sha256": decision["integrity"]["walk_forward_split_config_sha256"],
            "freeze_decision": decision, "freeze_decision_sha256": canonical_sha256(decision),
            "freeze_timestamp_utc": datetime.now(timezone.utc).isoformat()}


def write_nested_proposed_manifest(cfg: dict, output_path: Path = NESTED_PROPOSAL_PATH,
                                   config_path: Path = CONFIG_PATH,
                                   artifact_dir: Path = NESTED_ARTIFACT_DIR) -> dict:
    """Write a new unapproved nested proposal without replacing any prior manifest."""
    manifest = build_nested_proposed_manifest(cfg, config_path, artifact_dir=artifact_dir)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(manifest, stream, indent=2, allow_nan=False)
        stream.write("\n")
    return manifest


def train_development(config_path: Path = CONFIG_PATH, split_dir: Path = SPLIT_DIR,
                      output_dir: Path | None = None) -> dict:
    cfg = load_config(config_path)
    output_dir = output_dir or (ROOT / cfg["output_dir"])
    output_dir.mkdir(parents=True, exist_ok=True)
    feature_path = ROOT / cfg["feature_file"]
    rows = []
    round_results = []
    for round_number in cfg["development_rounds"]:
        train = load_ranking_data(split_dir / f"round_{round_number}" / "train.csv", feature_path, cfg)
        valid = load_ranking_data(split_dir / f"round_{round_number}" / "validation.csv", feature_path, cfg)
        model = _ranker(cfg)
        _fit_development_model(model, train, valid, cfg)
        pred = model.predict(valid.X, num_iteration=model.best_iteration_)
        ndcg = ndcg_at_k(valid.y, pred, valid.groups, k=3)
        round_dir = output_dir / f"round_{round_number}"
        round_dir.mkdir(parents=True, exist_ok=True)
        model.booster_.save_model(str(round_dir / "model.txt"), num_iteration=model.best_iteration_)
        val_output = valid.frame[["trade_date", "instrument", cfg["label_column"]]].copy()
        val_output["prediction"] = pred
        val_output.to_csv(round_dir / "validation_predictions.csv", index=False)
        importance = _feature_importance(model.booster_, train.features, model.best_iteration_)
        importance.sort_values(["importance_gain", "feature"], ascending=[False, True]).to_csv(round_dir / "feature_importance.csv", index=False)
        result = {"round": round_number, "best_iteration": int(model.best_iteration_), "validation_ndcg_at_3": ndcg,
                  "validation_observations": len(valid.y), "validation_groups": len(valid.groups)}
        (round_dir / "metrics.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        round_results.append(result)
    iterations = [r["best_iteration"] for r in round_results]
    summary = {"rounds": round_results, "mean_validation_ndcg_at_3": statistics.mean(r["validation_ndcg_at_3"] for r in round_results),
               "std_validation_ndcg_at_3": statistics.pstdev(r["validation_ndcg_at_3"] for r in round_results),
               "median_best_iteration": int(statistics.median(iterations)),
               "proposed_fixed_iteration_count": int(statistics.median(iterations)),
               "configuration_sha256": sha256_file(config_path), "feature_list_sha256": sha256_file(feature_path)}
    (output_dir / "development_report.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def propose_nested_freeze(output_path: Path = NESTED_PROPOSAL_PATH,
                          config_path: Path = CONFIG_PATH,
                          artifact_dir: Path = NESTED_ARTIFACT_DIR) -> dict:
    """Generate a nested freeze proposal from saved evidence; performs no training."""
    return write_nested_proposed_manifest(load_config(config_path), output_path, config_path, artifact_dir)


def validate_freeze(
    config_path: Path = CONFIG_PATH,
    manifest_path: Path | None = None,
    approved_freeze_decision_sha256: str | None = None,
) -> tuple[dict, dict]:
    cfg = load_config(config_path)
    manifest_path = manifest_path or (ROOT / cfg["lockbox_manifest"])
    if not manifest_path.exists():
        raise RuntimeError("Freeze manifest is missing; lockbox data access is prohibited.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("approved") is not True or manifest.get("status") != "approved":
        raise RuntimeError("Freeze manifest is not explicitly approved; lockbox data access is prohibited.")
    decision = manifest.get("freeze_decision")
    if not isinstance(decision, dict):
        raise RuntimeError("Freeze decision is missing; lockbox data access is prohibited.")
    feature_path = ROOT / cfg["feature_file"]
    split_config_path = ROOT / "config" / "walk_forward_splits.json"
    if not feature_path.is_file() or not split_config_path.is_file():
        raise RuntimeError("A required feature/split integrity file is missing; lockbox data access is prohibited.")
    actual = sha256_file(config_path)
    actual_feature_hash = sha256_file(feature_path)
    actual_split_hash = sha256_file(split_config_path)
    if manifest.get("schema_version") != NESTED_FREEZE_SCHEMA_VERSION or decision.get("schema_version") != NESTED_FREEZE_SCHEMA_VERSION:
        raise RuntimeError("Freeze decision is missing or has an unsupported nested schema; lockbox data access is prohibited.")
    if manifest.get("configuration_sha256") != actual or decision.get("integrity", {}).get("configuration_sha256") != actual:
        raise RuntimeError("Frozen configuration hash mismatch; lockbox data access is prohibited.")
    if manifest.get("feature_list_sha256") != actual_feature_hash or decision.get("integrity", {}).get("feature_list_sha256") != actual_feature_hash:
        raise RuntimeError("Frozen feature-list hash mismatch; lockbox data access is prohibited.")
    if (manifest.get("walk_forward_split_config_sha256") != actual_split_hash or
            decision.get("integrity", {}).get("walk_forward_split_config_sha256") != actual_split_hash):
        raise RuntimeError("Frozen walk-forward split configuration hash mismatch; lockbox data access is prohibited.")
    if manifest.get("freeze_decision_sha256") != canonical_sha256(decision):
        raise RuntimeError("Freeze decision hash mismatch; lockbox data access is prohibited.")
    if (not isinstance(approved_freeze_decision_sha256, str) or
            re.fullmatch(r"[0-9a-fA-F]{64}", approved_freeze_decision_sha256) is None):
        raise RuntimeError("Trusted approval record is missing or invalid; lockbox data access is prohibited.")
    actual_decision_hash = canonical_sha256(decision)
    if approved_freeze_decision_sha256.lower() != actual_decision_hash:
        raise RuntimeError("Trusted approval hash does not match the freeze decision; lockbox data access is prohibited.")
    expected = build_nested_freeze_decision(cfg, config_path, feature_path, split_config_path, NESTED_ARTIFACT_DIR)
    if decision != expected:
        raise RuntimeError("Freeze decision does not match current methodology or validated R1-R4 evidence.")
    return cfg, manifest


def run_lockbox(config_path: Path = CONFIG_PATH, split_dir: Path = SPLIT_DIR,
                output_dir: Path | None = None, manifest_path: Path | None = None,
                approved_freeze_decision_sha256: str | None = None) -> list[dict]:
    # Approval and all hashes/evidence are validated before reading any lockbox segment.
    cfg, manifest = validate_freeze(config_path, manifest_path, approved_freeze_decision_sha256)
    del manifest  # The signed decision validates the protocol; round choices are training-derived.
    output_dir = output_dir or (ROOT / cfg["output_dir"] / "nested_lockbox_execution")
    if output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite lockbox artifacts at {output_dir}.")
    feature_path = ROOT / cfg["feature_file"]
    from egx_mi.models import nested_validation as nested

    # Phase 1: independently select and refit both rounds using only their
    # training files. No test path is even constructed in this phase.
    prepared: dict[int, tuple[Any, dict]] = {}
    for round_number in (5, 6):
        round_dir = output_dir / f"round_{round_number}"
        round_dir.mkdir(parents=True, exist_ok=False)
        train = load_ranking_data(split_dir / f"round_{round_number}" / "train.csv", feature_path, cfg,
                                  config_path=config_path, manifest_path=manifest_path)
        folds = nested.build_inner_folds(train)
        _, _, winner = nested._run_study(round_number, cfg, folds, round_dir)
        if winner.get("complete_trials") != 30 or winner.get("failed_trials") != 0:
            raise RuntimeError(f"Lockbox R{round_number} requires 30 completed trials with no failed runs.")
        selected_iterations = winner.get("selected_iteration_count_half_up")
        if type(selected_iterations) is not int or selected_iterations < 1:
            raise RuntimeError(f"Lockbox R{round_number} selected an invalid iteration count.")
        model = nested._ranker_for_params(cfg, winner["selected_hyperparameters"], selected_iterations)
        model.fit(train.X, train.y, group=train.groups)
        if (int(model.booster_.current_iteration()) != selected_iterations or
                int(model.booster_.num_trees()) != selected_iterations):
            raise RuntimeError(f"Lockbox R{round_number} refit did not use its selected iteration count.")
        model.booster_.save_model(str(round_dir / "refit_model.txt"), num_iteration=selected_iterations)
        importance = pd.DataFrame({
            "feature": train.features,
            "importance_gain": model.booster_.feature_importance(importance_type="gain", iteration=selected_iterations),
            "importance_split": model.booster_.feature_importance(importance_type="split", iteration=selected_iterations),
        }).sort_values(["importance_gain", "feature"], ascending=[False, True])
        importance.to_csv(round_dir / "feature_importance.csv", index=False)
        round_configuration = {
            "round": round_number,
            "objective": cfg["objective"],
            "metric": cfg["metric"],
            "eval_at": list(cfg["eval_at"]),
            "feature_list_sha256": sha256_file(feature_path),
            "selected_hyperparameters": winner["selected_hyperparameters"],
            "selected_iteration_count": selected_iterations,
            "sampler_seed": nested.SAMPLER_SEEDS[round_number],
            "trial_budget": nested.TRIALS_PER_OUTER_ROUND,
            "winning_trial_number": winner["winning_trial_number"],
            "winning_fold_best_iterations": winner["winning_fold_best_iterations"],
        }
        selection_record = {"round": round_number, "sampler_seed": nested.SAMPLER_SEEDS[round_number],
                           "selected_hyperparameters": winner["selected_hyperparameters"],
                           "selected_iteration_count": selected_iterations,
                           "winning_trial_number": winner["winning_trial_number"],
                           "winning_inner_mean_ndcg_at_3": winner["winning_inner_mean_ndcg_at_3"],
                           "winning_fold_best_iterations": winner["winning_fold_best_iterations"],
                           "inner_validation_results": winner["winning_inner_fold_results"],
                           "outer_or_test_data_used_for_selection_or_fit": False,
                           "refit_training_groups": int(len(train.groups)),
                           "refit_observations": int(len(train.y)),
                           "selected_configuration": round_configuration,
                           "selected_configuration_sha256": canonical_sha256(round_configuration),
                           "refit_iteration_count": int(model.booster_.current_iteration())}
        (round_dir / "selection_and_refit.json").write_text(
            json.dumps(selection_record, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        prepared[round_number] = (model, selection_record)

    # Phase 2 begins only after both independent selectors and full-window
    # refits completed successfully. The generic loader rechecks approval
    # before each test CSV read.
    results = []
    for round_number in (5, 6):
        model, selection_record = prepared[round_number]
        test_path = split_dir / f"round_{round_number}" / "test.csv"
        test = load_ranking_data(test_path, feature_path, cfg, config_path=config_path,
                                 manifest_path=manifest_path,
                                 approved_freeze_decision_sha256=approved_freeze_decision_sha256,
                                 _lockbox_access_token=_LOCKBOX_TEST_ACCESS_TOKEN)
        selected_iterations = selection_record["selected_iteration_count"]
        pred = model.predict(test.X, num_iteration=selected_iterations)
        metrics = {f"test_ndcg_at_{k}": ndcg_at_k(test.y, pred, test.groups, k=k) for k in (3, 5, 10)}
        result = {**selection_record, **metrics,
                  "configuration_sha256": sha256_file(config_path),
                  "feature_list_sha256": sha256_file(feature_path),
                  "test_observations": len(test.y), "test_groups": len(test.groups),
                  "test_data_used_for_selection_or_fit": False}
        round_dir = output_dir / f"round_{round_number}"
        out = test.frame[["trade_date", "instrument", cfg["label_column"]]].copy()
        out["prediction"] = pred
        out.to_csv(round_dir / "test_predictions.csv", index=False)
        (round_dir / "lockbox_metrics.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        results.append(result)
    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("workflow", choices=["development", "development-history", "nested-proposal", "lockbox"])
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--proposal-output", type=Path, default=NESTED_PROPOSAL_PATH)
    parser.add_argument("--manifest", type=Path, help="Approved nested manifest path for lockbox execution")
    parser.add_argument("--approved-freeze-decision-sha256", help="Reviewer-supplied trusted approval hash; required for lockbox")
    args = parser.parse_args()
    if args.workflow == "development":
        results = train_development(args.config)
    elif args.workflow == "development-history":
        results = collect_development_histories(args.config)
    elif args.workflow == "nested-proposal":
        results = propose_nested_freeze(args.proposal_output, args.config)
    else:
        results = run_lockbox(args.config,
                              manifest_path=args.manifest,
                              approved_freeze_decision_sha256=args.approved_freeze_decision_sha256)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
