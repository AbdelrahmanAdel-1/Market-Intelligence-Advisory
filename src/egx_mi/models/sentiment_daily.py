"""Explain the price + sentiment risk ranker day by day, in the same form as the price-only one.

The model is the sentiment experiment's M6 (fixed transform): the frozen risk ranker's Ridge with
the six Laya sentiment features added, retrained on the same walk-forward schedule over the
development period and the unseen test. It is linear, so each day's score splits exactly into one
push per feature, like ``risk_daily``:

    python -X utf8 -m egx_mi.models.sentiment_daily            # build and load
    python -X utf8 -m egx_mi.models.sentiment_daily --dry-run  # build and check only

The ranks are checked against the saved experiment (rank_by_rank.csv) when it is there. Stored in
``model_runs`` (label B_price_sentiment_risk_ranker) and ``predictions``, as the price model is.
"""
from __future__ import annotations

import argparse
import json
import math

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from egx_mi.evaluation import news_residuals as nr
from egx_mi.features.sentiment_features import (
    SENTIMENT_FEATURES,
    build_daily_sentiment_features,
    expand_article_companies,
)
from egx_mi.models import risk_ranker as rr
from egx_mi.models import risk_reasons
from egx_mi.models.business_criteria_experiment import walk_forward_blocks
from egx_mi.models.risk_daily import build_daily_frame
from egx_mi.models.risk_ranker_final_test import FINAL_LAST_PRICE, FINAL_START
from egx_mi.models.risk_value_report import LARGE_FALL, LIGHTS, lights
from egx_mi.models.train_ranker import ROOT

MODEL_LABEL = "B_price_sentiment_risk_ranker"
DEV_LAST_TEST = "2022-03-16"
CLIP = 3.0  # the experiment's fixed transform
EXPERIMENT = ROOT / "data" / "processed" / "ranking" / "sentiment_comparison_dev_final" / "rank_by_rank.csv"

NEWS_GROUP = ("News tone (Laya)", SENTIMENT_FEATURES)
GROUPS = {**{g: (label, features) for g, (label, features, _, _) in risk_reasons.GROUPS.items()}, "news": NEWS_GROUP}
FEATURE_LABELS = {**risk_reasons.FEATURE_LABELS,
                  "net_sentiment": "Net tone", "negative_sentiment": "Negative probability",
                  "news_intensity": "Number of articles", "sentiment_dispersion": "Disagreement between articles",
                  "sentiment_trend": "Tone against the last 5 sessions", "sentiment_shock": "Tone surprise (20 sessions)"}
TONE = 0.2  # net tone beyond +-0.2 reads as clearly positive or negative


def unit(feature: str) -> str:
    if feature in SENTIMENT_FEATURES:
        return {"negative_sentiment": "pct", "news_intensity": "count"}.get(feature, "num")
    return risk_reasons.unit(feature)


def plain_value(feature: str, value: float) -> float | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    if feature == "news_intensity":
        return float(round(math.expm1(value)))
    if feature in SENTIMENT_FEATURES:
        return float(value)
    return risk_reasons.plain_value(feature, value)


def daily_sentiment() -> tuple[pd.DataFrame, dict[str, str]]:
    """The six features on the full calendar, exactly as the experiment built them."""
    full, _, company_ids = build_daily_frame(FINAL_LAST_PRICE)
    dates = pd.DatetimeIndex(full["trade_date"].drop_duplicates()).sort_values()
    associations = expand_article_companies(pd.read_json(nr.SENTIMENT_PATH, lines=True))
    associations = associations[associations["trade_date"].isin(dates)]
    return build_daily_sentiment_features(associations, sorted(set(company_ids.values())), dates), company_ids


def contributions(frame: pd.DataFrame, price: list[str], first: int) -> tuple[pd.DataFrame, pd.Series]:
    """Each feature's exact share of the Ridge score on the test rows, and the score itself."""
    price_x = frame.groupby("trade_date")[price].rank(pct=True).fillna(0.5) - 0.5
    target = frame.groupby("trade_date")["future_vol"].rank(pct=True)
    dates = np.sort(frame["trade_date"].unique())
    features = [*price, *SENTIMENT_FEATURES]
    parts = pd.DataFrame(np.nan, index=frame.index, columns=features)
    score = pd.Series(np.nan, index=frame.index)
    for train_at, test_at in walk_forward_blocks(len(dates), first, rr.HORIZON + 1, rr.STEP):
        train = frame["trade_date"].isin(dates[train_at])
        test = frame["trade_date"].isin(dates[test_at])
        std = frame.loc[train, SENTIMENT_FEATURES].std(ddof=0).replace(0, np.nan)
        sent = (frame[SENTIMENT_FEATURES] / std).clip(-CLIP, CLIP).fillna(0.0)
        x = pd.concat([price_x, sent], axis=1)
        model = Ridge(alpha=rr.ALPHA).fit(x[train], target[train])
        parts.loc[test] = x[test].to_numpy() * model.coef_
        score[test] = model.predict(x[test])
    return parts, score


