"""Do the JAIS LLM events explain the errors of the price-only risk ranker? (residual check v3)

Same diagnostic as egx_mi.evaluation.news_residuals (v2, Laya), with the LLM event output added.
Quant reference, residuals, horizons, bootstrap and the "same predicted rank" control are reused
unchanged from that module:

    e_{i,t} = predicted_rank_{i,t} - actual_rank_{i,t}   (rank 1 = most volatile of 15; e > 0 = riskier than Quant said)

LLM input: the real JAIS-3 7B output (data/interim/llm_events/jais_v1.jsonl), only articles the
Evaluation Layer approved (PASS), exactly as the dashboard uses them. Each event is dated by its
article's session (after-close articles count for the next session). Company-day features from
egx_mi.features.event_features: event_count, positive_events, negative_events, pending_events,
risk_signals, net_event_sentiment.

Day classes (per company-day):
* event day: at least one approved JAIS event names the company.
* other news day: Laya has an article linked to the company, but no approved event.
* no news: neither.
* risk-signal day: an event day with at least one risk signal (negative, |intensity| >= 0.5, or a
  negative event cancelled / rejected).

Primary tests, fixed before any result of this analysis was seen (Holm-corrected together, 12):
for h = 20, 5, 1, all at the same predicted rank,
1. event day minus no-news day, mean e.
2. event day minus other news day, mean e  (does an extracted event say more than news presence?)
3. risk-signal day minus other event days, mean e  (the LLM's version of Laya's negative-news test).
4. out-of-sample R^2 of f(JAIS) beyond the rank-only baseline (walk-forward, purge h + 1).
Secondary (not corrected): f(Laya + JAIS) beyond rank; event types with >= 40 company-days versus
other news days; stability of tests 1-2 (halves, development / final test, Quant's calm half,
leave one company out); sensitivity with all JAIS events (PASS and REVIEW).

Not blind: v2 already found a weak next-day news-presence hint (h = 1), which motivated this run.
Explaining Quant's errors would show complementary information, not better investment results.

Run: python -m egx_mi.evaluation.news_residuals_llm --output-dir NEW_DIR
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from egx_mi.evaluation import news_residuals as nr
from egx_mi.features.event_features import (
    EVENT_DAY_FEATURES,
    daily_event_features,
    event_company_rows,
)
from egx_mi.features.sentiment_features import SENTIMENT_FEATURES

MIN_TYPE_DAYS = 40


def load_event_rows(approved_only: bool = True) -> tuple[pd.DataFrame, dict]:
    from egx_mi.models import news_analysis as na

    articles = na.load_articles()
    records, kind = na.load_llm(na.LLM_PATH)
    if kind != "real":
        raise ValueError("The residual check must use the real LLM output.")
    rows = event_company_rows(records, articles[["article_id", "trade_date"]])
    info = {"llm_articles": len(records), "event_company_rows": len(rows)}
    if approved_only:
        frame, _ = nr.build_residual_frame()
        tickers = frame.drop_duplicates("company_id").set_index("company_id")["instrument"].to_dict()
        _, feed = na.guardrail_section(tickers, na.company_names())
        decisions = {r["id"]: r["decision"] for r in feed}
        if not decisions:
            raise ValueError("No Evaluation Layer run found; cannot keep approved articles only.")
        rows = rows[rows["article_id"].map(decisions).eq("PASS")].reset_index(drop=True)
        info |= {"approved_articles": int(sum(d == "PASS" for d in decisions.values())),
                 "approved_event_company_rows": len(rows)}
    return rows, info


def build_frame(approved_only: bool = True) -> tuple[pd.DataFrame, dict, pd.DataFrame]:
    frame, laya_info = nr.build_residual_frame()
    rows, info = load_event_rows(approved_only)
    calendar = pd.DatetimeIndex(sorted(frame["trade_date"].unique()))
    rows = rows[rows["trade_date"].isin(calendar) & rows["company_id"].isin(set(frame["company_id"]))]
    daily = daily_event_features(rows, sorted(frame["company_id"].unique()), calendar)
    frame = frame.merge(daily, on=["company_id", "trade_date"], how="left", validate="one_to_one")
    event = frame["event_count"] > 0
    laya_news = frame["news_class"] != "none"
    frame["day_class"] = np.select([event, laya_news], ["event", "other_news"], "none")
    frame["risk_day"] = event & (frame["risk_signals"] > 0)
    types = rows.groupby(["company_id", "trade_date"])["event_type"].agg(lambda s: sorted(set(s))).rename("event_types")
    frame = frame.merge(types.reset_index(), on=["company_id", "trade_date"], how="left")
    return frame, laya_info | info, rows


def design(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Features with missing -> 0 (|shock| for Laya's shock), demeaned within each date."""
    x = frame[columns].astype(float).copy()
    if "sentiment_shock" in x:
        x["sentiment_shock"] = x["sentiment_shock"].abs()
    x = x.fillna(0.0)
    return x - x.groupby(frame["trade_date"]).transform("mean")


