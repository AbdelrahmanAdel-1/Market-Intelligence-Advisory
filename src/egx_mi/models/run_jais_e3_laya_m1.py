"""Single combined JAIS E3 + LAYA M1 retrospective Ridge experiment."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from egx_mi.config import ROOT
from egx_mi.evaluation.ranking_metrics import ndcg_at_k
from egx_mi.features.sentiment_features import SENTIMENT_FEATURES
from egx_mi.models import risk_ranker as rr
from egx_mi.models.laya_sentiment_ablation import join_sentiment_features
from egx_mi.models.ridge_compat import (
    block_bootstrap_ci,
    development_panel,
    load_ridge_config,
    load_ridge_rounds,
    walk_forward_blocks,
)

TEST_FIRST = pd.Timestamp("2022-04-17")
TEST_LAST = pd.Timestamp("2022-06-22")
PRICE_LAST = "2022-07-31"
JAIS_FEATURE = "llm_pending_event_count_20d"
LAYA_FEATURES = SENTIMENT_FEATURES[:2]
CUTOFFS = (3, 5, 10, 15)
BOOTSTRAP_SAMPLES = 5000
BOOTSTRAP_BLOCK = 20
BOOTSTRAP_SEED = 20261223

DEFAULT_JAIS = ROOT / "data/interim/jais/features_test_42d/jais_company_date_features.parquet"
DEFAULT_SENTIMENT = ROOT / "data/processed/features/laya_sentiment_features.parquet"
DEFAULT_OUTPUT = ROOT / "artifacts/jais_e3_laya_m1_42d"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_commit():
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def validate_test_frame(frame):
    dates = pd.DatetimeIndex(sorted(frame["trade_date"].unique()))
    selected = dates[(dates >= TEST_FIRST) & (dates <= TEST_LAST)]
    if len(selected) != 42 or selected.min() != TEST_FIRST or selected.max() != TEST_LAST:
        raise ValueError(f"Expected 42 dates from {TEST_FIRST.date()} to {TEST_LAST.date()}; got {len(selected)}.")
    test = frame[frame["trade_date"].between(TEST_FIRST, TEST_LAST)]
    counts = test.groupby("trade_date")["instrument"].nunique()
    if len(test) != 630 or len(counts) != 42 or not counts.eq(15).all():
        raise ValueError("Expected 630 rows: 15 companies on each of 42 dates.")
    return selected


def join_jais(frame, jais, panel):
    required = {"company_id", "prediction_date", JAIS_FEATURE}
    missing = required - set(jais.columns)
    if missing:
        raise ValueError(f"JAIS artifact missing columns: {sorted(missing)}")

    mapping = panel[["instrument", "company_id"]].drop_duplicates().copy()
    mapping["instrument"] = mapping["instrument"].astype(str)
    mapping["company_id"] = mapping["company_id"].astype(str)
    if (mapping.groupby("instrument").company_id.nunique().gt(1).any()
            or mapping.groupby("company_id").instrument.nunique().gt(1).any()):
        raise ValueError("Instrument/company mapping is not one-to-one.")

    table = jais[["company_id", "prediction_date", JAIS_FEATURE]].copy()
    table["company_id"] = table["company_id"].astype(str)
    table["prediction_date"] = pd.to_datetime(table["prediction_date"]).dt.normalize()
    if table.duplicated(["company_id", "prediction_date"]).any():
        raise ValueError("Duplicate JAIS company-date keys.")

    left = frame.copy()
    left["trade_date"] = pd.to_datetime(left["trade_date"]).dt.normalize()
    left["instrument"] = left["instrument"].astype(str)
    left = left.merge(mapping, on="instrument", how="left", validate="many_to_one", sort=False)
    if left.company_id.isna().any():
        raise ValueError("Ridge rows contain unmapped instruments.")

    joined = left.merge(
        table.rename(columns={"prediction_date": "trade_date"}),
        on=["company_id", "trade_date"], how="left", validate="one_to_one", sort=False,
    )
    if len(joined) != len(frame) or joined[JAIS_FEATURE].isna().any():
        missing_rows = int(joined[JAIS_FEATURE].isna().sum())
        raise ValueError(f"JAIS join failed coverage/population validation; missing rows={missing_rows}.")
    return joined.reset_index(drop=True)


def daily_metrics(frame, scores):
    if len(scores) != len(frame) or scores.isna().any():
        raise ValueError("Invalid or misaligned predictions.")
    if not np.isfinite(scores.to_numpy(dtype=float)).all():
        raise ValueError("Predictions contain non-finite values.")
    data = frame[["trade_date", "future_vol"]].copy()
    data["grade"] = rr.grade(frame).to_numpy()
    data["score"] = scores.to_numpy()
    rows = []
    for date, group in data.groupby("trade_date", sort=True):
        row = {"trade_date": date}
        for k in CUTOFFS:
            row[f"ndcg_at_{k}"] = ndcg_at_k(group.grade, group.score, [len(group)], k)
        row["rank_ic"] = (
            np.nan if group.score.nunique() < 2
            else group.score.rank().corr(group.future_vol.rank())
        )
        rows.append(row)
    return pd.DataFrame(rows)


def summarize(daily):
    result = {"experiment": "JAIS_E3_plus_LAYA_M1", "test_dates": len(daily)}
    metrics = [f"ndcg_at_{k}" for k in CUTOFFS] + ["rank_ic"]
    for metric in metrics:
        values = daily[metric].dropna().to_numpy(dtype=float)
        result[metric] = float(values.mean()) if len(values) else None
        result[f"{metric}_ci95"] = (
            block_bootstrap_ci([values], block=BOOTSTRAP_BLOCK,
                               samples=BOOTSTRAP_SAMPLES, seed=BOOTSTRAP_SEED)
            if len(values) else None
        )
    midpoint = len(daily) // 2
    for metric in metrics:
        a, b = daily.iloc[:midpoint][metric].mean(), daily.iloc[midpoint:][metric].mean()
        result[f"{metric}_first_half"] = float(a) if pd.notna(a) else None
        result[f"{metric}_second_half"] = float(b) if pd.notna(b) else None
    return result


def run(jais_path=DEFAULT_JAIS, sentiment_path=DEFAULT_SENTIMENT, output_dir=DEFAULT_OUTPUT):
    if output_dir.exists():
        raise FileExistsError(f"{output_dir} exists; choose a new output directory.")
    for path in (jais_path, sentiment_path):
        if not path.is_file():
            raise FileNotFoundError(path)

    frame, quantitative = rr.build_frame(last_date=PRICE_LAST)
    frame["trade_date"] = pd.to_datetime(frame["trade_date"]).dt.normalize()
    frame = frame.sort_values(["trade_date", "instrument"], kind="mergesort").reset_index(drop=True)
    if len(quantitative) != 11:
        raise ValueError(f"Expected 11 quantitative features; found {len(quantitative)}.")
    test_dates = validate_test_frame(frame)

    all_dates = pd.DatetimeIndex(sorted(frame.trade_date.unique()))
    blocks = walk_forward_blocks(
        len(all_dates), first=rr.FIRST_TEST_DATE,
        purge=rr.HORIZON + 1, step=rr.STEP,
    )
    expected = set(test_dates)
    covered = set()
    schedule = []
    for train_slice, test_slice in blocks:
        train_dates, block_dates = all_dates[train_slice], all_dates[test_slice]
        overlap = [d for d in block_dates if TEST_FIRST <= d <= TEST_LAST]
        if overlap:
            covered.update(overlap)
            schedule.append({
                "test_first": str(block_dates.min().date()),
                "test_last": str(block_dates.max().date()),
                "training_last": str(train_dates.max().date()) if len(train_dates) else None,
                "test_dates_in_period": len(overlap),
            })
    if covered != expected:
        raise ValueError("Existing walk-forward schedule does not cover all 42 test dates.")

    cfg = load_ridge_config()
    panel = development_panel(load_ridge_rounds(cfg)[0])
    sentiment = pd.read_parquet(sentiment_path)
    laya_joined = join_sentiment_features(frame, sentiment, panel)
    if not laya_joined[["trade_date", "instrument"]].reset_index(drop=True).equals(
        frame[["trade_date", "instrument"]].reset_index(drop=True)
    ):
        raise AssertionError("LAYA join changed row ordering/population.")

    jais = pd.read_parquet(jais_path)
    joined = join_jais(laya_joined, jais, panel)
    features = quantitative + [JAIS_FEATURE] + LAYA_FEATURES
    if len(features) != 14:
        raise AssertionError(f"Expected 14 features, got {len(features)}.")

    mask = frame.trade_date.between(TEST_FIRST, TEST_LAST)
    test_frame, test_joined = frame.loc[mask].copy(), joined.loc[mask].copy()
    scores_all = rr.walk_forward_ridge(
        joined, features, horizon=rr.HORIZON, alpha=rr.ALPHA, first=rr.FIRST_TEST_DATE
    )
    scores = scores_all.loc[mask].reset_index(drop=True)
    if len(scores) != 630 or scores.isna().any():
        raise ValueError("Expected 630 non-missing combined-model predictions.")
    scores.index = test_frame.index

    daily = daily_metrics(test_frame, scores)
    metrics = summarize(daily)
    predictions = test_frame[
        ["trade_date", "instrument", "future_vol", "future_drawdown"]
    ].copy()
    predictions["relevance_grade"] = rr.grade(test_frame).to_numpy()
    predictions["prediction_score"] = scores.to_numpy()
    for col in [JAIS_FEATURE, *LAYA_FEATURES]:
        predictions[col] = test_joined[col].to_numpy()

    output_dir.mkdir(parents=True, exist_ok=False)
    predictions.to_csv(output_dir / "scores.csv", index=False)
    daily.to_csv(output_dir / "daily_metrics.csv", index=False)
    (output_dir / "metrics.json").write_text(json.dumps(metrics, indent=2, allow_nan=False), encoding="utf-8")

    coverage = []
    for col in [JAIS_FEATURE, *LAYA_FEATURES]:
        s = test_joined[col]
        coverage.append({
            "feature": col, "non_null_rows": int(s.notna().sum()),
            "missing_rows": int(s.isna().sum()), "coverage": float(s.notna().mean()),
            "unique_values": int(s.nunique(dropna=True)),
        })
    pd.DataFrame(coverage).to_csv(output_dir / "feature_coverage.csv", index=False)

    config = {
        "experiment": "JAIS_E3_plus_LAYA_M1",
        "features": {"quantitative": quantitative, "JAIS_E3": [JAIS_FEATURE],
                     "LAYA_M1": LAYA_FEATURES, "total": len(features)},
        "test_period": {"first": str(TEST_FIRST.date()), "last": str(TEST_LAST.date()),
                        "dates": 42, "companies_per_date": 15, "rows": 630},
        "target": "future 20-session volatility",
        "target_price_data_through": PRICE_LAST,
        "ridge": {"alpha": rr.ALPHA, "horizon": rr.HORIZON,
                  "first_test_date_index": rr.FIRST_TEST_DATE, "step": rr.STEP,
                  "purge": rr.HORIZON + 1},
        "walk_forward_blocks": schedule,
        "bootstrap": {"block_length": BOOTSTRAP_BLOCK, "samples": BOOTSTRAP_SAMPLES,
                      "seed": BOOTSTRAP_SEED, "confidence_level": 0.95},
        "jais_path": str(jais_path), "jais_sha256": sha256(jais_path),
        "sentiment_path": str(sentiment_path), "sentiment_sha256": sha256(sentiment_path),
        "git_commit": git_commit(), "python": sys.version,
        "platform": platform.platform(),
        "interpretation": (
            "Retrospective: these 42 dates were previously examined by LAYA experiments; "
            "this is not an untouched independent holdout."
        ),
        "run_timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }
    (output_dir / "experiment_config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    (output_dir / "run.log").write_text(
        f"JAIS E3 + LAYA M1 completed. Dates={len(test_dates)} Rows=630 Features={len(features)}\n",
        encoding="utf-8",
    )
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jais-path", type=Path, default=DEFAULT_JAIS)
    parser.add_argument("--sentiment-path", type=Path, default=DEFAULT_SENTIMENT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    try:
        result = run(args.jais_path, args.sentiment_path, args.output_dir)
    except (FileExistsError, FileNotFoundError, RuntimeError, ValueError, AssertionError) as exc:
        print(f"EXPERIMENT FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(pd.Series(result).to_string())
    print(f"\nOutput: {args.output_dir}")


if __name__ == "__main__":
    main()