def period_table(frame: pd.DataFrame, price: list[str], first: int, keep: pd.Series) -> pd.DataFrame:
    parts, score = contributions(frame, price, first)
    rows = keep & score.notna()
    return frame[rows].assign(score=score[rows]).join(parts[rows].add_prefix("push_"))


def news_note(row: dict, push: float) -> dict:
    """Headline and evidence for the news factor, with the figures behind it."""
    articles = plain_value("news_intensity", row["news_intensity"]) or 0
    if not articles:
        return {"headline": "No news this session", "side": 0, "push": push,
                "evidence": "No article about the company was published for this session, so its news features "
                            "are zero. Any effect shown comes only from comparing it with companies that had news."}
    net, negative, trend = row["net_sentiment"], row["negative_sentiment"], row["sentiment_trend"]
    tone = "Negative news" if net <= -TONE else "Positive news" if net >= TONE else "Mixed or neutral news"
    count = f"{int(articles)} article{'s' if articles != 1 else ''}"
    change = "" if trend is None or math.isnan(trend) else (
        f"; {'more positive' if trend > 0 else 'more negative'} than its last five sessions by {abs(trend):.2f}")
    return {"headline": tone, "side": int(np.sign(push)) if abs(push) >= 0.005 else 0, "push": push,
            "evidence": f"{count} this session. Laya's average negative probability {negative * 100:.0f}% and net "
                        f"tone {net:+.2f} on a scale of -1 to +1{change}."}


def build_table() -> tuple[pd.DataFrame, list[str], dict[str, str]]:
    daily, company_ids = daily_sentiment()
    tables, price = [], []
    for last, first_date, keep_rule in ((None, None, lambda d: d <= pd.Timestamp(DEV_LAST_TEST)),
                                        (FINAL_LAST_PRICE, FINAL_START, lambda d: d >= pd.Timestamp(FINAL_START))):
        frame, price = rr.build_frame(last_date=last)
        frame = frame.assign(company_id=frame["instrument"].map(company_ids)).merge(
            daily, on=["company_id", "trade_date"], how="left", validate="one_to_one")
        dates = np.sort(frame["trade_date"].unique())
        first = rr.FIRST_TEST_DATE if first_date is None else int(np.searchsorted(dates, np.datetime64(pd.Timestamp(first_date))))
        table = period_table(frame, price, first, keep_rule(frame["trade_date"]))
        tables.append(table.assign(period="development" if first_date is None else "final_test"))
    table = pd.concat(tables, ignore_index=True)
    features = [*price, *SENTIMENT_FEATURES]

    pushes = table[[f"push_{f}" for f in features]]
    table[pushes.columns] = pushes - pushes.groupby(table["trade_date"]).transform("mean")
    by_date = table.groupby("trade_date")
    table["rank"] = by_date["score"].rank(ascending=False, method="first").astype(int)
    table["light"] = lights(table)
    table["actual_rank"] = by_date["future_vol"].rank(ascending=False, method="first")
    places = by_date[features].rank(ascending=False, method="min")
    table = table.join(places.add_prefix("place_")).join(by_date[features].transform("median").add_prefix("median_"))
    sizes = by_date["instrument"].transform("size")
    notes = []
    for row, size in zip(table.to_dict("records"), sizes, strict=True):
        values, medians, pushes = ({f: row[prefix + f] for f in price} for prefix in ("", "median_", "push_"))
        n = risk_reasons.group_notes(values, medians, {f: int(row["place_" + f]) for f in price}, pushes, int(size))
        n["news"] = news_note(row, sum(row["push_" + f] for f in SENTIMENT_FEATURES))
        notes.append(n)
    table["notes"] = notes
    main = [risk_reasons.main_note(n, light) for n, light in zip(table["notes"], table["light"], strict=True)]
    table["reason"], table["evidence"] = [m[0] for m in main], [m[1] for m in main]
    return table, features, company_ids


