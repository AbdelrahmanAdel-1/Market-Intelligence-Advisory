"""Build the daily risk ranking (rank, light, main reason) and load it into PostgreSQL.

Uses the frozen risk ranker unchanged. For every session it ranks the 15 POC companies
from most to least volatile expected over the next 20 sessions:

    python -m egx_mi.models.risk_daily            # build and load
    python -m egx_mi.models.risk_daily --dry-run  # build and print the latest day only

Storage uses the existing tables. `predictions` holds score and rank. `model_runs.metrics`
holds the evaluation and `model_runs.config -> 'days'` holds each day's reasons and, once
20 sessions have passed, what actually happened.
"""
from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from egx_mi.features.volatility_features import read_qlib_returns
from egx_mi.models import risk_ranker as rr
from egx_mi.models import risk_reasons
from egx_mi.models.business_criteria_experiment import (
    development_panel,
    walk_forward_blocks,
)
from egx_mi.models.risk_ranker_final_test import FINAL_LAST_PRICE, FINAL_START
from egx_mi.models.risk_reasons import FEATURE_LABELS, GROUPS
from egx_mi.models.risk_value_report import LARGE_FALL, LIGHTS, lights
from egx_mi.models.train_ranker import ROOT
from egx_mi.models.volatility_experiment import load_experiment_config, load_rounds

MODEL_LABEL = "A_quant_only_risk_ranker"


def build_daily_frame(last_date: str) -> tuple[pd.DataFrame, list[str], dict[str, str]]:
    """Like ``risk_ranker.build_frame`` but keeps recent dates whose outcome is still unknown."""
    cfg = load_experiment_config()
    panel = development_panel(load_rounds(cfg)[0])
    company_ids = panel.drop_duplicates("instrument").set_index("instrument")["company_id"].to_dict()
    names, qlib_dir = sorted(company_ids), ROOT / cfg["qlib_dir"]
    qlib = read_qlib_returns(qlib_dir, names, last_date).pivot(
        index="trade_date", columns="instrument", values="qlib_return")
    official = panel.pivot(index="trade_date", columns="instrument", values="daily_adjusted_return")
    returns = official.combine_first(qlib).loc[qlib.index]
    raw = {f: rr.read_field(qlib_dir, names, f, last_date) for f in ("high", "low", "close", "volume")}
    features = rr.past_features(returns, np.log(raw["high"] / raw["low"]), raw["close"] * raw["volume"])
    dates = returns.index[returns.index >= panel["trade_date"].min()]
    frame = rr.to_long({**features, "future_vol": rr.future_volatility(returns),
                        "future_drawdown": rr.future_drawdown(returns)}, dates)
    return frame, list(features), company_ids


def contributions(frame: pd.DataFrame, features: list[str], first: int) -> tuple[pd.DataFrame, pd.Series]:
    """Each feature's exact share of the ridge score, and the score without its intercept."""
    ranks = frame.groupby("trade_date")[features].rank(pct=True).fillna(0.5) - 0.5
    target = frame.groupby("trade_date")["future_vol"].rank(pct=True)
    dates = np.sort(frame["trade_date"].unique())
    parts = pd.DataFrame(np.nan, index=frame.index, columns=features)
    intercept = pd.Series(np.nan, index=frame.index)
    for train_at, test_at in walk_forward_blocks(len(dates), first, rr.HORIZON + 1, rr.STEP):
        train = frame["trade_date"].isin(dates[train_at])
        test = frame["trade_date"].isin(dates[test_at])
        model = Ridge(alpha=rr.ALPHA).fit(ranks[train], target[train])
        parts.loc[test] = ranks[test].to_numpy() * model.coef_
        intercept[test] = model.intercept_
    return parts, parts.sum(axis=1, min_count=1) + intercept


def build_table(last_date: str = FINAL_LAST_PRICE) -> tuple[pd.DataFrame, dict[str, str]]:
    frame, features, company_ids = build_daily_frame(last_date)
    dates = np.sort(frame["trade_date"].unique())
    final = int(np.searchsorted(dates, np.datetime64(pd.Timestamp(FINAL_START))))
    # Same retraining schedule as the two published evaluations, so the scores are the same.
    late = frame["trade_date"] >= pd.Timestamp(FINAL_START)
    early_parts, early = contributions(frame, features, rr.FIRST_TEST_DATE)
    late_parts, later = contributions(frame, features, final)
    parts, score = early_parts.where(~late, late_parts), early.where(~late, later)
    expected = rr.walk_forward_ridge(frame, features).where(~late, rr.walk_forward_ridge(frame, features, first=final))
    if not np.allclose(score, expected, equal_nan=True, atol=1e-9):
        raise RuntimeError("Reasons do not add up to the frozen model's scores.")
    keep = score.notna()
    # Measured from that day's average company, so one day's pushes add up to score - average score.
    parts = parts - parts.groupby(frame["trade_date"]).transform("mean")
    table = frame[keep].assign(score=score[keep])
    by_date = table.groupby("trade_date")
    table["rank"] = by_date["score"].rank(ascending=False, method="first").astype(int)
    table["light"] = lights(table)
    table["actual_rank"] = by_date["future_vol"].rank(ascending=False, method="first")
    places = by_date[features].rank(ascending=False, method="min").astype(int)
    table = table.join(parts.loc[table.index].add_prefix("push_")).join(places.add_prefix("place_"))
    table = table.join(by_date[features].transform("median").add_prefix("median_"))
    sizes = by_date["instrument"].transform("size")
    table["notes"] = [risk_reasons.group_notes(
        *({f: row[prefix + f] for f in features} for prefix in ("", "median_", "place_", "push_")), int(size))
        for row, size in zip(table.to_dict("records"), sizes, strict=True)]
    main = [risk_reasons.main_note(n, light) for n, light in zip(table["notes"], table["light"], strict=True)]
    table["reason"], table["evidence"] = [m[0] for m in main], [m[1] for m in main]
    return table.reset_index(drop=True), company_ids


