"""Does Laya news sentiment explain the errors of the price-only risk ranker?

Diagnostic, not a new ranking model. The frozen risk ranker (out-of-sample walk-forward
Ridge, exactly as served to the dashboard) is the Quant reference. For every company-day:

    e_{i,t} = predicted_rank_{i,t} - actual_rank_{i,t}        (rank 1 = most volatile of 15)

so e > 0 means the company turned out riskier than Quant said (e = +2: two places riskier).
Within a day the residuals add up to 0, so only relative information can explain them; news
features are therefore compared within each day as well.

Horizons
* h = 20: the ranker's own target (volatility of the 20 sessions after entry). Primary.
* h = 5, 1: mean log(high/low) over sessions t+1 .. t+h. Quant forecasts 20 sessions, so these
  ask whether news marks short-term risk that Quant's ordering misses.

News (known at the close of t; after-close articles are already moved to the next session)
* Laya's six daily features (egx_mi.features.sentiment_features), unchanged.
* news day: at least one article linked to the company on t.
* negative / positive news day: net_sentiment <= -0.25 / >= 0.25; otherwise mixed-neutral.

Primary tests, fixed before any result of this analysis was seen (Holm-corrected together):
1. news day minus no-news day, mean e, for h = 20, 5, 1.
2. negative news minus other news days, mean e, for h = 20, 5, 1.
3. out-of-sample R^2 of e = f(Laya): a walk-forward linear model of e on the within-day
   demeaned Laya features, trained only on earlier dates (purge h + 1), against the
   zero forecast (Quant's own view), for h = 20, 5, 1.
95% intervals and p-values from a circular block bootstrap of dates (block = max(5, h)),
because company-days on one date, and overlapping target windows, are not independent.

Correction added after the first run (v1) was seen: rank residuals are bounded (Quant's riskiest
pick can only turn out calmer), and news companies are more often ranked risky, so a raw group
difference partly measures where Quant ranked them. Every group test is therefore also reported
at the same predicted rank (stratified on pred_rank), and f(Laya) is also scored against a
rank-only baseline (training mean residual per predicted rank). These controlled versions are
the ones to read; the raw ones are kept for transparency, and v1 is kept unchanged.

Not blind: the earlier news event study looked at related quantities (Quant surprise after
events). Stability checks: two halves of the period, development vs final-test dates,
leave-one-company-out, and per-company differences. Explaining Quant's errors is evidence of
complementary information; it is not proof of better investment results or of unpriced news.

Run: python -m egx_mi.evaluation.news_residuals --output-dir NEW_DIR
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from egx_mi.features.sentiment_features import (
    SENTIMENT_FEATURES,
    build_daily_sentiment_features,
    expand_article_companies,
)
from egx_mi.models import risk_ranker as rr
from egx_mi.models.risk_daily import build_daily_frame, build_table
from egx_mi.models.risk_ranker_final_test import FINAL_LAST_PRICE, FINAL_START
from egx_mi.models.train_ranker import ROOT
from egx_mi.models.volatility_experiment import load_experiment_config

SENTIMENT_PATH = ROOT / "data" / "processed" / "nlp" / "laya" / "final_article_sentiment.jsonl"


def poc_session_dates() -> dict[str, str]:
    """The session each Direct POC article counts for, by URL (PostgreSQL direct_poc_article_news).

    The database is the one source of these dates: it uses each session's real close (13:30 in Ramadan
    2022, migration V26). The copy inside the Laya output was made before that fix.
    """
    from egx_mi.db import read_sql

    dates = read_sql("SELECT url, effective_trade_date FROM direct_poc_article_news")
    return {u: str(d)[:10] for u, d in zip(dates["url"], dates["effective_trade_date"])}


def laya_articles(path: Path = SENTIMENT_PATH, session_dates: dict[str, str] | None = None) -> pd.DataFrame:
    """Laya's article sentiment with each article's session date taken from the database, not the file."""
    frame = pd.read_json(path, lines=True)
    dates = poc_session_dates() if session_dates is None else session_dates
    missing = sorted(set(frame["url"]) - set(dates))
    if missing:
        raise ValueError(f"{len(missing)} Laya articles have no session date in direct_poc_article_news, "
                         f"e.g. {missing[0]}")
    return frame.assign(effective_trade_date=frame["url"].map(dates))
HORIZONS = (20, 5, 1)
TONE = 0.25            # |net_sentiment| at or above this = clearly negative / positive news
CALM_RANK = 8          # predicted rank 8..15 of 15 = Quant's calmer half
BOOT_SAMPLES = 5000
SEED = 0
OOS_FIRST = 40         # first out-of-sample date position for the walk-forward f(Laya)
OOS_STEP = 8
OOS_ALPHA = 1.0
DEV_LAST = "2022-03-16"


# ---------------------------------------------------------------- data

def within_day_rank(frame: pd.DataFrame, column: str, ascending: bool = False) -> pd.Series:
    """Rank 1..n within each date (1 = highest unless ascending); NaN stays NaN."""
    return frame.groupby("trade_date")[column].rank(ascending=ascending, method="first")


def add_residuals(frame: pd.DataFrame, targets: dict[int, str]) -> pd.DataFrame:
    """Add pred_rank and, per horizon, actual_rank_h / resid_h on the dates where all companies have a target."""
    out = frame.copy()
    out["pred_rank"] = within_day_rank(out, "score")
    for h, column in targets.items():
        complete = out.groupby("trade_date")[column].transform(lambda v: v.notna().all())
        actual = within_day_rank(out, column).where(complete)
        out[f"actual_rank_{h}"] = actual
        out[f"resid_{h}"] = out["pred_rank"] - actual
    return out


def classify_news(frame: pd.DataFrame) -> pd.Series:
    had = frame["news_intensity"].fillna(0) > 0
    tone = frame["net_sentiment"]
    return pd.Series(np.select([~had, tone <= -TONE, tone >= TONE], ["none", "negative", "positive"],
                               default="mixed_neutral"), index=frame.index)


def future_range(high_low: pd.DataFrame, horizon: int) -> pd.DataFrame:
    """Mean log(high/low) over sessions t+1 .. t+horizon."""
    return high_low.rolling(horizon).mean().shift(-horizon)


def build_residual_frame(sentiment_path: Path = SENTIMENT_PATH) -> tuple[pd.DataFrame, dict]:
    table, company_ids = build_table(FINAL_LAST_PRICE)
    full, _, _ = build_daily_frame(FINAL_LAST_PRICE)
    calendar = pd.DatetimeIndex(full["trade_date"].drop_duplicates()).sort_values()

    cfg = load_experiment_config()
    names = sorted(company_ids)
    raw = {f: rr.read_field(ROOT / cfg["qlib_dir"], names, f, FINAL_LAST_PRICE) for f in ("high", "low")}
    high_low = np.log(raw["high"] / raw["low"])
    frame = table[["trade_date", "instrument", "score", "rank", "future_vol", "vol_20"]].copy()
    targets = {20: "future_vol"}
    for h in HORIZONS:
        if h == 20:
            continue
        long = future_range(high_low, h).rename_axis(index="trade_date", columns="instrument") \
            .stack(dropna=False).rename(f"future_range_{h}").reset_index()
        frame = frame.merge(long, on=["trade_date", "instrument"], how="left", validate="one_to_one")
        targets[h] = f"future_range_{h}"
    frame = add_residuals(frame, targets)

    articles = expand_article_companies(laya_articles(sentiment_path))
    in_calendar = articles["trade_date"].isin(calendar)
    daily = build_daily_sentiment_features(articles[in_calendar], sorted(set(company_ids.values())), calendar)
    frame["company_id"] = frame["instrument"].map(company_ids)
    frame = frame.merge(daily, on=["company_id", "trade_date"], how="left", validate="one_to_one")
    frame["news_class"] = classify_news(frame)
    frame["period"] = np.where(frame["trade_date"] <= pd.Timestamp(DEV_LAST), "development",
                               np.where(frame["trade_date"] >= pd.Timestamp(FINAL_START), "final_test", "gap"))
    info = {"articles": int(articles["article_id"].nunique()),
            "article_company_links": int(len(articles)),
            "links_outside_calendar": int((~in_calendar).sum())}
    return frame.sort_values(["trade_date", "instrument"], ignore_index=True), info


# ---------------------------------------------------------------- statistics

def bootstrap_index(n_dates: int, block: int, samples: int = BOOT_SAMPLES, seed: int = SEED) -> np.ndarray:
    """(samples, n_dates) date positions from a circular block bootstrap."""
    rng = np.random.default_rng(seed)
    size = min(block, n_dates)
    starts = rng.integers(0, n_dates, size=(samples, -(-n_dates // size)))
    return ((starts[:, :, None] + np.arange(size)).reshape(samples, -1)[:, :n_dates]) % n_dates


def two_sided_p(draws: np.ndarray) -> float:
    draws = draws[np.isfinite(draws)]
    return float(min(1.0, 2 * min((draws <= 0).mean(), (draws >= 0).mean())))


def group_difference(frame: pd.DataFrame, resid: str, a: pd.Series, b: pd.Series, block: int) -> dict:
    """Mean residual of group a minus group b, with a date block-bootstrap CI and p-value."""
    use = frame[resid].notna() & (a | b)
    part = frame[use]
    in_a, in_b = a[use].astype(float), b[use].astype(float)
    stats = pd.DataFrame({"sa": part[resid] * in_a, "na": in_a, "sb": part[resid] * in_b, "nb": in_b}) \
        .groupby(part["trade_date"]).sum()
    values = stats.to_numpy(dtype=float)
    total = values.sum(axis=0)
    out = {"n_a": int(total[1]), "n_b": int(total[3])}
    if total[1] == 0 or total[3] == 0:
        return out | {"mean_a": None, "mean_b": None, "difference": None, "ci95": None, "p_value": None}
    boot = values[bootstrap_index(len(values), block)].sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        draws = boot[:, 0] / boot[:, 1] - boot[:, 2] / boot[:, 3]
    diff = total[0] / total[1] - total[2] / total[3]
    return out | {"mean_a": float(total[0] / total[1]), "mean_b": float(total[2] / total[3]),
                  "difference": float(diff), "ci95": [float(x) for x in np.nanpercentile(draws, [2.5, 97.5])],
                  "p_value": two_sided_p(draws)}


def stratified_difference(frame: pd.DataFrame, resid: str, a: pd.Series, b: pd.Series, block: int,
                          strata: str = "pred_rank") -> dict:
    """Group a minus group b, compared only within the same predicted rank, weighted by group a's size.

    Rank residuals are bounded (Quant's riskiest pick can only turn out calmer), so groups that
    Quant ranks differently differ in mean residual even when news carries nothing. Comparing at
    the same predicted rank removes that.
    """
    use = frame[resid].notna() & (a | b)
    part = frame[use]
    levels = np.sort(part[strata].unique())
    level = np.searchsorted(levels, part[strata].to_numpy())
    in_a, in_b = a[use].to_numpy(float), b[use].to_numpy(float)
    e = part[resid].to_numpy()
    cols = {}
    for j in range(len(levels)):
        at = (level == j).astype(float)
        cols |= {(j, "sa"): e * in_a * at, (j, "na"): in_a * at, (j, "sb"): e * in_b * at, (j, "nb"): in_b * at}
    stats = pd.DataFrame(cols).groupby(part["trade_date"].to_numpy()).sum()
    values = stats.to_numpy(float).reshape(len(stats), len(levels), 4)

    def estimate(total: np.ndarray) -> float:
        sa, na, sb, nb = total[..., 0], total[..., 1], total[..., 2], total[..., 3]
        ok = (na > 0) & (nb > 0)
        with np.errstate(divide="ignore", invalid="ignore"):
            diff = np.where(ok, sa / na - sb / nb, 0.0)
        weight = np.where(ok, na, 0.0)
        return (diff * weight).sum(axis=-1) / weight.sum(axis=-1)

    total = values.sum(axis=0)
    if total[:, 1].sum() == 0 or total[:, 3].sum() == 0:
        return {"n_a": int(total[:, 1].sum()), "n_b": int(total[:, 3].sum()), "difference": None,
                "ci95": None, "p_value": None}
    draws = estimate(values[bootstrap_index(len(values), block)].sum(axis=1))
    return {"n_a": int(total[:, 1].sum()), "n_b": int(total[:, 3].sum()), "difference": float(estimate(total)),
            "ci95": [float(x) for x in np.nanpercentile(draws, [2.5, 97.5])], "p_value": two_sided_p(draws)}


def laya_design(frame: pd.DataFrame) -> pd.DataFrame:
    """Laya features with no news -> 0 (|shock| for the shock), demeaned within each date."""
    x = frame[SENTIMENT_FEATURES].copy()
    x["sentiment_shock"] = x["sentiment_shock"].abs()
    x = x.fillna(0.0)
    return x - x.groupby(frame["trade_date"]).transform("mean")


def walk_forward_oos(frame: pd.DataFrame, resid: str, horizon: int, first: int = OOS_FIRST,
                     step: int = OOS_STEP, alpha: float = OOS_ALPHA,
                     rank_baseline: bool = False) -> tuple[pd.Series, pd.Series]:
    """Out-of-sample forecasts of the residual; each fit uses only dates ending h + 1 before the test block.

    Returns (baseline, baseline + Laya). Without ``rank_baseline`` the baseline is 0 (Quant's own
    view). With it, the baseline is the training mean residual at each predicted rank, and Laya
    is fitted to what that leaves, so Laya gets no credit for the bounded-rank effect.
    """
    use = frame[resid].notna()
    part = frame[use]
    x = laya_design(part).to_numpy()
    y = part[resid].to_numpy()
    ranks = part["pred_rank"].to_numpy() if rank_baseline else np.zeros(len(part))
    dates = np.sort(part["trade_date"].unique())
    position = np.searchsorted(dates, part["trade_date"].to_numpy())
    base, full = np.full(len(part), np.nan), np.full(len(part), np.nan)
    for start in range(first, len(dates), step):
        train = position < start - (horizon + 1)
        test = (position >= start) & (position < start + step)
        if train.sum() == 0:
            continue
        means = pd.Series(y[train]).groupby(ranks[train]).mean() if rank_baseline else pd.Series({0.0: 0.0})
        b_train = pd.Series(ranks[train]).map(means).fillna(0).to_numpy()
        b_test = pd.Series(ranks[test]).map(means).fillna(0).to_numpy()
        scale = x[train].std(axis=0)
        scale[scale == 0] = 1.0
        xt = x[train] / scale
        beta = np.linalg.solve(xt.T @ xt + alpha * np.eye(x.shape[1]), xt.T @ (y[train] - b_train))
        base[test] = b_test
        full[test] = b_test + (x[test] / scale) @ beta
    return (pd.Series(base, index=part.index).reindex(frame.index),
            pd.Series(full, index=part.index).reindex(frame.index))


def oos_r2(frame: pd.DataFrame, resid: str, forecast: pd.Series, block: int,
           baseline: pd.Series | None = None) -> dict:
    """1 - SSE(forecast) / SSE(baseline; default the zero forecast) on out-of-sample dates, with a bootstrap CI."""
    use = forecast.notna() & frame[resid].notna()
    base = pd.Series(0.0, index=frame.index) if baseline is None else baseline
    part = frame[use].assign(_e2=(frame[resid][use] - base[use]) ** 2, _r2=(frame[resid][use] - forecast[use]) ** 2)
    stats = part.groupby("trade_date")[["_e2", "_r2"]].sum().to_numpy()
    boot = stats[bootstrap_index(len(stats), block)].sum(axis=1)
    draws = 1 - boot[:, 1] / boot[:, 0]
    return {"dates": int(len(stats)), "company_days": int(use.sum()),
            "r2": float(1 - stats[:, 1].sum() / stats[:, 0].sum()),
            "ci95": [float(x) for x in np.percentile(draws, [2.5, 97.5])],
            "p_value_above_0": float((draws <= 0).mean())}


def coefficients(frame: pd.DataFrame, resid: str, block: int) -> dict:
    """Full-sample least squares of e on the standardised within-day Laya features (places per 1 std)."""
    use = frame[resid].notna()
    part = frame[use]
    x = laya_design(part)
    x = x / x.std().replace(0, 1.0)
    y = part[resid].to_numpy()
    xs = x.to_numpy()
    per_date = []
    for _, rows in part.groupby("trade_date").indices.items():
        xd, yd = xs[rows], y[rows]
        per_date.append(np.concatenate([(xd.T @ xd).ravel(), xd.T @ yd]))
    per_date = np.array(per_date)
    k = xs.shape[1]

    def solve(total: np.ndarray) -> np.ndarray:
        return np.linalg.lstsq(total[:k * k].reshape(k, k), total[k * k:], rcond=None)[0]

    beta = solve(per_date.sum(axis=0))
    draws = np.array([solve(t) for t in per_date[bootstrap_index(len(per_date), block, 2000)].sum(axis=1)])
    return {name: {"places_per_std": float(beta[i]),
                   "ci95": [float(v) for v in np.percentile(draws[:, i], [2.5, 97.5])],
                   "p_value": two_sided_p(draws[:, i])} for i, name in enumerate(x.columns)}


def holm(p_values: dict[str, float]) -> dict[str, float]:
    order = sorted(p_values, key=p_values.get)
    adjusted, running = {}, 0.0
    for i, name in enumerate(order):
        running = max(running, min(1.0, (len(order) - i) * p_values[name]))
        adjusted[name] = running
    return adjusted


# ---------------------------------------------------------------- report

def news_tests(frame: pd.DataFrame, h: int) -> dict:
    resid, block = f"resid_{h}", max(5, h)
    news, cls = frame["news_class"] != "none", frame["news_class"]
    pairs = {"news_minus_no_news": (news, ~news),
             "negative_minus_other_news": (cls == "negative", news & (cls != "negative")),
             "positive_minus_other_news": (cls == "positive", news & (cls != "positive")),
             "negative_minus_no_news": (cls == "negative", ~news)}
    return {name: {"raw": group_difference(frame, resid, a, b, block),
                   "same_pred_rank": stratified_difference(frame, resid, a, b, block)}
            for name, (a, b) in pairs.items()}


def stability(frame: pd.DataFrame, h: int) -> dict:
    resid, block = f"resid_{h}", max(5, h)
    scored = frame[frame[resid].notna()]
    dates = np.sort(scored["trade_date"].unique())
    half = dates[len(dates) // 2]
    subsets = {"first_half": frame["trade_date"] < half, "second_half": frame["trade_date"] >= half,
               "development": frame["period"] == "development", "final_test": frame["period"] == "final_test",
               "quant_calm_half": frame["pred_rank"] >= CALM_RANK,
               "quant_risky_half": frame["pred_rank"] < CALM_RANK}
    out = {}
    for name, keep in subsets.items():
        part = frame[keep]
        news = part["news_class"] != "none"
        cls = part["news_class"]
        out[name] = {
            "news_minus_no_news": stratified_difference(part, resid, news, ~news, block),
            "negative_minus_other_news": stratified_difference(part, resid, cls == "negative",
                                                               news & (cls != "negative"), block)}
    loco = {}
    for company in sorted(frame["instrument"].unique()):
        part = frame[frame["instrument"] != company]
        news = part["news_class"] != "none"
        sub = part[part[resid].notna()]
        loco[company] = stratified_difference(sub, resid, news[sub.index], ~news[sub.index], block)["difference"]
    out["leave_one_company_out_news_minus_no_news_same_rank"] = {
        "min": min(loco.values()), "max": max(loco.values()), "by_company": loco}
    return out


def per_company(frame: pd.DataFrame, h: int = 20) -> pd.DataFrame:
    resid = f"resid_{h}"
    part = frame[frame[resid].notna()]
    rows = []
    for company, g in part.groupby("instrument"):
        news = g["news_class"] != "none"
        rows.append({"instrument": company, "company_id": g["company_id"].iloc[0], "days": len(g),
                     "news_days": int(news.sum()), "negative_news_days": int((g["news_class"] == "negative").sum()),
                     "mean_resid_news": g.loc[news, resid].mean() if news.any() else np.nan,
                     "mean_resid_no_news": g.loc[~news, resid].mean() if (~news).any() else np.nan,
                     "mean_abs_resid": g[resid].abs().mean()})
    out = pd.DataFrame(rows)
    out["news_minus_no_news"] = out["mean_resid_news"] - out["mean_resid_no_news"]
    return out


def calm_half_surprises(frame: pd.DataFrame, h: int) -> dict:
    """Of the company-days Quant put in its calm half, the share that ended in the actual riskiest three."""
    actual = f"actual_rank_{h}"
    part = frame[(frame["pred_rank"] >= CALM_RANK) & frame[actual].notna()]
    return {cls: {"company_days": int(len(g)), "ended_in_riskiest_3": float((g[actual] <= 3).mean())}
            for cls, g in part.groupby("news_class")}


def run(output_dir: Path, sentiment_path: Path = SENTIMENT_PATH) -> dict:
    if output_dir.exists():
        raise FileExistsError(f"{output_dir} already exists; choose a new --output-dir.")
    frame, info = build_residual_frame(sentiment_path)
    report: dict = {"design": {"horizons": list(HORIZONS), "tone_threshold": TONE, "calm_rank": CALM_RANK,
                               "boot_samples": BOOT_SAMPLES, "oos_first": OOS_FIRST, "oos_step": OOS_STEP,
                               "residual": "predicted_rank - actual_rank; > 0 = riskier than Quant said"},
                    "data": info | {
                        "scored_dates": int(frame["trade_date"].nunique()),
                        "first": f"{frame['trade_date'].min():%Y-%m-%d}",
                        "last": f"{frame['trade_date'].max():%Y-%m-%d}",
                        "news_class_counts": frame["news_class"].value_counts().to_dict()},
                    "horizons": {}}
    primary = {}
    for h in HORIZONS:
        resid, block = f"resid_{h}", max(5, h)
        _, forecast = walk_forward_oos(frame, resid, h)
        rank_base, rank_laya = walk_forward_oos(frame, resid, h, rank_baseline=True)
        frame[f"laya_forecast_{h}"] = rank_laya
        tests = news_tests(frame, h)
        r2 = oos_r2(frame, resid, forecast, block)
        r2_rank = oos_r2(frame, resid, rank_laya, block, baseline=rank_base)
        report["horizons"][str(h)] = {
            "dates_with_target": int(frame.loc[frame[resid].notna(), "trade_date"].nunique()),
            "tests": tests, "oos_r2_laya_vs_zero": r2, "oos_r2_laya_beyond_rank": r2_rank,
            "oos_r2_rank_baseline_vs_zero": oos_r2(frame, resid, rank_base, block),
            "coefficients": coefficients(frame, resid, block),
            "calm_half_surprises": calm_half_surprises(frame, h), "stability": stability(frame, h)}
        primary[f"h{h}_news_minus_no_news"] = tests["news_minus_no_news"]["same_pred_rank"]["p_value"]
        primary[f"h{h}_negative_minus_other_news"] = tests["negative_minus_other_news"]["same_pred_rank"]["p_value"]
        primary[f"h{h}_oos_r2_beyond_rank_above_0"] = r2_rank["p_value_above_0"]
    report["primary_tests_holm"] = {name: {"p_value": primary[name], "holm_p": adj}
                                    for name, adj in holm(primary).items()}
    report["primary_tests_note"] = "Controlled versions (same predicted rank); see the module docstring."
    output_dir.mkdir(parents=True)
    (output_dir / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    keep = ["trade_date", "instrument", "company_id", "period", "score", "pred_rank", "news_class",
            *SENTIMENT_FEATURES, *[c for h in HORIZONS for c in (f"actual_rank_{h}", f"resid_{h}", f"laya_forecast_{h}")]]
    frame[keep].to_csv(output_dir / "company_day_residuals.csv", index=False)
    per_company(frame).to_csv(output_dir / "per_company.csv", index=False)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--sentiment-path", type=Path, default=SENTIMENT_PATH)
    report = run(parser.parse_args().output_dir, parser.parse_args().sentiment_path)
    print(json.dumps(report["primary_tests_holm"], indent=1))


if __name__ == "__main__":
    main()