def check_against_experiment(table: pd.DataFrame) -> int | None:
    """Rows whose rank differs from the experiment's saved M6 ranks (None when it is not saved)."""
    if not EXPERIMENT.exists():
        return None
    saved = pd.read_csv(EXPERIMENT, parse_dates=["trade_date"])[["trade_date", "instrument", "rank_M6_fixed"]]
    both = table[["trade_date", "instrument", "rank"]].merge(saved, on=["trade_date", "instrument"], validate="one_to_one")
    if len(both) != len(table):
        raise RuntimeError(f"Only {len(both)} of {len(table)} rows are in the saved experiment.")
    return int((both["rank"] != both["rank_M6_fixed"]).sum())


def evaluation(table: pd.DataFrame) -> dict:
    out = {}
    for name, part in table.groupby("period"):
        part = part.reset_index(drop=True)
        report = rr.evaluate(part, {"risk_ranker": part["score"]})
        fell = part["future_drawdown"] > LARGE_FALL
        out[name] = {"first": report["first"], "last": report["last"], "dates": report["test_dates"],
                     "ndcg_at_3": report["scores"]["risk_ranker"]["ndcg_at_3"],
                     "random_ndcg_at_3": report["random_ndcg_at_3"],
                     "large_fall_rate": {c: float(fell[part["light"] == c].mean()) for c in LIGHTS}}
    return out


def explain_config(table: pd.DataFrame) -> dict:
    sizes = {f: float(table[f"push_{f}"].abs().mean()) for g in GROUPS.values() for f in g[1]}
    group_size = {g: float(table[[f"push_{f}" for f in features]].sum(axis=1).abs().mean())
                  for g, (_, features) in GROUPS.items()}
    total = sum(group_size.values())
    return {"groups": [{"id": g, "label": label, "share": group_size[g] / total} for g, (label, _) in GROUPS.items()],
            "features": [{"id": f, "label": FEATURE_LABELS[f], "unit": unit(f), "group": g, "size": sizes[f]}
                         for g, (_, features) in GROUPS.items() for f in features]}


def day_details(table: pd.DataFrame, features: list[str], company_ids: dict[str, str]) -> dict:
    def known(value) -> float | None:
        return None if value is None or pd.isna(value) else float(value)

    days: dict[str, dict] = {}
    for row in table.to_dict("records"):
        days.setdefault(f"{row['trade_date']:%Y-%m-%d}", {})[company_ids[row["instrument"]]] = {
            "ticker": row["instrument"], "reason": row["reason"], "evidence": row["evidence"],
            "daily_move_20": known(row["vol_20"]),
            "actual_rank": None if pd.isna(row["actual_rank"]) else int(row["actual_rank"]),
            "largest_fall": known(row["future_drawdown"]),
            # feature -> [push, place (1 = highest; null without news), value, median of the companies]
            "pushes": {f: [round(row[f"push_{f}"], 6), None if pd.isna(row[f"place_{f}"]) else int(row[f"place_{f}"]),
                           plain_value(f, row[f]), plain_value(f, row[f"median_{f}"])] for f in features},
            "notes": {g: {"headline": n["headline"], "evidence": n["evidence"]} for g, n in row["notes"].items()},
        }
    return days


def load(conn, table: pd.DataFrame, features: list[str], company_ids: dict[str, str]) -> int:
    """Replace this model's previous run in one transaction; other runs are not touched."""
    config = {"horizon_sessions": rr.HORIZON, "alpha": rr.ALPHA, "large_fall": LARGE_FALL, "clip": CLIP,
              "sentiment_features": SENTIMENT_FEATURES, "explain": explain_config(table),
              "days": day_details(table, features, company_ids)}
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
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    table, features, company_ids = build_table()
    differ = check_against_experiment(table)
    if differ:
        raise RuntimeError(f"{differ} ranks differ from the saved experiment.")
    print(f"{table['trade_date'].nunique()} days, {len(table)} rows; "
          f"{'matches the saved experiment' if differ == 0 else 'experiment not saved, not checked'}.")
    if args.dry_run:
        return
    from egx_mi.db import connect

    with connect() as conn:
        print(f"Loaded as run {load(conn, table, features, company_ids)} ({MODEL_LABEL})")


if __name__ == "__main__":
    main()
