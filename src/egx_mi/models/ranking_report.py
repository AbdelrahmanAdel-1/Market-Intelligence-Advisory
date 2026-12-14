"""Ranked lists and ranking-performance reports from the frozen US-04 LambdaMART models.

Two stages, written to separate output trees and never pooled:

* ``development``: R1-R4 outer-validation windows, using each round's saved
  nested-validation refit model.
* ``lockbox``: R5/R6 final test windows, using the saved lockbox refit models.
  This runs only after the freeze approval validates and the records and models
  of a completed lockbox execution verify for both rounds; no test file is read
  before that.

Nothing is fitted or tuned here. Re-generated predictions must match the saved
US-04 predictions and recorded NDCG values, which proves the reported model is
the one US-04 produced.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd

from egx_mi.config import ROOT
from egx_mi.evaluation import ranking_evaluation as rev
from egx_mi.models import train_ranker

REPORT_VERSION = "ranking-report-v1"
DEVELOPMENT_ROUNDS = (1, 2, 3, 4)
LOCKBOX_ROUNDS = (5, 6)
NESTED_DIR = train_ranker.NESTED_ARTIFACT_DIR
OUTPUT_ROOT = ROOT / "data" / "processed" / "ranking" / "ranking_evaluation"
PREDICTION_TOLERANCE = 1e-9
METRIC_TOLERANCE = 1e-9
LOCKBOX_EXECUTION_FILES = ("refit_model.txt", "selection_and_refit.json", "lockbox_metrics.json", "test_predictions.csv")
OUTCOME_COLUMNS = (rev.TARGET_COLUMN, rev.RETURN_COLUMN)
RANKED_LIST_COLUMNS = [
    "stage", "round", "trade_date", "rank", "instrument", "company_id", rev.SCORE_COLUMN,
    rev.LABEL_COLUMN, rev.TARGET_COLUMN, rev.RETURN_COLUMN, "target_entry_date", "target_exit_date",
    "is_top3", "is_bottom3", "score_tie_size",
]
STAGE_TITLES = {
    "development": "Development: R1-R4 outer validation",
    "lockbox": "Final lockbox: R5-R6 test",
}
STAGE_NOTES = {
    "development": ("Earlier US-04 experiments already examined R1-R4, so these windows are "
                    "not an independent estimate of future performance."),
    "lockbox": ("Final held-out results, reported once. They must not be used to tune or revise "
                "the frozen methodology, and publishing them needs the project owner's approval."),
}


@dataclass
class RoundResult:
    round_number: int
    ranked: pd.DataFrame
    daily: pd.DataFrame
    summary: dict[str, Any]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"Required US-04 artifact is missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _positive_int(value: Any, label: str) -> int:
    if type(value) is not int or value < 1:
        raise RuntimeError(f"{label} must be a positive integer, found {value!r}.")
    return value


def _load_booster(model_path: Path, iterations: int, feature_count: int) -> lgb.Booster:
    if not model_path.is_file():
        raise FileNotFoundError(f"Required US-04 model is missing: {model_path}")
    try:
        booster = lgb.Booster(model_file=str(model_path))
    except lgb.basic.LightGBMError as error:
        raise RuntimeError(f"{model_path} is not a loadable LightGBM model.") from error
    if booster.current_iteration() != iterations:
        raise RuntimeError(f"{model_path} holds {booster.current_iteration()} iterations; "
                           f"US-04 recorded {iterations}.")
    if booster.num_feature() != feature_count:
        raise RuntimeError(f"{model_path} expects {booster.num_feature()} features, not {feature_count}.")
    return booster


def _check_saved_predictions(path: Path, data: train_ranker.RankingData, predictions: np.ndarray) -> None:
    """Saved US-04 predictions must cover the same rows and match within tolerance."""
    if not path.is_file():
        raise FileNotFoundError(f"Saved US-04 predictions are missing: {path}")
    saved = pd.read_csv(path)
    saved["trade_date"] = pd.to_datetime(saved["trade_date"], errors="raise").dt.normalize()
    saved["instrument"] = saved["instrument"].astype(str)
    saved = saved.sort_values(["trade_date", "instrument"], kind="mergesort").reset_index(drop=True)
    keys = data.frame[["trade_date", "instrument"]].reset_index(drop=True)
    if len(saved) != len(keys) or not saved[["trade_date", "instrument"]].equals(keys):
        raise RuntimeError(f"{path} does not cover the same company-date rows as the evaluation data.")
    if not np.array_equal(saved[rev.LABEL_COLUMN].to_numpy(dtype=int), data.y):
        raise RuntimeError(f"{path} relevance grades differ from the evaluation data.")
    difference = np.abs(saved["prediction"].to_numpy(dtype=float) - predictions)
    if not np.all(difference <= PREDICTION_TOLERANCE):
        raise RuntimeError(f"Re-generated predictions differ from {path} "
                           f"(max abs difference {float(difference.max()):.3e}).")


def _check_recorded_ndcg(summary: dict[str, Any], recorded: dict[str, Any], key_format: str, source: Path) -> None:
    for k in rev.NDCG_CUTOFFS:
        expected = recorded.get(key_format.format(k=k))
        if not isinstance(expected, (int, float)) or abs(summary[f"ndcg_at_{k}"] - float(expected)) > METRIC_TOLERANCE:
            raise RuntimeError(f"NDCG@{k} does not match the value recorded in {source}.")


def _evaluate(stage: str, round_number: int, data: train_ranker.RankingData,
              predictions: np.ndarray) -> RoundResult:
    missing = set(OUTCOME_COLUMNS) - set(data.frame.columns)
    if missing:
        raise ValueError(f"R{round_number} evaluation data lacks actual outcome columns: {sorted(missing)}")
    keep = [column for column in RANKED_LIST_COLUMNS if column in data.frame.columns]
    frame = data.frame[keep].copy()
    frame[rev.SCORE_COLUMN] = predictions
    ranked, daily, summary = rev.evaluate_round(frame)
    ranked.insert(0, "stage", stage)
    ranked.insert(1, "round", round_number)
    ranked = ranked[[column for column in RANKED_LIST_COLUMNS if column in ranked.columns]]
    daily.insert(0, "stage", stage)
    daily.insert(1, "round", round_number)
    return RoundResult(round_number, ranked, daily, {"stage": stage, "round": round_number, **summary})


def _load_settings(config_path: Path) -> tuple[dict[str, Any], Path]:
    cfg = train_ranker.load_config(config_path)
    return cfg, ROOT / cfg["feature_file"]


def _feature_count(feature_path: Path) -> int:
    return len([line for line in feature_path.read_text(encoding="utf-8").splitlines() if line.strip()])


def lockbox_execution_dir(cfg: dict[str, Any]) -> Path:
    """Where ``train_ranker.run_lockbox`` writes; deliberately not caller-selectable."""
    return ROOT / cfg["output_dir"] / "nested_lockbox_execution"


@dataclass
class _VerifiedLockboxRound:
    round_number: int
    round_dir: Path
    iterations: int
    recorded: dict[str, Any]
    booster: lgb.Booster


def _verify_lockbox_round(round_number: int, round_dir: Path, cfg: dict[str, Any], config_path: Path,
                          feature_path: Path) -> _VerifiedLockboxRound:
    """Check one round's completed lockbox execution records and model without reading test data."""
    from egx_mi.models import nested_validation as nested

    selection = _read_json(round_dir / "selection_and_refit.json")
    recorded = _read_json(round_dir / "lockbox_metrics.json")
    iterations = _positive_int(selection.get("selected_iteration_count"), f"R{round_number} selected iteration count")
    configuration = selection.get("selected_configuration")
    configuration = configuration if isinstance(configuration, dict) else {}
    config_sha, feature_sha = _sha256(config_path), _sha256(feature_path)
    checks = {
        "round number": (selection.get("round") == recorded.get("round") == configuration.get("round")
                         == round_number),
        "no test data used for selection or refit": (
            selection.get("outer_or_test_data_used_for_selection_or_fit") is False
            and recorded.get("test_data_used_for_selection_or_fit") is False),
        "selected configuration hash": (
            bool(configuration)
            and selection.get("selected_configuration_sha256") == train_ranker.canonical_sha256(configuration)),
        "frozen objective, metric and cutoffs": (
            configuration.get("objective") == cfg.get("objective")
            and configuration.get("metric") == cfg.get("metric")
            and configuration.get("eval_at") == list(cfg.get("eval_at") or [])),
        "frozen seed and trial budget": (
            selection.get("sampler_seed") == configuration.get("sampler_seed") == nested.SAMPLER_SEEDS[round_number]
            and configuration.get("trial_budget") == nested.TRIALS_PER_OUTER_ROUND),
        "configuration hash": recorded.get("configuration_sha256") == config_sha,
        "feature list hash": recorded.get("feature_list_sha256") == configuration.get("feature_list_sha256") == feature_sha,
        "iteration count": (configuration.get("selected_iteration_count") == iterations
                            and selection.get("refit_iteration_count") == iterations
                            and recorded.get("selected_iteration_count") == iterations),
        "metrics record repeats the selection record": all(recorded.get(key) == value
                                                           for key, value in selection.items()),
        "recorded test metrics": (
            all(isinstance(recorded.get(f"test_ndcg_at_{k}"), (int, float)) for k in rev.NDCG_CUTOFFS)
            and type(recorded.get("test_observations")) is int and type(recorded.get("test_groups")) is int),
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        raise RuntimeError(f"R{round_number} lockbox execution record failed verification: {', '.join(failed)}. "
                           "No test data was read.")
    booster = _load_booster(round_dir / "refit_model.txt", iterations, _feature_count(feature_path))
    return _VerifiedLockboxRound(round_number, round_dir, iterations, recorded, booster)


def _ensure_new_output(output_dir: Path) -> None:
    if output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite existing ranking evaluation output at {output_dir}.")


def evaluate_development(nested_dir: Path = NESTED_DIR, split_dir: Path = train_ranker.SPLIT_DIR,
                         output_dir: Path = OUTPUT_ROOT / "development",
                         config_path: Path = train_ranker.CONFIG_PATH) -> dict[str, Any]:
    """Rank and evaluate R1-R4 outer validation with each round's saved refit model."""
    _ensure_new_output(output_dir)
    cfg, feature_path = _load_settings(config_path)
    inputs: dict[str, Path] = {}
    results = []
    for round_number in DEVELOPMENT_ROUNDS:
        round_dir = nested_dir / f"outer_round_{round_number}"
        metrics_path = round_dir / "outer_validation_metrics.json"
        recorded = _read_json(metrics_path)
        iterations = _positive_int(recorded.get("refit_current_iteration"), f"R{round_number} refit iteration count")
        valid_path = split_dir / f"round_{round_number}" / "validation.csv"
        data = train_ranker.load_ranking_data(valid_path, feature_path, cfg, config_path=config_path)
        booster = _load_booster(round_dir / "refit_model.txt", iterations, len(data.features))
        predictions = booster.predict(data.X, num_iteration=iterations)
        saved_path = round_dir / "outer_validation_predictions.csv"
        _check_saved_predictions(saved_path, data, predictions)
        result = _evaluate("development", round_number, data, predictions)
        _check_recorded_ndcg(result.summary, recorded, "outer_validation_ndcg_at_{k}", metrics_path)
        result.summary["model_iterations"] = iterations
        results.append(result)
        for label, path in (("validation", valid_path), ("model", round_dir / "refit_model.txt"),
                            ("metrics", metrics_path), ("saved_predictions", saved_path)):
            inputs[f"R{round_number}/{label}"] = path
    return _write_stage("development", results, output_dir, config_path, feature_path, inputs)


def evaluate_lockbox(manifest_path: Path, approved_freeze_decision_sha256: str,
                     split_dir: Path = train_ranker.SPLIT_DIR,
                     output_dir: Path = OUTPUT_ROOT / "lockbox",
                     config_path: Path = train_ranker.CONFIG_PATH) -> dict[str, Any]:
    """Rank and evaluate R5/R6 test windows after an approved, completed lockbox execution."""
    # Gate 1: approval and integrity, before any lockbox path is touched.
    cfg, _ = train_ranker.validate_freeze(config_path, manifest_path, approved_freeze_decision_sha256)
    feature_path = ROOT / cfg["feature_file"]
    lockbox_dir = lockbox_execution_dir(cfg)
    # Gate 2: the frozen run_lockbox must have finished both rounds; it writes
    # lockbox_metrics.json for R6 only after R5 and R6 were selected and refit.
    missing = [str(lockbox_dir / f"round_{r}" / name) for r in LOCKBOX_ROUNDS for name in LOCKBOX_EXECUTION_FILES
               if not (lockbox_dir / f"round_{r}" / name).is_file()]
    if missing:
        raise RuntimeError("Lockbox evaluation requires a completed US-04 lockbox execution; missing: "
                           + ", ".join(missing))
    _ensure_new_output(output_dir)
    # Gate 3: both rounds' records and models verify before either test file is read.
    verified = [_verify_lockbox_round(r, lockbox_dir / f"round_{r}", cfg, config_path, feature_path)
                for r in LOCKBOX_ROUNDS]
    inputs: dict[str, Path] = {}
    results = []
    for round_info in verified:
        round_number, round_dir, recorded = round_info.round_number, round_info.round_dir, round_info.recorded
        test_path = split_dir / f"round_{round_number}" / "test.csv"
        # Post-lockbox reporting stage. The token is the guarded loader's only entry
        # point; the loader re-validates the approved freeze before reading.
        data = train_ranker.load_ranking_data(
            test_path, feature_path, cfg, config_path=config_path, manifest_path=manifest_path,
            approved_freeze_decision_sha256=approved_freeze_decision_sha256,
            _lockbox_access_token=train_ranker._LOCKBOX_TEST_ACCESS_TOKEN)
        if len(data.y) != recorded["test_observations"] or len(data.groups) != recorded["test_groups"]:
            raise RuntimeError(f"R{round_number} test data size differs from the completed lockbox execution.")
        predictions = round_info.booster.predict(data.X, num_iteration=round_info.iterations)
        _check_saved_predictions(round_dir / "test_predictions.csv", data, predictions)
        result = _evaluate("lockbox", round_number, data, predictions)
        _check_recorded_ndcg(result.summary, recorded, "test_ndcg_at_{k}", round_dir / "lockbox_metrics.json")
        result.summary["model_iterations"] = round_info.iterations
        results.append(result)
        for name in LOCKBOX_EXECUTION_FILES:
            inputs[f"R{round_number}/{name}"] = round_dir / name
        inputs[f"R{round_number}/test"] = test_path
    return _write_stage("lockbox", results, output_dir, config_path, feature_path, inputs,
                        extra={"manifest_sha256": _sha256(manifest_path)})


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return None if math.isnan(value) or math.isinf(value) else float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def _dump_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(_json_safe(value), indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")


def _write_csv(frame: pd.DataFrame, path: Path) -> None:
    frame.to_csv(path, index=False, date_format="%Y-%m-%d", lineterminator="\n")


def _stage_summary(stage: str, results: list[RoundResult]) -> pd.DataFrame:
    rows = [{"stage": stage, "round": str(result.round_number), **{key: value for key, value in result.summary.items()
                                                                     if key not in ("stage", "round")}}
            for result in results]
    table = pd.DataFrame(rows)
    if stage == "development":
        # Equal weight per round, matching the US-04 nested summary; never pooled with lockbox rounds.
        numeric = table.drop(columns=["stage", "round"]).mean(numeric_only=True)
        mean_row = {"stage": stage, "round": "mean_R1_R4", **numeric.to_dict()}
        table = pd.concat([table, pd.DataFrame([mean_row])], ignore_index=True)
    return table


def _fmt(value: Any, digits: int = 4) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "n/a"
    return f"{value:.{digits}f}"


def _markdown_report(stage: str, summary: pd.DataFrame) -> str:
    lines = [
        f"# Ranking performance report: {STAGE_TITLES[stage]}",
        "",
        f"Report version `{REPORT_VERSION}`. {STAGE_NOTES[stage]}",
        "",
        "| Round | Dates | NDCG@3 | NDCG@5 | NDCG@10 | IC | RankIC | RankIC IR | Spread (risk-adj.) | Spread (return) | Spread > 0 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in summary.to_dict("records"):
        label = "Mean R1-R4" if row["round"] == "mean_R1_R4" else f"R{row['round']}"
        dates = "" if row["round"] == "mean_R1_R4" else str(int(row["n_dates"]))
        lines.append(
            f"| {label} | {dates} | {_fmt(row['ndcg_at_3'])} | {_fmt(row['ndcg_at_5'])} | {_fmt(row['ndcg_at_10'])} | "
            f"{_fmt(row['ic_mean'])} | {_fmt(row['rank_ic_mean'])} | {_fmt(row['rank_ic_ir'], 2)} | "
            f"{_fmt(row['spread_target_mean'])} | {_fmt(row['spread_return_mean'])} | "
            f"{_fmt(row['spread_target_positive_share'], 2)} |")
    lines += [
        "",
        "## Tied scores",
        "",
        "| Round | Fewest distinct scores on a date | Dates tied across the top-3 boundary | "
        "Dates tied across the bottom-3 boundary | Tie-aware spread (risk-adj.) | Tie-aware spread (return) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in summary.to_dict("records"):
        per_round = row["round"] != "mean_R1_R4"
        label = f"R{row['round']}" if per_round else "Mean R1-R4"
        counts = ([str(int(row[key])) for key in ("min_distinct_scores", "top3_boundary_tie_dates",
                                                   "bottom3_boundary_tie_dates")] if per_round else ["", "", ""])
        lines.append(f"| {label} | {' | '.join(counts)} | {_fmt(row['spread_target_tie_aware_mean'])} | "
                     f"{_fmt(row['spread_return_tie_aware_mean'])} |")
    lines += [
        "",
        "## Definitions",
        "- Each trade date is one ranking group of 15 companies. Rank 1 has the highest predicted score; ties go to instrument ascending.",
        "- NDCG@k: mean daily NDCG with gain `2^grade - 1` on the US-01 relevance grade (0-4). NDCG@3 is the primary metric.",
        "- IC / RankIC: mean daily Pearson / Spearman correlation between the predicted score and the actual "
        "`risk_adjusted_return` target. `ic_return` / `rank_ic_return` in the CSVs use the raw `forward_return_5d`.",
        "- RankIC IR: mean daily RankIC divided by its standard deviation.",
        "- Spread: mean daily actual outcome of the top-3 ranked companies minus the bottom-3. "
        "\"risk-adj.\" uses `risk_adjusted_return`; \"return\" uses `forward_return_5d`. \"Spread > 0\" is the share of dates with a positive risk-adjusted spread.",
        "- Tie-aware spread: when tied scores straddle the top-3 or bottom-3 boundary, the tied companies share the "
        "remaining slots equally (the expected spread if ties were ordered at random). It equals the spread when no tie "
        "crosses a boundary. A large gap between the two means the instrument tie-break is driving the spread.",
        "",
        "## Caveats",
        "- Six-session forward targets overlap across consecutive dates, so daily values are autocorrelated and t-statistics are only indicative.",
        "- Spreads are gross, equal-weight and ignore costs and liquidity. They are not portfolio returns, "
        "and nothing here shows profitability or outperformance of EGX30.",
    ]
    return "\n".join(lines) + "\n"


def _git_state() -> dict[str, Any]:
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True,
                                    check=True).stdout.strip())
        return {"commit": commit, "dirty": dirty}
    except (OSError, subprocess.CalledProcessError):
        return {"commit": "unknown", "dirty": None}


def _package_version(name: str) -> str:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return "not-installed"


def _display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return f"<outside repository>/{path.name}"


def _write_stage(stage: str, results: list[RoundResult], output_dir: Path, config_path: Path,
                 feature_path: Path, inputs: dict[str, Path], extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Write all outputs only after every round evaluated and reconciled successfully."""
    summary = _stage_summary(stage, results)
    output_dir.mkdir(parents=True, exist_ok=False)
    for result in results:
        round_dir = output_dir / f"round_{result.round_number}"
        round_dir.mkdir()
        _write_csv(result.ranked, round_dir / "ranked_lists.csv")
        _write_csv(result.daily, round_dir / "daily_metrics.csv")
        _dump_json(round_dir / "round_report.json", {"report_version": REPORT_VERSION, **result.summary})
    _write_csv(summary, output_dir / "summary.csv")
    _dump_json(output_dir / "summary.json", {
        "report_version": REPORT_VERSION,
        "stage": stage,
        "rounds": summary.to_dict("records"),
        "note": STAGE_NOTES[stage],
    })
    (output_dir / "report.md").write_text(_markdown_report(stage, summary), encoding="utf-8", newline="\n")
    reproducibility = {
        "report_version": REPORT_VERSION,
        "stage": stage,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "git": _git_state(),
        "python": sys.version,
        "platform": platform.platform(),
        "packages": {name: _package_version(name) for name in ("lightgbm", "pandas", "numpy")},
        "lambdamart_config_sha256": _sha256(config_path),
        "feature_list_sha256": _sha256(feature_path),
        "walk_forward_split_config_sha256": _sha256(ROOT / "config" / "walk_forward_splits.json"),
        "input_sha256": {label: {"path": _display_path(path), "sha256": _sha256(path)}
                         for label, path in inputs.items()},
        "prediction_tolerance": PREDICTION_TOLERANCE,
        "models_refit_or_tuned": False,
        **(extra or {}),
    }
    _dump_json(output_dir / "reproducibility.json", reproducibility)
    return {"stage": stage, "output_dir": str(output_dir), "summary": _json_safe(summary.to_dict("records"))}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="stage", required=True)
    dev = sub.add_parser("development", help="R1-R4 outer-validation ranked lists and report")
    dev.add_argument("--nested-dir", type=Path, default=NESTED_DIR)
    dev.add_argument("--split-dir", type=Path, default=train_ranker.SPLIT_DIR)
    dev.add_argument("--output-dir", type=Path, default=OUTPUT_ROOT / "development")
    dev.add_argument("--config", type=Path, default=train_ranker.CONFIG_PATH)
    lock = sub.add_parser("lockbox", help="R5-R6 test ranked lists and report (approved, completed lockbox only)")
    lock.add_argument("--manifest", type=Path, required=True, help="Approved nested freeze manifest")
    lock.add_argument("--approved-freeze-decision-sha256", required=True, help="Reviewer-supplied trusted approval hash")
    lock.add_argument("--split-dir", type=Path, default=train_ranker.SPLIT_DIR)
    lock.add_argument("--output-dir", type=Path, default=OUTPUT_ROOT / "lockbox")
    lock.add_argument("--config", type=Path, default=train_ranker.CONFIG_PATH)
    args = parser.parse_args()
    if args.stage == "development":
        result = evaluate_development(args.nested_dir, args.split_dir, args.output_dir, args.config)
    else:
        result = evaluate_lockbox(args.manifest, args.approved_freeze_decision_sha256,
                                  args.split_dir, args.output_dir, args.config)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
