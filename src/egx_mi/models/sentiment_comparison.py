"""Price-only risk ranker (M0) vs price + Laya sentiment (M1-M6), rank by rank.

Every arm uses the frozen risk ranker's frame, test dates, walk-forward schedule,
Ridge settings and target. Only the input columns differ: M0 has the 11 price
features; Mk adds the first k entries of SENTIMENT_FEATURES.

Sentiment is missing on no-news days, so it gets one of two transforms:
* ``rank``:  the price-feature transform (rank within each date, missing -> middle).
             Kept to show its flaw: a lone company with news is ranked top whatever
             its sentiment is.
* ``fixed``: raw value divided by its standard deviation on the training rows of each
             walk-forward block (no test-row information), clipped to [-3, 3], with
             no-news company-days set to 0.

Each article counts for the session date stored in PostgreSQL (direct_poc_article_news), which uses each
session's real close (13:30 in Ramadan 2022, migration V26), not the copy inside the Laya output.

Development is scored by default; ``--final`` also scores the final-test period.
Run: python -m egx_mi.models.sentiment_comparison --output-dir NEW_DIR [--final]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from egx_mi.evaluation import news_residuals as nr
from egx_mi.evaluation.ranking_metrics import ndcg_at_k
from egx_mi.features.sentiment_features import (
    SENTIMENT_FEATURES,
    build_daily_sentiment_features,
    expand_article_companies,
)
from egx_mi.models import risk_ranker as rr
from egx_mi.models.business_criteria_experiment import walk_forward_blocks
from egx_mi.models.risk_daily import build_daily_frame
from egx_mi.models.risk_ranker_final_test import FINAL_LAST_PRICE, FINAL_START
from egx_mi.models.volatility_experiment import block_bootstrap_ci, expected_random_ndcg

SENTIMENT_PATH = nr.SENTIMENT_PATH
DEV_LAST_TEST = "2022-03-16"
ARMS = {f"M{k}": SENTIMENT_FEATURES[:k] for k in range(len(SENTIMENT_FEATURES) + 1)}
TRANSFORMS = ("fixed", "rank")
K_VALUES = (3, 5, 10, 15)
CLIP = 3.0
BOOT_SAMPLES = 5000
MODELS = ("ridge", "lambdamart")
# LambdaMART: the US-04 hyperparameters (config/lambdamart.yaml), a fixed tree count as in
# volatility_experiment (no early stopping, so test data selects nothing), averaged over seeds.
LGBM_TREES = 100
LGBM_SEEDS = tuple(range(10))
LGBM_PARAMS = {"learning_rate": 0.03, "num_leaves": 7, "min_child_samples": 50, "colsample_bytree": 0.8,
               "subsample": 0.8, "subsample_freq": 1, "reg_lambda": 1.0}


def fit_predict(model: str, x: pd.DataFrame, frame: pd.DataFrame, train: pd.Series, test: pd.Series,
                ridge_target: pd.Series, grades: pd.Series) -> tuple[np.ndarray, dict[str, float]]:
    """Scores for the test rows and each column's weight (Ridge coefficient or LightGBM gain share)."""
    if model == "ridge":
        fitted = Ridge(alpha=rr.ALPHA).fit(x[train], ridge_target[train])
        return fitted.predict(x[test]), dict(zip(x.columns, map(float, fitted.coef_)))
    groups = frame.loc[train].groupby("trade_date", sort=True).size().to_list()
    preds, gains = [], np.zeros(x.shape[1])
    for seed in LGBM_SEEDS:
        ranker = lgb.LGBMRanker(objective="lambdarank", label_gain=[0, 1, 3, 7, 15], n_estimators=LGBM_TREES,
                                random_state=seed, n_jobs=4, verbose=-1, importance_type="gain", **LGBM_PARAMS)
        ranker.fit(x[train], grades[train], group=groups)
        preds.append(ranker.predict(x[test]))
        gains += ranker.feature_importances_
    share = gains / gains.sum() if gains.sum() else gains
    return np.mean(preds, axis=0), dict(zip(x.columns, map(float, share)))


