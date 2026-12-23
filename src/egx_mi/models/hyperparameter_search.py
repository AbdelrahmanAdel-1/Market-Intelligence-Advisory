"""Controlled R1-R4-only LambdaMART hyperparameter search.

Run with ``python -m egx_mi.models.hyperparameter_search``. All outputs are
isolated under lambdamart_artifacts/hyperparameter_search; existing model,
prediction, metric, report, history, split, and freeze files are not touched.
"""
from __future__ import annotations

import itertools
import json
import math
import platform
import statistics
import subprocess
import sys
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import pandas as pd

from egx_mi.config import ROOT
from egx_mi.models import train_ranker

OUTPUT_DIR = ROOT / "data" / "processed" / "ranking" / "lambdamart_artifacts" / "hyperparameter_search"
GRID = {
    "num_leaves": [7, 15],
    "learning_rate": [0.01, 0.03],
    "min_child_samples": [30, 50],
    "reg_lambda": [1, 5],
}
SELECTION_POLICY = {
    "primary": "highest mean validation NDCG@3 across R1-R4",
    "secondary": "lower population standard deviation of validation NDCG@3 across R1-R4",
    "tie_breaker": [
        "fewer num_leaves",
        "larger min_child_samples",
        "larger reg_lambda",
        "fewer median boosting iterations",
        "lexicographically smaller config_id if still tied",
    ],
    "proposed_iteration_count": "round the four-round median half-up to an integer LightGBM iteration count",
    "failed_configuration_policy": "A configuration is rankable only if all four round runs succeed; every failed run remains in results and is reported.",
}


def build_candidates(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Build the deterministic 16-candidate grid while preserving other params."""
    base = {key: value for key, value in cfg["hyperparameters"].items()
            if key != "num_leaves_selection"}
    candidates = []
    for leaves, learning_rate, child_samples, reg_lambda in itertools.product(
        GRID["num_leaves"], GRID["learning_rate"], GRID["min_child_samples"], GRID["reg_lambda"]
    ):
        params = dict(base)
        params.update({
            "num_leaves": leaves,
            "learning_rate": learning_rate,
            "min_child_samples": child_samples,
            "reg_lambda": reg_lambda,
        })
        config_id = (f"leaves{leaves:02d}_lr{learning_rate:.2f}_"
                     f"child{child_samples:02d}_lambda{reg_lambda}")
        candidates.append({"config_id": config_id, "hyperparameters": params})
    return candidates


def _run_id(config_id: str, round_number: int) -> str:
    return f"{config_id}_R{round_number}"


def _package_version(distribution: str) -> str:
    try:
        return version(distribution)
    except PackageNotFoundError:
        return "not-installed"


def _git_metadata() -> dict[str, Any]:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--short"], cwd=ROOT, check=True, capture_output=True, text=True
        ).stdout.splitlines()
        return {"commit": commit, "working_tree_dirty": bool(status),
                "working_tree_status_lines": status}
    except (OSError, subprocess.CalledProcessError) as exc:
        return {"commit": None, "working_tree_dirty": None, "git_metadata_error": str(exc)}


def _atomic_json(path: Path, value: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def _rank_key(row: dict[str, Any]) -> tuple:
    params = row["hyperparameters"]
    median_best = row["median_best_iteration"]
    return (
        -row["mean_validation_ndcg_at_3"],
        row["std_validation_ndcg_at_3_population"],
        params["num_leaves"],
        -params["min_child_samples"],
        -params["reg_lambda"],
        median_best,
        row["config_id"],
    )


def summarize_configurations(candidates: list[dict[str, Any]], run_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate all four round outcomes and rank only complete configurations."""
    summaries = []
    for candidate in candidates:
        config_runs = [result for result in run_results if result["config_id"] == candidate["config_id"]]
        successful = [result for result in config_runs if result["status"] == "success"]
        complete = len(config_runs) == 4 and len(successful) == 4
        summary: dict[str, Any] = {
            "config_id": candidate["config_id"],
            "hyperparameters": dict(candidate["hyperparameters"]),
            "status": "complete" if complete else "incomplete",
            "successful_rounds": len(successful),
            "failed_rounds": [result["round"] for result in config_runs if result["status"] != "success"],
            "round_results": [
                {"round": result["round"], "status": result["status"],
                 "best_iteration": result.get("best_iteration"),
                 "best_validation_ndcg_at_3": result.get("best_validation_ndcg_at_3"),
                 "error": result.get("error")}
                for result in sorted(config_runs, key=lambda item: item["round"])
            ],
        }
        if complete:
            scores = [float(result["best_validation_ndcg_at_3"]) for result in successful]
            iterations = [int(result["best_iteration"]) for result in successful]
            median = statistics.median(iterations)
            summary.update({
                "mean_validation_ndcg_at_3": statistics.mean(scores),
                "std_validation_ndcg_at_3_population": statistics.pstdev(scores),
                "median_best_iteration": median,
                "proposed_fixed_iteration_count": int(math.floor(median + 0.5)),
            })
        else:
            summary.update({"mean_validation_ndcg_at_3": None,
                            "std_validation_ndcg_at_3_population": None,
                            "median_best_iteration": None,
                            "proposed_fixed_iteration_count": None})
        summaries.append(summary)

    complete_rows = sorted((row for row in summaries if row["status"] == "complete"), key=_rank_key)
    for rank, row in enumerate(complete_rows, start=1):
        row["rank"] = rank
    for row in summaries:
        row.setdefault("rank", None)
    return sorted(summaries, key=lambda row: (row["rank"] is None, row["rank"] or 10_000, row["config_id"]))


def _write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str]) -> None:
    pd.DataFrame(rows, columns=columns).to_csv(path, index=False)


