"""Naive baseline for the risk ranking: recent volatility persists.

RULE (fixed before any result was looked at; one window, nothing else tried):
    On each prediction date t, rank the 15 POC companies by their trailing 20-session realised
    volatility: the sample standard deviation of the last 20 daily returns up to and including t
    (``risk_ranker.trailing_volatility``). The target is the very same quantity over the 20 returns
    t+2 ... t+21 (``risk_ranker.future_volatility`` is defined from it). Highest volatility = rank 1.
    A company without 20 returns up to t ranks last; ties keep the alphabetical ticker order.

It is evaluated on exactly the days and metrics of models A-D (99 development days, 42 unseen days,
the same actual ranks) and compared with model A (the price model, its stored predictions; nothing
is retrained). It is stored as a baseline, not as a model.

Confidence intervals: the project's block bootstrap (20-day blocks, wrap-around) is the main
method. ``sensitivity`` also reports 10- and 30-day blocks and 20-day blocks without wrap-around for
A vs baseline, B vs A, C vs A and D vs A, every one of them, NDCG@3.

    python -X utf8 -m egx_mi.models.naive_baseline            # compute and load the baseline run
    python -X utf8 -m egx_mi.models.naive_baseline --dry-run  # compute and print only
"""
from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd

from egx_mi.config import SETTINGS
from egx_mi.evaluation import block_bootstrap as bb
from egx_mi.evaluation import ranking_scorecard as sc
from egx_mi.models import risk_ranker as rr
from egx_mi.models.risk_ranker_final_test import FINAL_LAST_PRICE, FINAL_START
from egx_mi.models.sentiment_daily import DEV_LAST_TEST

LABEL = "BASELINE_trailing_vol_20"
KIND = "baseline"
RULE = ("Rank the 15 companies by trailing 20-session realised volatility: the standard deviation of the last "
        "20 daily returns up to and including the prediction date, the same measure as the target.")
MODEL_RUNS = {"price": "A_quant_only_risk_ranker", "sentiment": "news_analysis_layer",
              "analysis": "C_price_news_analysis_risk_ranker", "newsOnly": "D_news_only_risk_ranker"}
COMPARISONS = (("price_vs_baseline", "Price model vs baseline"), ("sentiment_vs_price", "Price + sentiment vs price"),
               ("analysis_vs_price", "Price + news analysis vs price"), ("newsOnly_vs_price", "News only vs price"))
PERIODS = (("development", "Development"), ("final_test", "Unseen test"))
TICKERS: dict[str, str] = SETTINGS["poc"]["companies"]  # ticker -> company id


def baseline_rank(day: pd.DataFrame) -> pd.Series:
    """Rank 1 = highest trailing volatility on that day; missing volatility ranks last."""
    order = day.sort_values(["trailing_vol", "instrument"], ascending=[False, True], na_position="last")
    return pd.Series(np.arange(1, len(order) + 1), index=order.index).reindex(day.index)


def period_of(dates: pd.Series) -> pd.Series:
    return np.where(dates <= pd.Timestamp(DEV_LAST_TEST), "development", "final_test")


def build_table(days: set[pd.Timestamp], a_ranks: pd.DataFrame) -> pd.DataFrame:
    """One row per company-day of the evaluation days: actual, baseline and price-model ranks.

    ``a_ranks`` has instrument, trade_date and rank (model A's stored predictions). The frames are
    built exactly as for models B-D: development prices for the development days, prices up to
    FINAL_LAST_PRICE for the unseen days.
    """
    parts = []
    for last, keep in ((None, lambda d: d <= pd.Timestamp(DEV_LAST_TEST)),
                       (FINAL_LAST_PRICE, lambda d: d >= pd.Timestamp(FINAL_START))):
        frame, _ = rr.build_frame(last_date=last)
        parts.append(frame[keep(frame["trade_date"]) & frame["trade_date"].isin(days)])
    table = pd.concat(parts, ignore_index=True)[["trade_date", "instrument", "trailing_vol", "future_vol"]]
    by_date = table.groupby("trade_date")
    table["actual_rank"] = by_date["future_vol"].rank(ascending=False, method="first")
    table["baseline_rank"] = pd.concat([baseline_rank(g) for _, g in by_date]).reindex(table.index).astype(int)
    table = table.merge(a_ranks.rename(columns={"rank": "price_rank"}), on=["trade_date", "instrument"],
                        how="left", validate="one_to_one")
    if table["price_rank"].isna().any():
        raise ValueError("Model A has no stored rank for some evaluation company-days.")
    table["price_rank"] = table["price_rank"].astype(int)
    table["period"] = period_of(table["trade_date"])
    return table.sort_values(["trade_date", "instrument"], ignore_index=True)