def walk_forward(frame: pd.DataFrame, resid: str, horizon: int, columns: list[str]) -> tuple[pd.Series, pd.Series]:
    """Same procedure as news_residuals.walk_forward_oos(rank_baseline=True), on any feature set."""
    use = frame[resid].notna()
    part = frame[use]
    x, y, ranks = design(part, columns).to_numpy(), part[resid].to_numpy(), part["pred_rank"].to_numpy()
    dates = np.sort(part["trade_date"].unique())
    position = np.searchsorted(dates, part["trade_date"].to_numpy())
    base, full = np.full(len(part), np.nan), np.full(len(part), np.nan)
    for start in range(nr.OOS_FIRST, len(dates), nr.OOS_STEP):
        train = position < start - (horizon + 1)
        test = (position >= start) & (position < start + nr.OOS_STEP)
        if train.sum() == 0:
            continue
        means = pd.Series(y[train]).groupby(ranks[train]).mean()
        b_train = pd.Series(ranks[train]).map(means).fillna(0).to_numpy()
        b_test = pd.Series(ranks[test]).map(means).fillna(0).to_numpy()
        scale = x[train].std(axis=0)
        scale[scale == 0] = 1.0
        xt = x[train] / scale
        beta = np.linalg.solve(xt.T @ xt + nr.OOS_ALPHA * np.eye(x.shape[1]), xt.T @ (y[train] - b_train))
        base[test], full[test] = b_test, b_test + (x[test] / scale) @ beta
    return (pd.Series(base, index=part.index).reindex(frame.index),
            pd.Series(full, index=part.index).reindex(frame.index))


def group_tests(frame: pd.DataFrame, h: int) -> dict:
    resid, block = f"resid_{h}", max(5, h)
    cls, risk = frame["day_class"], frame["risk_day"]
    pairs = {"event_minus_no_news": (cls == "event", cls == "none"),
             "event_minus_other_news": (cls == "event", cls == "other_news"),
             "risk_signal_minus_other_events": (risk, (cls == "event") & ~risk)}
    return {name: {"raw": nr.group_difference(frame, resid, a, b, block),
                   "same_pred_rank": nr.stratified_difference(frame, resid, a, b, block)}
            for name, (a, b) in pairs.items()}


def type_tests(frame: pd.DataFrame, h: int) -> dict:
    resid, block = f"resid_{h}", max(5, h)
    other = frame["day_class"] == "other_news"
    has = frame["event_types"].map(lambda v: v if isinstance(v, list) else [])
    out = {}
    for t in sorted({t for v in has for t in v}):
        mask = has.map(lambda v, t=t: t in v)
        if mask.sum() >= MIN_TYPE_DAYS:
            out[t] = nr.stratified_difference(frame, resid, mask, other, block)
    return out