def _findings_report(plan: dict[str, Any], results: list[dict[str, Any]], summaries: list[dict[str, Any]]) -> str:
    ranked = [row for row in summaries if row["rank"] is not None]
    winner = ranked[0] if ranked else None
    failed = [row for row in results if row["status"] != "success"]
    lines = [
        "# US-04 LambdaMART Hyperparameter Search Findings",
        "",
        f"Search completed: {plan.get('completed_at_utc', 'not completed')}",
        "",
        "## Protocol fixed before execution",
        "",
        "Only development walk-forward rounds R1-R4 were used. Each of the 16 configurations was fit independently on each round's existing training split and evaluated on that round's validation split. LightGBM early stopping (50 rounds) used only that validation set. No R5/R6 test file was read.",
        "",
        "Selection policy was written to `search_config.json` before the first fit: highest four-round mean NDCG@3; then lowest population standard deviation; then simpler structure (fewer leaves, larger minimum child count, stronger L2 penalty, fewer median iterations); final deterministic config-id tie-break. Proposed iterations are the four-round median rounded half-up to the integer required by LightGBM.",
        "",
        "The grid varied only `num_leaves`, `learning_rate`, `min_child_samples`, and `reg_lambda`. Objective, NDCG@3, 157-feature whitelist, `relevance_grade`, trade-date grouping, seed, feature fraction, subsampling, maximum estimators, and remaining base settings came from the existing development configuration.",
        "",
        "## Ranked configuration results",
        "",
        "| Rank | Config | Leaves | Learning rate | Min child | L2 | R1 iter / NDCG@3 | R2 iter / NDCG@3 | R3 iter / NDCG@3 | R4 iter / NDCG@3 | Mean | Population SD | Median iter | Proposed iter | Status |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in summaries:
        hp = row["hyperparameters"]
        round_values = []
        by_round = {item["round"]: item for item in row["round_results"]}
        for round_number in range(1, 5):
            result = by_round.get(round_number, {})
            if result.get("status") == "success":
                round_values.append(f"{result['best_iteration']} / {result['best_validation_ndcg_at_3']:.6f}")
            else:
                round_values.append("FAILED")
        values = [
            row["rank"] if row["rank"] is not None else "—", row["config_id"],
            hp["num_leaves"], f"{hp['learning_rate']:.2f}", hp["min_child_samples"], hp["reg_lambda"],
            *round_values,
            f"{row['mean_validation_ndcg_at_3']:.6f}" if row["mean_validation_ndcg_at_3"] is not None else "—",
            f"{row['std_validation_ndcg_at_3_population']:.6f}" if row["std_validation_ndcg_at_3_population"] is not None else "—",
            row["median_best_iteration"] if row["median_best_iteration"] is not None else "—",
            row["proposed_fixed_iteration_count"] if row["proposed_fixed_iteration_count"] is not None else "—",
            row["status"],
        ]
        lines.append("| " + " | ".join(map(str, values)) + " |")

    lines += ["", "## Selection and recommendation", ""]
    if winner:
        lines += [
            f"Winner: **{winner['config_id']}**. Its mean validation NDCG@3 was {winner['mean_validation_ndcg_at_3']:.6f}, population standard deviation {winner['std_validation_ndcg_at_3_population']:.6f}, median best iteration {winner['median_best_iteration']}, and proposed fixed iteration count **{winner['proposed_fixed_iteration_count']}**.",
            "",
            "Replacing the current development configuration is a proposal for review, not an automatic update. No main config or freeze manifest was changed.",
        ]
    else:
        lines.append("No complete configuration was available; no winner can be recommended.")
    lines += ["", "## Failed runs", ""]
    if failed:
        for result in failed:
            lines.append(f"- {result['run_id']}: {result.get('error', 'unspecified error')}")
    else:
        lines.append("None.")
    lines += [
        "",
        "## Limitations",
        "",
        "This is a 16-point grid search, not a guarantee of a global optimum. Selection uses only four chronological development rounds; round-to-round variation remains material and the best mean may be sensitive to those windows. No lockbox estimate is reported. All 64 runs and any failures are retained in `run_results.json`; iteration-level validation traces are in `validation_histories.csv`.",
        "",
        "## Reproduction",
        "",
        "From the repository root with the documented model dependencies installed, run `python -m egx_mi.models.hyperparameter_search`. The program refuses to overwrite an existing search output directory. It reads only R1-R4 train/validation CSVs and writes only under `data/processed/ranking/lambdamart_artifacts/hyperparameter_search/`.",
        "",
    ]
    return "\n".join(lines)


def run_search(config_path: Path = train_ranker.CONFIG_PATH,
               split_dir: Path = train_ranker.SPLIT_DIR,
               output_dir: Path = OUTPUT_DIR) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite existing hyperparameter-search artifacts: {output_dir}")
    cfg = train_ranker.load_config(config_path)
    if cfg["development_rounds"] != [1, 2, 3, 4]:
        raise ValueError("Controlled search requires exactly development rounds R1-R4.")
    feature_path = ROOT / cfg["feature_file"]
    candidates = build_candidates(cfg)
    started = datetime.now(timezone.utc).isoformat()
    plan = {
        "schema_version": "us04-lambdamart-grid-search-v1",
        "selection_policy_locked_before_execution": True,
        "created_at_utc": started,
        "development_rounds": [1, 2, 3, 4],
        "round_split_files": [f"round_{round_number}/{segment}.csv"
                              for round_number in range(1, 5) for segment in ("train", "validation")],
        "grid": GRID,
        "candidate_count": len(candidates),
        "training_run_count_expected": len(candidates) * 4,
        "selection_policy": SELECTION_POLICY,
        "objective": cfg["objective"],
        "metric": cfg["metric"],
        "eval_at": cfg["eval_at"],
        "feature_list": cfg["feature_file"],
        "feature_count_expected": 157,
        "label": {"column": cfg["label_column"], "minimum": cfg["label_min"], "maximum": cfg["label_max"]},
        "group_column": cfg["group_column"],
        "expected_group_size": cfg["expected_group_size"],
        "early_stopping_rounds": cfg["early_stopping_rounds"],
        "fixed_parameters": {key: value for key, value in cfg["hyperparameters"].items()
                              if key not in GRID and key != "num_leaves_selection"},
        "candidates": candidates,
        "configuration_sha256": train_ranker.sha256_file(config_path),
        "feature_list_sha256": train_ranker.sha256_file(feature_path),
        "lockbox_policy": "R5/R6 test CSVs are not read or evaluated by this search.",
    }
    output_dir.mkdir(parents=True, exist_ok=False)
    _atomic_json(output_dir / "search_config.json", plan)

    # Read/cache only development files. Deliberately enumerate R1-R4 explicitly.
    round_data = {}
    split_hashes = {}
    for round_number in range(1, 5):
        round_data[round_number] = {}
        for segment in ("train", "validation"):
            path = split_dir / f"round_{round_number}" / f"{segment}.csv"
            split_hashes[f"round_{round_number}/{segment}.csv"] = train_ranker.sha256_file(path)
            round_data[round_number][segment] = train_ranker.load_ranking_data(path, feature_path, cfg)

    run_results = [
        {"run_id": _run_id(candidate["config_id"], round_number),
         "config_id": candidate["config_id"], "round": round_number, "status": "pending",
         "hyperparameters": dict(candidate["hyperparameters"])}
        for candidate in candidates for round_number in range(1, 5)
    ]
    _atomic_json(output_dir / "run_results.json", run_results)
    validation_histories: list[dict[str, Any]] = []
    metric_rows: list[dict[str, Any]] = []
    result_positions = {result["run_id"]: index for index, result in enumerate(run_results)}

    for candidate in candidates:
        candidate_cfg = dict(cfg)
        candidate_cfg["hyperparameters"] = dict(cfg["hyperparameters"])
        candidate_cfg["hyperparameters"].update(candidate["hyperparameters"])
        for round_number in range(1, 5):
            run_id = _run_id(candidate["config_id"], round_number)
            result = run_results[result_positions[run_id]]
            try:
                train = round_data[round_number]["train"]
                valid = round_data[round_number]["validation"]
                model = train_ranker._ranker(candidate_cfg)
                train_ranker._fit_development_model(model, train, valid, cfg)
                _, scores = train_ranker._validation_history(model)
                best_iteration = int(model.best_iteration_)
                if not 1 <= best_iteration <= len(scores):
                    raise RuntimeError("LightGBM best_iteration_ is outside the validation history.")
                best_score = float(scores[best_iteration - 1])
                history = train_ranker._development_validation_history(model, round_number)
                validation_histories.extend([{"run_id": run_id, "config_id": candidate["config_id"], **row}
                                             for row in history])
                result.update({
                    "status": "success",
                    "best_iteration": best_iteration,
                    "best_validation_ndcg_at_3": best_score,
                    "validation_history_length": len(scores),
                    "train_observations": len(train.y),
                    "train_groups": len(train.groups),
                    "validation_observations": len(valid.y),
                    "validation_groups": len(valid.groups),
                })
                metric_rows.append({
                    "run_id": run_id, "config_id": candidate["config_id"], "round": round_number,
                    "status": "success", "best_iteration": best_iteration,
                    "best_validation_ndcg_at_3": best_score,
                    "validation_history_length": len(scores),
                    "train_observations": len(train.y), "train_groups": len(train.groups),
                    "validation_observations": len(valid.y), "validation_groups": len(valid.groups),
                    **candidate["hyperparameters"],
                })
                print(f"[{len([r for r in run_results if r['status'] != 'pending'])}/64] {run_id}: "
                      f"best_iteration={best_iteration}, validation_ndcg@3={best_score:.6f}", flush=True)
            except Exception as exc:  # Persist failures and continue the complete planned grid.
                result.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}"})
                metric_rows.append({
                    "run_id": run_id, "config_id": candidate["config_id"], "round": round_number,
                    "status": "failed", "error": result["error"], **candidate["hyperparameters"],
                })
                print(f"[{len([r for r in run_results if r['status'] != 'pending'])}/64] {run_id}: FAILED {result['error']}", flush=True)
            _atomic_json(output_dir / "run_results.json", run_results)

    summaries = summarize_configurations(candidates, run_results)
    plan["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
    plan["training_runs_attempted"] = sum(result["status"] != "pending" for result in run_results)
    plan["training_runs_succeeded"] = sum(result["status"] == "success" for result in run_results)
    plan["training_runs_failed"] = sum(result["status"] == "failed" for result in run_results)
    _atomic_json(output_dir / "search_config.json", plan)
    _atomic_json(output_dir / "run_results.json", run_results)
    _write_csv(output_dir / "per_round_validation_metrics.csv", metric_rows,
               ["run_id", "config_id", "round", "status", "best_iteration", "best_validation_ndcg_at_3",
                "validation_history_length", "train_observations", "train_groups", "validation_observations",
                "validation_groups", "num_leaves", "learning_rate", "min_child_samples", "reg_lambda",
                "colsample_bytree", "subsample", "subsample_freq", "n_estimators", "random_state", "error"])
    _write_csv(output_dir / "validation_histories.csv", validation_histories,
               ["run_id", "config_id", "round", "iteration", "training_iteration",
                "validation_ndcg_at_3", "best_iteration", "best_validation_score"])
    _write_csv(output_dir / "ranked_configuration_summary.csv", summaries,
               ["rank", "config_id", "status", "successful_rounds", "failed_rounds",
                "mean_validation_ndcg_at_3", "std_validation_ndcg_at_3_population",
                "median_best_iteration", "proposed_fixed_iteration_count", "hyperparameters", "round_results"])

    winner = next((row for row in summaries if row["rank"] == 1), None)
    _atomic_json(output_dir / "winning_configuration.json", {
        "selection_policy": SELECTION_POLICY,
        "winner": winner,
        "recommendation": "proposed_for_human_review_only" if winner else "no_complete_winner",
        "freeze_manifest_modified": False,
    })
    reproducibility = {
        "python": sys.version,
        "platform": platform.platform(),
        "packages": {name: _package_version(name) for name in ("lightgbm", "pandas", "numpy", "PyYAML", "scikit-learn")},
        "repository": _git_metadata(),
        "configuration_sha256": plan["configuration_sha256"],
        "feature_list_sha256": plan["feature_list_sha256"],
        "development_split_sha256": split_hashes,
        "development_segments_loaded": sorted(split_hashes),
        "training_runs_attempted": plan["training_runs_attempted"],
        "training_runs_succeeded": plan["training_runs_succeeded"],
        "training_runs_failed": plan["training_runs_failed"],
        "lockbox_test_files_read": [],
    }
    _atomic_json(output_dir / "reproducibility.json", reproducibility)
    (output_dir / "findings_report.md").write_text(_findings_report(plan, run_results, summaries), encoding="utf-8")
    return {"plan": plan, "run_results": run_results, "summaries": summaries, "winner": winner,
            "reproducibility": reproducibility}


if __name__ == "__main__":
    outcome = run_search()
    print(json.dumps({
        "training_runs_attempted": outcome["plan"]["training_runs_attempted"],
        "training_runs_succeeded": outcome["plan"]["training_runs_succeeded"],
        "training_runs_failed": outcome["plan"]["training_runs_failed"],
        "winner": outcome["winner"],
    }, indent=2, allow_nan=False))