def compare(table: pd.DataFrame) -> dict:
    """Price model minus baseline, every metric, per period, with the main 20-day interval."""
    from egx_mi.models.news_analysis import compare_scorecard

    work = table.assign(rank_M0=table["baseline_rank"], rank_model=table["price_rank"])
    by_metric, scores = compare_scorecard(work, "rank_model")
    periods = []
    for key, label in PERIODS:
        part = work[work["period"] == key]
        m = by_metric.get(key)
        if part.empty or m is None:
            continue
        periods.append({"key": key, "label": label, "first": f"{part['trade_date'].min():%Y-%m-%d}",
                        "last": f"{part['trade_date'].max():%Y-%m-%d}", "dates": int(part["trade_date"].nunique()),
                        "metrics": {k: {"baseline": v["price"], "price": v["news"], "random": v["random"],
                                        "difference": v["difference"], "low": v["low"], "high": v["high"],
                                        "daysBetter": v["daysBetter"], "daysSame": v["daysSame"],
                                        "daysWorse": v["daysWorse"]} for k, v in m.items()}})
    daily = [{"date": d, "baseline": s["ndcg_3"][0], "price": s["ndcg_3"][1]} for d, s in sorted(scores.items())]
    return {"rule": RULE, "periods": periods, "daily": daily}


def daily_differences(table: pd.DataFrame, stored: dict[str, list[dict]]) -> dict[str, dict[str, np.ndarray]]:
    """Per comparison and period, the day-by-day NDCG@3 differences in date order.

    A vs baseline is scored from ``table``; B, C and D vs A come from their stored comparisons
    (``stored[model]`` = that run's compare->daily list), unchanged.
    """
    out: dict[str, dict[str, np.ndarray]] = {}
    for key, _ in PERIODS:
        part = table[table["period"] == key]
        a = sc.daily_table(part, "price_rank")["ndcg_3"]
        b = sc.daily_table(part, "baseline_rank")["ndcg_3"]
        out.setdefault("price_vs_baseline", {})[key] = (a - b).sort_index().to_numpy()
    for model in ("sentiment", "analysis", "newsOnly"):
        rows = sorted(stored[model], key=lambda r: r["date"])
        for key, _ in PERIODS:
            out.setdefault(f"{model}_vs_price", {})[key] = np.array(
                [r["scores"]["ndcg_3"][1] - r["scores"]["ndcg_3"][0] for r in rows if r["period"] == key])
    return out


def sensitivity(diffs: dict[str, dict[str, np.ndarray]]) -> list[dict]:
    """Every comparison x period x interval method. All rows are reported; none is preferred."""
    labels = dict(COMPARISONS)
    rows = []
    for key, label in COMPARISONS:
        for period, period_label in PERIODS:
            values = diffs[key][period]
            rows.append({"comparison": key, "label": labels[key], "period": period, "periodLabel": period_label,
                         **bb.sensitivity(values)})
    return rows


# ---------------------------------------------------------------- database