def rank_transform(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """The frozen ranker's input transform: within-date percentile, missing -> 0."""
    return frame.groupby("trade_date")[columns].rank(pct=True).fillna(0.5) - 0.5


def scale_transform(values: pd.DataFrame, train: pd.Series) -> pd.DataFrame:
    """Divide by the training rows' std, clip, and set no-news (missing) rows to 0."""
    std = values[train].std(ddof=0).replace(0, np.nan)
    return (values / std).clip(-CLIP, CLIP).fillna(0.0)


def walk_forward(frame: pd.DataFrame, price: list[str], sentiment: list[str], transform: str,
                 first: int, model: str = "ridge") -> tuple[pd.Series, list[dict]]:
    """Out-of-sample scores on the frozen schedule, and each retrain's sentiment weights.

    Both models see the same transformed inputs. Ridge learns the within-date percentile of
    future volatility; LambdaMART learns the 0-4 grades (rr.grade), grouped by date.
    """
    if model not in MODELS:
        raise ValueError(f"model must be one of {MODELS}")
    if not frame["trade_date"].is_monotonic_increasing:
        raise ValueError("frame must be sorted by trade_date (LambdaMART groups are contiguous).")
    price_x = rank_transform(frame, price)
    sent_rank = rank_transform(frame, sentiment) if sentiment and transform == "rank" else None
    target = frame.groupby("trade_date")["future_vol"].rank(pct=True)
    grades = rr.grade(frame)
    dates = np.sort(frame["trade_date"].unique())
    scores, weights = pd.Series(np.nan, index=frame.index), []
    for train_at, test_at in walk_forward_blocks(len(dates), first, rr.HORIZON + 1, rr.STEP):
        train = frame["trade_date"].isin(dates[train_at])
        test = frame["trade_date"].isin(dates[test_at])
        x = price_x
        if sentiment:
            sent = sent_rank if sent_rank is not None else scale_transform(frame[sentiment], train)
            x = pd.concat([price_x, sent], axis=1)
        scores[test], weight = fit_predict(model, x, frame, train, test, target, grades)
        weights.append({"first_test_date": f"{pd.Timestamp(dates[test_at][0]):%Y-%m-%d}",
                        **{f: w for f, w in weight.items() if f in sentiment}})
    return scores, weights


def add_sentiment(frame: pd.DataFrame, daily: pd.DataFrame, company_ids: dict[str, str]) -> pd.DataFrame:
    out = frame.assign(company_id=frame["instrument"].map(company_ids))
    if out["company_id"].isna().any():
        raise ValueError("Some instruments have no company_id.")
    out = out.merge(daily, on=["company_id", "trade_date"], how="left", validate="one_to_one")
    out["had_news"] = out["news_intensity"].fillna(0) > 0
    return out


def daily_sentiment(path: Path = SENTIMENT_PATH) -> tuple[pd.DataFrame, dict[str, str]]:
    """Teammate's six features on the full Ridge calendar (as in validate_laya_sentiment_features)."""
    full, _, company_ids = build_daily_frame(FINAL_LAST_PRICE)
    dates = pd.DatetimeIndex(full["trade_date"].drop_duplicates()).sort_values()
    associations = expand_article_companies(nr.laya_articles(path))
    associations = associations[associations["trade_date"].isin(dates)]
    daily = build_daily_sentiment_features(associations, sorted(set(company_ids.values())), dates)
    return daily, company_ids


def ranks(frame: pd.DataFrame, score: pd.Series) -> pd.Series:
    """1 = highest score (most volatile expected)."""
    return score.groupby(frame["trade_date"]).rank(ascending=False, method="first")


def day_metrics(test: pd.DataFrame, score: pd.Series) -> pd.DataFrame:
    rows = []
    scored = test[["trade_date", "relevance_grade", "future_vol"]].assign(_s=score.to_numpy())
    for date, g in scored.groupby("trade_date", sort=True):
        row = {"trade_date": date, "rank_ic": g["_s"].rank().corr(g["future_vol"].rank())}
        for k in K_VALUES:
            row[f"ndcg_at_{k}"] = ndcg_at_k(g["relevance_grade"], g["_s"], [len(g)], k)
        rows.append(row)
    return pd.DataFrame(rows).set_index("trade_date")


def ci(values: np.ndarray) -> list[float]:
    return block_bootstrap_ci([values], rr.HORIZON, BOOT_SAMPLES, 0)


def paired(diff: pd.Series) -> dict:
    values, half = diff.to_numpy(), len(diff) // 2
    halves = [float(values[:half].mean()), float(values[half:].mean())] if half else None
    return {"days": len(values), "mean_difference": float(values.mean()), "ci95": ci(values),
            "days_better": float((values > 1e-12).mean()), "days_equal": float((np.abs(values) <= 1e-12).mean()),
            "days_worse": float((values < -1e-12).mean()), "halves": halves}


def run_period(name: str, frame: pd.DataFrame, price: list[str], first: int, keep: pd.Series,
               model: str = "ridge") -> dict:
    frame = frame.reset_index(drop=True)
    keep = keep.reset_index(drop=True)
    frozen = rr.walk_forward_ridge(frame, price, first=first)
    results, weights = {}, {}
    for transform in TRANSFORMS:
        for arm, sentiment in ARMS.items():
            if arm == "M0" and transform != TRANSFORMS[0]:
                continue
            score, w = walk_forward(frame, price, sentiment, transform, first, model)
            key = "M0" if arm == "M0" else f"{arm}_{transform}"
            results[key], weights[key] = score, w
    if model == "ridge":
        if not np.allclose(results["M0"], frozen, equal_nan=True, atol=1e-9):
            raise RuntimeError("M0 does not reproduce the frozen risk ranker.")
    else:
        results["ridge_M0_reference"], weights["ridge_M0_reference"] = frozen, []
    return summarize_period(name, frame, results, weights, keep)


def summarize_period(name: str, frame: pd.DataFrame, results: dict[str, pd.Series], weights: dict,
                     keep: pd.Series) -> dict:
    """Score every arm against M0 on the kept test dates (frame and keep share a 0..n-1 index)."""
    keep = keep & results["M0"].notna()
    test = frame[keep].assign(relevance_grade=rr.grade(frame)[keep]).copy()
    test["actual_rank"] = test.groupby("trade_date")["future_vol"].rank(ascending=False, method="first")

    metrics = {key: day_metrics(test, s[keep]) for key, s in results.items()}
    news_days = test.groupby("trade_date")["had_news"].any()
    summary = {"period": name, "test_dates": int(test["trade_date"].nunique()),
               "first": f"{test['trade_date'].min():%Y-%m-%d}", "last": f"{test['trade_date'].max():%Y-%m-%d}",
               "random_ndcg_at_3": expected_random_ndcg(test),
               "news_coverage": {"company_days_with_news": float(test["had_news"].mean()),
                                 "days_with_any_news": float(news_days.mean()),
                                 "mean_companies_with_news_per_day": float(test.groupby("trade_date")["had_news"].sum().mean())},
               "arms": {}, "vs_M0": {}}
    base = metrics["M0"]
    for key, m in metrics.items():
        summary["arms"][key] = {**{c: float(m[c].mean()) for c in m.columns},
                                "ndcg_at_3_ci95": ci(m["ndcg_at_3"].to_numpy())}
        if key == "M0":
            continue
        diff = m["ndcg_at_3"] - base["ndcg_at_3"]
        r_m0, r_k = ranks(test, results["M0"][keep]), ranks(test, results[key][keep])
        err_diff = (r_k - test["actual_rank"]).abs() - (r_m0 - test["actual_rank"]).abs()
        top_m0, top_k = r_m0 <= 3, r_k <= 3
        overlap = (top_m0 & top_k).groupby(test["trade_date"]).sum()
        summary["vs_M0"][key] = {
            "ndcg_at_3": paired(diff),
            "ndcg_at_5": paired(m["ndcg_at_5"] - base["ndcg_at_5"]),
            "rank_ic": paired(m["rank_ic"] - base["rank_ic"]),
            "ndcg_at_3_news_days": paired(diff[news_days[diff.index]]) if news_days.any() else None,
            "ndcg_at_3_no_news_days": paired(diff[~news_days[diff.index]]) if (~news_days).any() else None,
            "rank_error_change_news_rows": float(err_diff[test["had_news"]].mean()),
            "rank_error_change_no_news_rows": float(err_diff[~test["had_news"]].mean()),
            "share_days_top3_changed": float((overlap < 3).mean()),
            "mean_abs_rank_change": float((r_k - r_m0).abs().mean()),
        }
    return {"summary": summary, "test": test, "scores": {k: s[keep] for k, s in results.items()},
            "metrics": metrics, "weights": weights}


def rank_by_rank(out: dict, versus: str) -> pd.DataFrame:
    test, scores = out["test"], out["scores"]
    table = test[["trade_date", "instrument", "company_id", "had_news", "future_vol", "actual_rank"]].copy()
    for key in ["M0", *[k for k in scores if k.endswith("_fixed")]]:
        table[f"rank_{key}"] = ranks(test, scores[key]).astype(int)
    a, b = table["rank_M0"], table[f"rank_{versus}"]
    table["rank_change"] = a - b
    table["error_price_only"] = (a - table["actual_rank"]).abs()
    table["error_price_sentiment"] = (b - table["actual_rank"]).abs()
    table["closer"] = np.select([table["error_price_sentiment"] < table["error_price_only"],
                                 table["error_price_sentiment"] > table["error_price_only"]],
                                ["price_sentiment", "price_only"], "same")
    table.insert(1, "period", out["summary"]["period"])
    return table.sort_values(["trade_date", "rank_M0"]).reset_index(drop=True)


def daily_table(out: dict, versus: str, rbr: pd.DataFrame) -> pd.DataFrame:
    a, b = out["metrics"]["M0"], out["metrics"][versus]
    g = rbr.groupby("trade_date")
    day = pd.DataFrame({
        "ndcg_at_3_price_only": a["ndcg_at_3"], "ndcg_at_3_price_sentiment": b["ndcg_at_3"],
        "ndcg_at_3_difference": b["ndcg_at_3"] - a["ndcg_at_3"],
        "rank_ic_price_only": a["rank_ic"], "rank_ic_price_sentiment": b["rank_ic"],
        "mean_rank_error_price_only": g["error_price_only"].mean(),
        "mean_rank_error_price_sentiment": g["error_price_sentiment"].mean(),
        "top3_overlap": g.apply(lambda d: int(((d["rank_M0"] <= 3) & (d[f"rank_{versus}"] <= 3)).sum()), include_groups=False),
        "spearman_between_models": g.apply(lambda d: d["rank_M0"].corr(d[f"rank_{versus}"], method="spearman"), include_groups=False),
        "companies_with_news": g["had_news"].sum(),
    })
    day["top3_changed"] = day["top3_overlap"] < 3
    day.insert(0, "period", out["summary"]["period"])
    return day.reset_index()


def decision(summary: dict) -> dict:
    """Pre-agreed rule on development: CI of the NDCG@3 difference above 0 and better in both halves."""
    passing = [k for k, v in summary["vs_M0"].items()
               if v["ndcg_at_3"]["ci95"][0] > 0 and min(v["ndcg_at_3"]["halves"]) > 0]
    fixed = [k for k in passing if k.endswith("_fixed")]
    choice = min(fixed, key=lambda k: int(k[1:].split("_")[0])) if fixed else "M0"
    return {"arms_passing_rule": passing, "chosen": choice,
            "rule": "adopt Mk (fixed transform) only if the 95% CI of mean daily NDCG@3 - M0 is above 0 "
                    "and the difference is positive in both halves; fewest features wins; otherwise M0"}


def run(output_dir: Path, final: bool = False, versus: str = "M6_fixed", model: str = "ridge") -> dict:
    if output_dir.exists():
        raise FileExistsError(f"{output_dir} already exists; choose a new --output-dir.")
    daily, company_ids = daily_sentiment()
    periods = []
    dev, price = rr.build_frame()
    dev = add_sentiment(dev, daily, company_ids)
    periods.append(run_period("development", dev, price, rr.FIRST_TEST_DATE,
                              dev["trade_date"] <= pd.Timestamp(DEV_LAST_TEST), model))
    if final:
        fin, price = rr.build_frame(last_date=FINAL_LAST_PRICE)
        fin = add_sentiment(fin, daily, company_ids)
        dates = np.sort(fin["trade_date"].unique())
        first = int(np.searchsorted(dates, np.datetime64(pd.Timestamp(FINAL_START))))
        periods.append(run_period("final_test", fin, price, first,
                                  fin["trade_date"] >= pd.Timestamp(FINAL_START), model))
    output_dir.mkdir(parents=True)
    tables = [rank_by_rank(p, versus) for p in periods]
    pd.concat(tables).to_csv(output_dir / "rank_by_rank.csv", index=False)
    pd.concat([daily_table(p, versus, t) for p, t in zip(periods, tables)]).to_csv(
        output_dir / "daily_comparison.csv", index=False)
    report = {"model": model, "lambdamart": {"trees": LGBM_TREES, "seeds": list(LGBM_SEEDS), **LGBM_PARAMS}
              if model == "lambdamart" else None,
              "arms": {k: v for k, v in ARMS.items()}, "rank_by_rank_versus": versus,
              "periods": {p["summary"]["period"]: p["summary"] for p in periods},
              "sentiment_weights": {p["summary"]["period"]: p["weights"] for p in periods},
              "decision_on_development": decision(periods[0]["summary"])}
    (output_dir / "summary.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return report


def print_summary(report: dict) -> None:
    for name, s in report["periods"].items():
        print(f"\n{name}: {s['test_dates']} dates {s['first']}..{s['last']}  random NDCG@3 {s['random_ndcg_at_3']:.3f}")
        print(f"  company-days with news {s['news_coverage']['company_days_with_news']:.1%}")
        for key, a in s["arms"].items():
            d = s["vs_M0"].get(key)
            extra = "" if d is None else (f"  diff {d['ndcg_at_3']['mean_difference']:+.4f} "
                                          f"[{d['ndcg_at_3']['ci95'][0]:+.4f}, {d['ndcg_at_3']['ci95'][1]:+.4f}]")
            print(f"  {key:19s} NDCG@3 {a['ndcg_at_3']:.4f} @5 {a['ndcg_at_5']:.4f} @10 {a['ndcg_at_10']:.4f} "
                  f"@15 {a['ndcg_at_15']:.4f} IC {a['rank_ic']:.4f}{extra}")
    print("\ndecision:", report["decision_on_development"]["chosen"],
          "| passing:", report["decision_on_development"]["arms_passing_rule"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--final", action="store_true", help="also score the final-test period")
    parser.add_argument("--model", choices=MODELS, default="ridge")
    args = parser.parse_args()
    print_summary(run(args.output_dir, args.final, model=args.model))


if __name__ == "__main__":
    main()
