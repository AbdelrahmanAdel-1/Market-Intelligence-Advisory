"""Do past-volatility inputs help the US-04 ranker? Development rounds R1-R4 only.

The target, splits and model settings are unchanged. Only the input columns differ.
Run: python -m egx_mi.models.volatility_experiment [--output-dir NEW_DIR]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import yaml

from egx_mi.evaluation.ranking_metrics import ndcg_at_k
from egx_mi.features.volatility_features import (
    VOLATILITY_FEATURES,
    add_volatility_features,
    build_return_history,
    read_qlib_returns,
)
from egx_mi.models.train_ranker import (
    ROOT,
    SPLIT_DIR,
    load_config,
    load_ranking_data,
    sha256_file,
)

EXPERIMENT_CONFIG = ROOT / "config" / "volatility_experiment.yaml"
ALLOWED_ROUNDS = {1, 2, 3, 4}
RULE = "low_volatility_rule"
COMPARISONS = [
    ("current_plus_vol", "current_157"), ("small_plus_vol", "small"),
    ("small_plus_vol", "current_157"), ("small_plus_vol", RULE), ("current_157", RULE),
]


def load_experiment_config(path: Path = EXPERIMENT_CONFIG) -> dict:
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    rounds = cfg["development_rounds"]
    if not rounds or not set(rounds) <= ALLOWED_ROUNDS:
        raise ValueError("This experiment may only use development rounds 1-4.")
    if cfg["volatility_features"] != VOLATILITY_FEATURES:
        raise ValueError("Configured volatility features do not match the implementation.")
    return cfg


def daily_metrics(frame: pd.DataFrame, score) -> pd.DataFrame:
    """NDCG@3 and RankIC per date. ``frame`` must be sorted by date, then instrument."""
    rows = []
    columns = ["trade_date", "relevance_grade", "risk_adjusted_return"]
    scored = frame[columns].assign(_score=np.asarray(score, dtype=float))
    for date, group in scored.groupby("trade_date", sort=True):
        constant = group["_score"].nunique() < 2
        rows.append({
            "trade_date": date,
            "ndcg_at_3": ndcg_at_k(group["relevance_grade"], group["_score"], [len(group)], 3),
            "rank_ic": np.nan if constant else
            group["_score"].rank().corr(group["risk_adjusted_return"].rank()),
        })
    return pd.DataFrame(rows)


def block_bootstrap_ci(by_round: list[np.ndarray], block: int, samples: int, seed: int) -> list[float]:
    """95% interval for the mean, resampling blocks of consecutive dates within each round.

    Blocks wrap around the end of a round, so every date is equally likely to be drawn.
    """
    rng = np.random.default_rng(seed)
    totals, count = np.zeros(samples), 0
    for values in by_round:
        n = len(values)
        size = min(block, n)
        starts = rng.integers(0, n, size=(samples, -(-n // size)))
        index = (starts[:, :, None] + np.arange(size)).reshape(samples, -1)[:, :n] % n
        totals += values[index].sum(axis=1)
        count += n
    return [float(x) for x in np.percentile(totals / count, [2.5, 97.5])]


def expected_random_ndcg(frame: pd.DataFrame, k: int = 3) -> float:
    """Exact expected NDCG@k of a random order, averaged over dates."""
    discount = 1 / np.log2(np.arange(2, k + 2))
    values = []
    for _, group in frame.groupby("trade_date"):
        gain = np.exp2(group["relevance_grade"].to_numpy()) - 1
        values.append(gain.mean() * discount.sum() / (np.sort(gain)[::-1][:k] * discount).sum())
    return float(np.mean(values))


def load_rounds(cfg: dict, split_dir: Path = SPLIT_DIR) -> tuple[dict, list[str], int]:
    """Load R1-R4 through the guarded loader and add the volatility features."""
    raw, current = {}, []
    for number in cfg["development_rounds"]:
        for segment in ("train", "validation"):
            data = load_ranking_data(split_dir / f"round_{number}" / f"{segment}.csv")
            raw[number, segment], current = data.frame, data.features
    columns = ["instrument", "trade_date", "daily_adjusted_return"]
    observed = pd.concat([f[columns] for f in raw.values()]).drop_duplicates(columns[:2])
    if observed["trade_date"].max() > pd.Timestamp(cfg["last_price_date"]):
        raise ValueError("Development data extends past last_price_date.")
    prices = read_qlib_returns(ROOT / cfg["qlib_dir"], sorted(observed["instrument"].unique()),
                               cfg["last_price_date"])
    history, filled = build_return_history(observed, prices)
    return {key: add_volatility_features(f, history) for key, f in raw.items()}, current, filled


def evaluate(data: dict, arms: dict[str, list[str]], cfg: dict, trees: int, params: dict) -> pd.DataFrame:
    """Daily metrics for every arm, averaged over seeds."""
    rows = []
    for number in cfg["development_rounds"]:
        train, valid = data[number, "train"], data[number, "validation"]
        groups = train.groupby("trade_date", sort=True).size().to_list()
        rows.append(daily_metrics(valid, -valid["volatility_20d"]).assign(arm=RULE, round=number))
        for arm, features in arms.items():
            runs = []
            for seed in cfg["seeds"]:
                model = lgb.LGBMRanker(**{
                    **params, "objective": "lambdarank", "label_gain": [0, 1, 3, 7, 15],
                    "n_estimators": trees, "random_state": seed, "n_jobs": 4, "verbose": -1,
                })
                model.fit(train[features], train["relevance_grade"], group=groups)
                runs.append(daily_metrics(valid, model.predict(valid[features])))
            mean = pd.concat(runs).groupby("trade_date", as_index=False).mean()
            rows.append(mean.assign(arm=arm, round=number))
    return pd.concat(rows, ignore_index=True).assign(trees=trees)


def summarize(daily: pd.DataFrame, boot: dict) -> dict:
    def ci(frame: pd.Series) -> list[float]:
        parts = [g.to_numpy() for _, g in frame.groupby(level="round")]
        return block_bootstrap_ci(parts, boot["block_dates"], boot["samples"], boot["seed"])

    wide = daily.pivot(index=["round", "trade_date"], columns="arm", values="ndcg_at_3")
    result = {"arms": {}, "comparisons": {}}
    for arm in wide:
        result["arms"][arm] = {
            "ndcg_at_3": float(wide[arm].mean()), "ci95": ci(wide[arm]),
            "by_round": {int(r): float(v) for r, v in wide[arm].groupby(level="round").mean().items()},
            "rank_ic": float(daily.loc[daily["arm"] == arm, "rank_ic"].mean()),
        }
    for left, right in COMPARISONS:
        diff = wide[left] - wide[right]
        result["comparisons"][f"{left} - {right}"] = {
            "difference": float(diff.mean()), "ci95": ci(diff),
            "rounds_better": int((diff.groupby(level="round").mean() > 0).sum()),
        }
    return result


def run(output_dir: Path | None = None) -> dict:
    cfg = load_experiment_config()
    ranker = load_config()
    output_dir = output_dir or ROOT / cfg["output_dir"]
    if output_dir.exists():
        raise FileExistsError(f"{output_dir} already exists; choose a new --output-dir.")
    data, current, filled = load_rounds(cfg)
    vol = cfg["volatility_features"]
    arms = {
        "current_157": current, "current_plus_vol": current + vol,
        "small": cfg["small_features"], "small_plus_vol": cfg["small_features"] + vol,
    }
    missing = set(cfg["small_features"]) - set(current)
    if missing:
        raise ValueError(f"Small features are not in the authoritative list: {sorted(missing)}")
    validation = pd.concat([data[n, "validation"] for n in cfg["development_rounds"]])
    daily, results = [], {}
    for trees in [cfg["primary_trees"], *cfg["sensitivity_trees"]]:
        frame = evaluate(data, arms, cfg, trees, ranker["hyperparameters"])
        daily.append(frame)
        results[trees] = summarize(frame, cfg["bootstrap"])
    summary = {
        "experiment_version": cfg["experiment_version"], "primary_trees": cfg["primary_trees"],
        "validation_dates": int(validation["trade_date"].nunique()),
        "filled_return_rows": filled, "random_ndcg_at_3": expected_random_ndcg(validation),
        "lightgbm": lgb.__version__,
        "sha256": {p.name: sha256_file(p) for p in
                   (EXPERIMENT_CONFIG, ROOT / "config" / "lambdamart.yaml", ROOT / ranker["feature_file"])},
        "results_by_trees": results,
    }
    output_dir.mkdir(parents=True)
    pd.concat(daily).to_csv(output_dir / "daily_metrics.csv", index=False)
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    summary = run(parser.parse_args().output_dir)
    print(f"dates {summary['validation_dates']}, filled rows {summary['filled_return_rows']}, "
          f"random NDCG@3 {summary['random_ndcg_at_3']:.3f}")
    for trees, result in summary["results_by_trees"].items():
        print(f"\n{trees} trees{' (primary)' if trees == summary['primary_trees'] else ''}")
        for arm, r in result["arms"].items():
            rounds = " ".join(f"{v:.3f}" for v in r["by_round"].values())
            print(f"  {arm:20s} {r['ndcg_at_3']:.3f} [{r['ci95'][0]:.3f}, {r['ci95'][1]:.3f}]"
                  f"  rounds {rounds}  RankIC {r['rank_ic']:+.3f}")
        for name, r in result["comparisons"].items():
            print(f"  {name:38s} {r['difference']:+.3f} [{r['ci95'][0]:+.3f}, {r['ci95'][1]:+.3f}]"
                  f"  better in {r['rounds_better']}/4")


if __name__ == "__main__":
    main()