def stability(frame: pd.DataFrame, h: int) -> dict:
    resid, block = f"resid_{h}", max(5, h)
    dates = np.sort(frame.loc[frame[resid].notna(), "trade_date"].unique())
    half = dates[len(dates) // 2]
    subsets = {"first_half": frame["trade_date"] < half, "second_half": frame["trade_date"] >= half,
               "development": frame["period"] == "development", "final_test": frame["period"] == "final_test",
               "quant_calm_half": frame["pred_rank"] >= nr.CALM_RANK}
    out = {}
    for name, keep in subsets.items():
        part = frame[keep]
        cls = part["day_class"]
        out[name] = {"event_minus_no_news": nr.stratified_difference(part, resid, cls == "event", cls == "none", block),
                     "event_minus_other_news": nr.stratified_difference(part, resid, cls == "event",
                                                                        cls == "other_news", block)}
    loco = {}
    for company in sorted(frame["instrument"].unique()):
        part = frame[(frame["instrument"] != company) & frame[resid].notna()]
        cls = part["day_class"]
        loco[company] = nr.stratified_difference(part, resid, cls == "event", cls == "other_news", block)["difference"]
    out["leave_one_company_out_event_minus_other_news"] = {"min": min(loco.values()), "max": max(loco.values()),
                                                           "by_company": loco}
    return out


def analyse(frame: pd.DataFrame, secondary: bool = True) -> tuple[dict, dict]:
    horizons, primary = {}, {}
    for h in nr.HORIZONS:
        resid, block = f"resid_{h}", max(5, h)
        base, jais = walk_forward(frame, resid, h, EVENT_DAY_FEATURES)
        tests = group_tests(frame, h)
        r2 = nr.oos_r2(frame, resid, jais, block, baseline=base)
        block_out = {"dates_with_target": int(frame.loc[frame[resid].notna(), "trade_date"].nunique()),
                     "tests": tests, "oos_r2_jais_beyond_rank": r2}
        if secondary:
            _, both = walk_forward(frame, resid, h, EVENT_DAY_FEATURES + SENTIMENT_FEATURES)
            block_out |= {"oos_r2_laya_plus_jais_beyond_rank": nr.oos_r2(frame, resid, both, block, baseline=base),
                          "event_types_vs_other_news": type_tests(frame, h), "stability": stability(frame, h)}
        horizons[str(h)] = block_out
        for name in tests:
            primary[f"h{h}_{name}"] = tests[name]["same_pred_rank"]["p_value"]
        primary[f"h{h}_oos_r2_jais_beyond_rank_above_0"] = r2["p_value_above_0"]
    holm = {k: {"p_value": primary[k], "holm_p": v} for k, v in nr.holm(primary).items()}
    return horizons, holm


def run(output_dir: Path) -> dict:
    if output_dir.exists():
        raise FileExistsError(f"{output_dir} already exists; choose a new --output-dir.")
    frame, info, rows = build_frame(approved_only=True)
    horizons, holm = analyse(frame)
    every, _, _ = build_frame(approved_only=False)
    sens, sens_holm = analyse(every, secondary=False)
    report = {
        "design": {"horizons": list(nr.HORIZONS), "llm_features": EVENT_DAY_FEATURES, "approved_only": True,
                   "residual": "predicted_rank - actual_rank; > 0 = riskier than Quant said",
                   "boot_samples": nr.BOOT_SAMPLES, "min_type_days": MIN_TYPE_DAYS},
        "data": info | {"scored_dates": int(frame["trade_date"].nunique()),
                        "first": f"{frame['trade_date'].min():%Y-%m-%d}", "last": f"{frame['trade_date'].max():%Y-%m-%d}",
                        "day_class_counts": frame["day_class"].value_counts().to_dict(),
                        "risk_signal_days": int(frame["risk_day"].sum()),
                        "event_rows_in_window": len(rows)},
        "horizons": horizons, "primary_tests_holm": holm,
        "sensitivity_all_events": {"day_class_counts": every["day_class"].value_counts().to_dict(),
                                   "risk_signal_days": int(every["risk_day"].sum()),
                                   "horizons": sens, "primary_tests_holm": sens_holm},
    }
    output_dir.mkdir(parents=True)
    (output_dir / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    keep = ["trade_date", "instrument", "company_id", "period", "pred_rank", "news_class", "day_class", "risk_day",
            *EVENT_DAY_FEATURES, *[c for h in nr.HORIZONS for c in (f"actual_rank_{h}", f"resid_{h}")]]
    frame[keep].to_csv(output_dir / "company_day_residuals.csv", index=False)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output-dir", type=Path, required=True)
    report = run(parser.parse_args().output_dir)
    print(json.dumps(report["primary_tests_holm"], indent=1))


if __name__ == "__main__":
    main()
