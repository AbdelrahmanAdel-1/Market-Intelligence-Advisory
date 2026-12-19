"""Which business question can the POC data answer: picking winners or flagging risk?

Purged, expanding walk-forward over the R1-R4 development period only. Settings are
fixed below and nothing is tuned. The frozen US-04 model is not changed.
Run: python -m egx_mi.models.business_criteria_experiment --output-dir NEW_DIR
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from egx_mi.models.train_ranker import load_config
from egx_mi.models.volatility_experiment import (
    block_bootstrap_ci,
    daily_metrics,
    expected_random_ndcg,
    load_experiment_config,
    load_rounds,
)

FIRST_TEST_DATE = 60  # training dates (including the purge) before the first prediction
PURGE = 7             # targets mature at t+6, so the last 7 dates before a test block are dropped
STEP = 8              # dates predicted between refits
SEEDS = range(5)
TREES = 100
BLOCK = 10            # bootstrap block, longer than the 6-session target overlap
LOSS = -0.05          # a "large loss" over the 6-session target
TIERS = ("low", "medium", "high")
# Model A v2: a higher value of these may lower a company's score but never raise it.
LOWER_IS_BETTER = {"volatility_20d", "volatility_20d_rank"}


def walk_forward_blocks(n_dates: int, first: int = FIRST_TEST_DATE, purge: int = PURGE,
                        step: int = STEP) -> list[tuple[slice, slice]]:
    """(train, test) positions into the sorted date list."""
    return [(slice(0, i - purge), slice(i, min(i + step, n_dates))) for i in range(first, n_dates, step)]


def risk_tier(frame: pd.DataFrame, column: str = "volatility_20d") -> pd.Series:
    """Split each date's companies into three equal groups by past volatility."""
    ordered = frame.sort_values(["trade_date", "instrument"])
    by_date = ordered.groupby("trade_date")[column]
    if ordered[column].isna().any():
        raise ValueError(f"{column} has missing values.")
    position = by_date.rank(method="first") - 1
    tier = np.floor(3 * position / by_date.transform("size")).astype(int)
    return tier.map(dict(enumerate(TIERS))).reindex(frame.index)


def volatility_constraints(features: list[str]) -> list[int]:
    """LightGBM monotone constraints for Model A v2."""
    return [-1 if name in LOWER_IS_BETTER else 0 for name in features]


def mean_ci(values) -> dict:
    values = np.asarray(values, dtype=float)
    return {"mean": float(values.mean()), "ci95": block_bootstrap_ci([values], BLOCK, 5000, 0)}


def development_panel(data: dict) -> pd.DataFrame:
    """One row per company and development date."""
    panel = pd.concat(data.values(), ignore_index=True)
    keys = ["trade_date", "instrument"]
    if panel.groupby(keys)["relevance_grade"].nunique().max() != 1:
        raise ValueError("A company-date has different labels in different rounds.")
    return panel.drop_duplicates(keys).sort_values(keys).reset_index(drop=True).copy()


def predict(panel: pd.DataFrame, features: list[str], params: dict) -> pd.Series:
    """Seed-averaged out-of-sample scores; NaN before the first test date."""
    dates = np.sort(panel["trade_date"].unique())
    scores = pd.Series(np.nan, index=panel.index)
    for train_at, test_at in walk_forward_blocks(len(dates)):
        train = panel[panel["trade_date"].isin(dates[train_at])]
        test = panel["trade_date"].isin(dates[test_at])
        groups = train.groupby("trade_date", sort=True).size().to_list()
        runs = []
        for seed in SEEDS:
            model = lgb.LGBMRanker(**{
                **params, "objective": "lambdarank", "label_gain": [0, 1, 3, 7, 15],
                "n_estimators": TREES, "random_state": seed, "n_jobs": 4, "verbose": -1,
            })
            model.fit(train[features], train["relevance_grade"], group=groups)
            runs.append(model.predict(panel.loc[test, features]))
        scores[test] = np.mean(runs, axis=0)
    return scores


def ranking_report(test: pd.DataFrame, scores: dict[str, pd.Series]) -> dict:
    """How well each score picks winners."""
    report, reference = {}, None
    market = test.groupby("trade_date")["forward_return_5d"].mean()
    for name, score in scores.items():
        daily = daily_metrics(test, score.loc[test.index]).set_index("trade_date")
        ordered = test.assign(_s=score.loc[test.index]).sort_values(
            ["trade_date", "_s", "instrument"], ascending=[True, False, True])
        picks = ordered.groupby("trade_date").head(3).groupby("trade_date")
        reference = daily["ndcg_at_3"] if reference is None else reference
        report[name] = {
            "ndcg_at_3": mean_ci(daily["ndcg_at_3"]),
            "ndcg_at_3_minus_first": mean_ci(daily["ndcg_at_3"] - reference),
            "rank_ic": mean_ci(daily["rank_ic"]),
            "top3_return_minus_average": mean_ci(picks["forward_return_5d"].mean() - market),
            "top3_large_loss_rate": float(picks["forward_return_5d"].apply(lambda r: (r < LOSS).mean()).mean()),
        }
    return report


def risk_report(test: pd.DataFrame) -> dict:
    """How well past volatility separates companies that later lose heavily."""
    frame = test.assign(tier=risk_tier(test), loss=test["forward_return_5d"] < LOSS)
    loss = frame.pivot_table(index="trade_date", columns="tier", values="loss", aggfunc="mean")
    basket = frame.pivot_table(index="trade_date", columns="tier", values="forward_return_5d", aggfunc="mean")
    gap = loss["high"] - loss["low"]
    middle = len(gap) // 2
    without = []
    for name in frame["instrument"].unique():
        rest = frame[frame["instrument"] != name].groupby("tier")["loss"].mean()
        without.append(float(rest["high"] - rest["low"]))
    return {
        "overall_loss_rate": float(frame["loss"].mean()),
        "loss_rate": {t: float(loss[t].mean()) for t in TIERS},
        "high_minus_low": mean_ci(gap),
        "high_minus_low_by_half": [float(gap.iloc[:middle].mean()), float(gap.iloc[middle:].mean())],
        "high_minus_low_leaving_out_one_company": [min(without), max(without)],
        "basket_return": {t: {"mean": float(basket[t].mean()), "std": float(basket[t].std()),
                              "worst": float(basket[t].min())} for t in TIERS},
    }


def run(output_dir: Path) -> dict:
    if output_dir.exists():
        raise FileExistsError(f"{output_dir} already exists; choose a new --output-dir.")
    cfg = load_experiment_config()
    data, current, _ = load_rounds(cfg)
    panel = development_panel(data)
    params = load_config()["hyperparameters"]
    v2 = current + cfg["volatility_features"]
    scores = {
        "current_157": predict(panel, current, params),
        "model_a_v2": predict(panel, v2, {**params, "monotone_constraints": volatility_constraints(v2)}),
        "small_12": predict(panel, cfg["small_features"], params),
        "low_volatility_rule": -panel["volatility_20d"],
    }
    test = panel[scores["current_157"].notna()]
    summary = {
        "test_dates": int(test["trade_date"].nunique()),
        "first_test_date": f"{test['trade_date'].min():%Y-%m-%d}",
        "last_test_date": f"{test['trade_date'].max():%Y-%m-%d}",
        "random_ndcg_at_3": expected_random_ndcg(test),
        "picking_winners": ranking_report(test, scores), "flagging_risk": risk_report(test),
    }
    output_dir.mkdir(parents=True)
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    print(json.dumps(run(parser.parse_args().output_dir), indent=1))


if __name__ == "__main__":
    main()