def evaluation(table: pd.DataFrame) -> dict:
    """Results for the two published periods, recomputed from the table being loaded."""
    periods = {"development": table["trade_date"] <= pd.Timestamp("2022-03-16"),
               "final_test": table["trade_date"] >= pd.Timestamp(FINAL_START)}
    out = {}
    for name, when in periods.items():
        part = table[when & table["future_vol"].notna()].reset_index(drop=True)
        report = rr.evaluate(part, {"risk_ranker": part["score"]})
        fell = part["future_drawdown"] > LARGE_FALL
        out[name] = {
            "first": report["first"], "last": report["last"], "dates": report["test_dates"],
            "ndcg_at_3": report["scores"]["risk_ranker"]["ndcg_at_3"], "random_ndcg_at_3": report["random_ndcg_at_3"],
            "large_fall_rate": {c: float(fell[part["light"] == c].mean()) for c in LIGHTS},
        }
    return out


def importance(table: pd.DataFrame) -> dict[str, float]:
    """Average size of each feature's push, over every company and day."""
    return {f: float(table[f"push_{f}"].abs().mean()) for f in FEATURE_LABELS}


def group_importance(table: pd.DataFrame) -> dict[str, float]:
    """Share of the model per group. Pushes are added within a group first, so opposite ones cancel."""
    size = {g: float(table[[f"push_{f}" for f in features]].sum(axis=1).abs().mean())
            for g, (_, features, _, _) in GROUPS.items()}
    return {g: value / sum(size.values()) for g, value in size.items()}


def explain_config(table: pd.DataFrame) -> dict:
    sizes, shares = importance(table), group_importance(table)
    return {"groups": [{"id": g, "label": GROUPS[g][0], "share": shares[g]} for g in GROUPS],
            "features": [{"id": f, "label": FEATURE_LABELS[f], "unit": risk_reasons.unit(f), "group": g, "size": sizes[f]}
                         for g, (_, features, _, _) in GROUPS.items() for f in features]}


def day_details(table: pd.DataFrame, company_ids: dict[str, str]) -> dict:
    def known(value: float) -> float | None:
        return None if pd.isna(value) else float(value)

    days: dict[str, dict] = {}
    for row in table.itertuples():
        days.setdefault(f"{row.trade_date:%Y-%m-%d}", {})[company_ids[row.instrument]] = {
            "ticker": row.instrument, "reason": row.reason, "evidence": row.evidence, "daily_move_20": known(row.vol_20),
            "actual_rank": None if pd.isna(row.actual_rank) else int(row.actual_rank),
            "largest_fall": known(row.future_drawdown),
            # feature -> [push on the score, place that day (1 = highest), value, median of the companies]
            "pushes": {f: [round(getattr(row, f"push_{f}"), 6), int(getattr(row, f"place_{f}")),
                           risk_reasons.plain_value(f, getattr(row, f)),
                           risk_reasons.plain_value(f, getattr(row, f"median_{f}"))] for f in FEATURE_LABELS},
            "notes": {g: {"headline": n["headline"], "evidence": n["evidence"]} for g, n in row.notes.items()},
        }
    return days


def load(conn, table: pd.DataFrame, company_ids: dict[str, str]) -> int:
    """Replace this model's previous run in one transaction; other runs are not touched."""
    config = {"horizon_sessions": rr.HORIZON, "alpha": rr.ALPHA, "large_fall": LARGE_FALL,
              "explain": explain_config(table),
              "days": day_details(table, company_ids)}
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("DELETE FROM model_runs WHERE model_label = %s", (MODEL_LABEL,))
        cur.execute("INSERT INTO model_runs (model_label, config, metrics) VALUES (%s, %s, %s) RETURNING run_id",
                    (MODEL_LABEL, json.dumps(config), json.dumps(evaluation(table))))
        run_id = cur.fetchone()[0]
        cur.executemany(
            "INSERT INTO predictions (run_id, company_id, trade_date, score, rank) VALUES (%s, %s, %s, %s, %s)",
            [(run_id, company_ids[r.instrument], r.trade_date.date(), float(r.score), int(r.rank))
             for r in table.itertuples()])
    return run_id


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="print the latest day without touching the database")
    args = parser.parse_args()
    table, company_ids = build_table()
    latest = table[table["trade_date"] == table["trade_date"].max()].sort_values("rank")
    print(f"{table['trade_date'].nunique()} days, latest {latest['trade_date'].iloc[0]:%Y-%m-%d}")
    print(latest[["rank", "instrument", "light", "reason"]].to_string(index=False))
    if args.dry_run:
        return
    from egx_mi.db import connect
    with connect() as conn:
        print(f"Loaded as run {load(conn, table, company_ids)} ({MODEL_LABEL})")


if __name__ == "__main__":
    main()