def read_inputs(conn) -> tuple[set[pd.Timestamp], pd.DataFrame, dict[str, list[dict]]]:
    """Evaluation days (those of models B-D), model A's stored ranks and the stored comparisons."""
    instrument = {cid: t for t, cid in TICKERS.items()}
    days = {pd.Timestamp(r[0]) for r in conn.execute(
        "SELECT DISTINCT p.trade_date FROM predictions p WHERE p.run_id = "
        "(SELECT run_id FROM model_runs WHERE model_label = %s ORDER BY run_id DESC LIMIT 1)",
        (MODEL_RUNS["analysis"],)).fetchall()}
    a = pd.DataFrame(conn.execute(
        "SELECT p.trade_date, p.company_id, p.rank FROM predictions p WHERE p.run_id = "
        "(SELECT run_id FROM model_runs WHERE model_label = %s ORDER BY run_id DESC LIMIT 1)",
        (MODEL_RUNS["price"],)).fetchall(), columns=["trade_date", "company_id", "rank"])
    a = a.assign(trade_date=pd.to_datetime(a["trade_date"]), instrument=a["company_id"].map(instrument))
    stored = {}
    for model in ("sentiment", "analysis", "newsOnly"):
        row = conn.execute("SELECT config->'compare'->'daily' FROM model_runs WHERE model_label = %s "
                           "ORDER BY run_id DESC LIMIT 1", (MODEL_RUNS[model],)).fetchone()
        if row is None or row[0] is None:
            raise ValueError(f"No stored comparison for the {model} model.")
        stored[model] = row[0]
    return days, a[["trade_date", "instrument", "rank"]], stored


def load(conn, table: pd.DataFrame, block: dict, rows: list[dict]) -> int:
    """Replace the previous baseline run in one transaction; the model runs are not touched."""
    config = {"kind": KIND, "rule": RULE, "horizon_sessions": rr.HORIZON, "compare": block, "sensitivity": rows,
              "bootstrap": {"samples": bb.SAMPLES, "seed": bb.SEED, "methods": list(bb.SENSITIVITY), "metric": "ndcg_3"}}
    metrics = {p["key"]: {"ndcg_at_3": p["metrics"]["ndcg_3"]["baseline"], "days": p["dates"]} for p in block["periods"]}
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("DELETE FROM model_runs WHERE model_label = %s", (LABEL,))
        cur.execute("INSERT INTO model_runs (model_label, config, metrics) VALUES (%s, %s, %s) RETURNING run_id",
                    (LABEL, json.dumps(config), json.dumps(metrics)))
        run_id = cur.fetchone()[0]
        cur.executemany(
            "INSERT INTO predictions (run_id, company_id, trade_date, score, rank) VALUES (%s, %s, %s, %s, %s)",
            [(run_id, TICKERS[r.instrument], r.trade_date.date(), None if pd.isna(r.trailing_vol) else float(r.trailing_vol),
              int(r.baseline_rank)) for r in table.itertuples()])
    return run_id


def print_results(block: dict, rows: list[dict]) -> None:
    print("Price model (A) minus baseline, NDCG@3, 20-day blocks:")
    for p in block["periods"]:
        m = p["metrics"]["ndcg_3"]
        print(f"  {p['label']:12s} {p['dates']:3d} days  baseline {m['baseline']:.4f}  A {m['price']:.4f}  "
              f"diff {m['difference']:+.4f} [{m['low']:+.4f}, {m['high']:+.4f}]  random {m['random']:.4f}")
    print("Interval sensitivity (NDCG@3 differences):")
    for r in rows:
        cells = "  ".join(f"{s['key']} [{r[s['key']][0]:+.4f}, {r[s['key']][1]:+.4f}]" for s in bb.SENSITIVITY)
        print(f"  {r['label']:32s} {r['periodLabel']:12s} {r['days']:3d}d  mean {r['mean']:+.4f}  {cells}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    from egx_mi.db import connect

    with connect() as conn:
        days, a_ranks, stored = read_inputs(conn)
        table = build_table(days, a_ranks)
        counts = table.groupby("period")["trade_date"].nunique().to_dict()
        if counts != {"development": 99, "final_test": 42}:
            raise ValueError(f"Expected 99 development and 42 unseen days, got {counts}.")
        block = compare(table)
        rows = sensitivity(daily_differences(table, stored))
        print_results(block, rows)
        if not args.dry_run:
            print(f"loaded as run {load(conn, table, block, rows)} ({LABEL})")


if __name__ == "__main__":
    main()
