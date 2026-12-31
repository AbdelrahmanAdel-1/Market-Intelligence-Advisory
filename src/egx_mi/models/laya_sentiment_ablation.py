"""Reproducible M0--M6 ablation of Laya sentiment features for the Ridge risk ranker."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from egx_mi.features.sentiment_features import SENTIMENT_FEATURES

DEFAULT_OUTPUT_DIR = Path("artifacts/laya_sentiment_ablation")
SENTIMENT_PATH = Path("data/processed/features/laya_sentiment_features.parquet")
BASELINE_EXPECTED = {
    "ndcg_at_3": 0.7190593963570505,
    "rank_ic": 0.6343073593073593,
    "test_dates": 99,
    "first": "2021-10-27",
    "last": "2022-03-16",
}
BASELINE_TOLERANCE = 1e-12


def cumulative_features(quantitative: list[str]) -> dict[str, list[str]]:
    """Return the fixed cumulative M0--M6 feature definitions."""
    return {f"M{index}": quantitative + SENTIMENT_FEATURES[:index] for index in range(7)}


def validate_instrument_company_mapping(panel: pd.DataFrame) -> dict[str, str]:
    """Build and validate the official one-to-one instrument/company mapping."""
    required = {"instrument", "company_id"}
    missing = required - set(panel.columns)
    if missing:
        raise ValueError(f"Development panel is missing mapping columns: {sorted(missing)}")
    pairs = panel[["instrument", "company_id"]].drop_duplicates()
    if pairs["instrument"].isna().any() or pairs["company_id"].isna().any():
        raise ValueError("Development panel contains missing instrument/company IDs.")
    if pairs.groupby("instrument")["company_id"].nunique().gt(1).any():
        raise ValueError("Instrument-to-company mapping is not one-to-one.")
    if pairs.groupby("company_id")["instrument"].nunique().gt(1).any():
        raise ValueError("Company-to-instrument mapping is not one-to-one.")
    return pairs.set_index("instrument")["company_id"].astype(str).to_dict()


def _normalised_keys(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    result = frame.copy()
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="raise").dt.normalize()
    return result


def join_sentiment_features(
    frame: pd.DataFrame,
    sentiment: pd.DataFrame,
    panel: pd.DataFrame,
) -> pd.DataFrame:
    """Join company-date sentiment onto the unchanged Ridge evaluation population."""
    required = {"company_id", "trade_date", *SENTIMENT_FEATURES}
    missing = required - set(sentiment.columns)
    if missing:
        raise ValueError(f"Sentiment artifact is missing required columns: {sorted(missing)}")
    mapping = validate_instrument_company_mapping(panel)
    sentiment = _normalised_keys(sentiment, ["company_id", "trade_date"])
    if sentiment.duplicated(["company_id", "trade_date"]).any():
        raise ValueError("Duplicate sentiment (company_id, trade_date) keys found.")
    unknown = set(sentiment["company_id"].astype(str)) - set(mapping.values())
    if unknown:
        raise ValueError(f"Unknown company IDs in sentiment artifact: {sorted(unknown)}")

    mapped = pd.DataFrame({"instrument": sentiment["company_id"].astype(str).map(
        {company: instrument for instrument, company in mapping.items()}
    )})
    sentiment = sentiment.reset_index(drop=True).copy()
    sentiment.insert(0, "instrument", mapped["instrument"])
    if sentiment.duplicated(["instrument", "trade_date"]).any():
        raise ValueError("Duplicate mapped (instrument, trade_date) keys found.")

    original = _normalised_keys(frame, ["instrument", "trade_date"])
    if original.duplicated(["instrument", "trade_date"]).any():
        raise ValueError("Ridge evaluation frame contains duplicate instrument-date keys.")
    expected_instruments = set(original["instrument"].astype(str))
    expected_dates = set(original["trade_date"])
    if not expected_instruments <= set(mapping):
        raise ValueError("Ridge evaluation frame contains an instrument without an official mapping.")
    joined = original.merge(
        sentiment[["instrument", "trade_date", *SENTIMENT_FEATURES]],
        on=["instrument", "trade_date"],
        how="left",
        validate="one_to_one",
        sort=False,
    )
    if len(joined) != len(original):
        raise AssertionError("Sentiment join changed the Ridge evaluation population.")
    if set(joined["instrument"]) != expected_instruments or set(joined["trade_date"]) != expected_dates:
        raise AssertionError("Sentiment join changed the expected companies or dates.")
    return joined.reset_index(drop=True)


def rank_and_center_features(frame: pd.DataFrame, features: list[str]) -> pd.DataFrame:
    """Apply the Ridge cross-sectional rank, neutral fill, and centering convention."""
    return frame.groupby("trade_date")[features].rank(pct=True).fillna(0.5) - 0.5


def _baseline_check(report: dict[str, Any]) -> dict[str, Any]:
    actual = report["scores"]["risk_ranker"]
    observed = {"ndcg_at_3": actual["ndcg_at_3"], "rank_ic": actual["rank_ic"],
                "test_dates": report["test_dates"], "first": report["first"], "last": report["last"]}
    numeric_ok = all(abs(observed[k] - BASELINE_EXPECTED[k]) <= BASELINE_TOLERANCE
                     for k in ("ndcg_at_3", "rank_ic"))
    exact_ok = all(observed[k] == BASELINE_EXPECTED[k] for k in ("test_dates", "first", "last"))
    result = {"passed": bool(numeric_ok and exact_ok), "tolerance": BASELINE_TOLERANCE,
              "expected": BASELINE_EXPECTED, "actual": observed}
    if not result["passed"]:
        raise RuntimeError("M0 baseline reproduction check failed: " + json.dumps(result, sort_keys=True))
    return result


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_commit() -> str | None:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _versions() -> dict[str, str]:
    names = ["numpy", "pandas", "scikit-learn", "pyarrow"]
    versions = {}
    for name in names:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            pass
    return versions
def _write_model_outputs(output_dir: Path, model: str, report: dict[str, Any], frame: pd.DataFrame,
                         score: pd.Series, features: list[str], relevance_grade: pd.Series) -> None:
    from egx_mi.models.ridge_compat import daily_metrics

    model_dir = output_dir / model
    model_dir.mkdir(parents=True, exist_ok=False)
    keep = score.notna()
    test = frame[keep].assign(relevance_grade=relevance_grade[keep],
                              risk_adjusted_return=frame.loc[keep, "future_vol"])
    daily = daily_metrics(test, score[keep])
    daily.to_csv(model_dir / "daily_metrics.csv", index=False)
    scores = test[["trade_date", "instrument", "future_vol", "future_drawdown"]].copy()
    scores["score"] = score[keep].to_numpy()
    scores.to_csv(model_dir / "scores.csv", index=False)
    metrics = {"model": model, "features": features, **report["scores"]["risk_ranker"],
               "test_dates": report["test_dates"], "first": report["first"], "last": report["last"]}
    (model_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")


def run(output_dir: Path | None = None, sentiment_path: Path = SENTIMENT_PATH) -> dict[str, Any]:
    output_dir = output_dir or DEFAULT_OUTPUT_DIR
    if output_dir.exists():
        raise FileExistsError(f"{output_dir} already exists; choose a new --output-dir.")
    if not sentiment_path.exists():
        raise FileNotFoundError(f"Required sentiment artifact not found: {sentiment_path}")
    from egx_mi.models import risk_ranker as rr
    from egx_mi.models.ridge_compat import (
        development_panel,
        load_ridge_config,
        load_ridge_rounds,
    )

    frame, quantitative = rr.build_frame()
    definitions = cumulative_features(quantitative)

    m0_score = rr.walk_forward_ridge(frame, definitions["M0"])
    m0_report = rr.evaluate(frame, {"risk_ranker": m0_score})
    baseline = _baseline_check(m0_report)

    cfg = load_ridge_config()
    panel = development_panel(load_ridge_rounds(cfg)[0])
    sentiment = pd.read_parquet(sentiment_path)
    joined = join_sentiment_features(frame, sentiment, panel)

    output_dir.mkdir(parents=True, exist_ok=False)
    _write_model_outputs(output_dir, "M0", m0_report, frame, m0_score, definitions["M0"], rr.grade(frame))
    rows, reports = [], {"M0": m0_report}
    rows.append({"model": "M0", **m0_report["scores"]["risk_ranker"]})
    for model, features in list(definitions.items())[1:]:
        score = rr.walk_forward_ridge(joined, features)
        report = rr.evaluate(joined, {"risk_ranker": score})
        reports[model] = report
        _write_model_outputs(output_dir, model, report, joined, score, features, rr.grade(joined))
        rows.append({"model": model, **report["scores"]["risk_ranker"]})

    comparison = pd.DataFrame(rows)
    comparison.to_csv(output_dir / "comparison.csv", index=False)
    (output_dir / "comparison.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    config = {
        "models": definitions, "horizon": rr.HORIZON, "alpha": rr.ALPHA,
        "first_test_date": rr.FIRST_TEST_DATE, "step": rr.STEP, "purge": rr.HORIZON + 1,
        "baseline_reproduction": baseline, "sentiment_path": str(sentiment_path),
        "sentiment_sha256": _sha256(sentiment_path), "git_commit": _git_commit(),
        "python": sys.version, "platform": platform.platform(), "dependencies": _versions(),
        "run_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "evaluation": {"first": m0_report["first"], "last": m0_report["last"],
                        "test_dates": m0_report["test_dates"]},
    }
    (output_dir / "experiment_config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    (output_dir / "run.log").write_text("M0 baseline reproduced; M0-M6 completed.\n", encoding="utf-8")
    return {"comparison": rows, "config": config, "reports": reports}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    try:
        result = run(parser.parse_args().output_dir)
    except (FileExistsError, FileNotFoundError, RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
    print(json.dumps(result["comparison"], indent=2))


if __name__ == "__main__":
    main()
