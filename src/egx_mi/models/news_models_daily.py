"""Train and explain the two news analysis risk models, in the same form as the other two.

* analysis  (C_price_news_analysis_risk_ranker): the price model's 11 features, Laya's six tone
  features and four LLM event features. "Price + news analysis model" in the app.
* newsOnly  (D_news_only_risk_ranker): Laya's six tone features and the four event features, no
  prices. "News analysis model" in the app.

Both use exactly the procedure of the price + sentiment model (egx_mi.models.sentiment_daily):
the frozen risk ranker's Ridge (alpha, 20-session target, purged expanding walk-forward, step 8),
retrained on the same schedule over the development period and the unseen test, with the news
features scaled by their training standard deviation and clipped at +-3. No setting was tuned.

LLM event features (company-day, known at the close of t; only articles the Evaluation Layer
approved, PASS), summed over the last 20 sessions up to and including t:
    events_20          approved JAIS events naming the company (log1p in the model)
    pending_events_20  of which still proposed, announced or approved (log1p)
    risk_signals_20    strong negative events, or negative events cancelled / rejected (log1p)
    event_tone_20      confidence-weighted mean event sentiment, -1 to +1 (missing without events)

The models are linear, so each day's score splits exactly into one push per feature. Each run also
stores a day-by-day comparison with the price model (same rows, same metrics, paired 95% interval).

    python -X utf8 -m egx_mi.models.news_models_daily            # build and load both
    python -X utf8 -m egx_mi.models.news_models_daily --dry-run  # build and print the scores only
"""
from __future__ import annotations

import argparse
import json
import math

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from egx_mi.features.event_features import event_company_rows
from egx_mi.features.sentiment_features import SENTIMENT_FEATURES
from egx_mi.models import risk_ranker as rr
from egx_mi.models import risk_reasons
from egx_mi.models import sentiment_daily as sd
from egx_mi.models.business_criteria_experiment import walk_forward_blocks
from egx_mi.models.risk_ranker_final_test import FINAL_LAST_PRICE, FINAL_START
from egx_mi.models.risk_value_report import LARGE_FALL, lights

WINDOW = 20
EVENT_FEATURES = ["events_20", "pending_events_20", "risk_signals_20", "event_tone_20"]
COUNTS = EVENT_FEATURES[:3]
EVENT_LABELS = {"events_20": "News events, 20 sessions", "pending_events_20": "Pending events, 20 sessions",
                "risk_signals_20": "Strong negative events, 20 sessions", "event_tone_20": "Event tone, 20 sessions"}
NEWS_FEATURES = [*SENTIMENT_FEATURES, *EVENT_FEATURES]
FEATURE_LABELS = {**sd.FEATURE_LABELS, **EVENT_LABELS}
TONE_GROUP = ("News tone (Laya)", SENTIMENT_FEATURES)
EVENT_GROUP = ("News events (LLM)", EVENT_FEATURES)
PRICE_GROUPS = {g: (label, features) for g, (label, features, _, _) in risk_reasons.GROUPS.items()}

MODELS = {
    "analysis": {"label": "C_price_news_analysis_risk_ranker", "prices": True},
    "newsOnly": {"label": "D_news_only_risk_ranker", "prices": False},
}


# ---------------------------------------------------------------- features

def daily_events(company_ids: dict[str, str], calendar: pd.DatetimeIndex) -> tuple[pd.DataFrame, dict]:
    """The four 20-session event features on the full calendar, from approved JAIS events only."""
    from egx_mi.models import news_analysis as na

    articles = na.load_articles()
    records, kind = na.load_llm(na.LLM_PATH)
    if kind != "real":
        raise ValueError("The news models must learn from the real LLM output.")
    tickers = {c: i for i, c in company_ids.items()}
    _, feed = na.guardrail_section(tickers, na.company_names())
    decisions = {r["id"]: r["decision"] for r in feed}
    if not decisions:
        raise ValueError("No Evaluation Layer run found: only approved (PASS) articles may feed features.")
    rows = event_company_rows(records, articles[["article_id", "trade_date"]])
    rows = rows[rows["article_id"].map(decisions).eq("PASS") & rows["company_id"].isin(tickers)
                & rows["trade_date"].isin(calendar)]
    rows = rows.assign(weighted=rows["intensity"] * rows["confidence"])
    day = rows.groupby(["company_id", "trade_date"]).agg(
        events=("event_index", "size"), pending=("pending", "sum"), risk=("risk_signal", "sum"),
        weighted=("weighted", "sum"), weight=("confidence", "sum"))
    index = pd.MultiIndex.from_product([sorted(tickers), calendar], names=["company_id", "trade_date"])
    day = day.reindex(index, fill_value=0).astype(float)
    roll = day.groupby(level="company_id", group_keys=False).apply(lambda g: g.rolling(WINDOW, min_periods=1).sum())
    out = pd.DataFrame({"events_20": roll["events"], "pending_events_20": roll["pending"],
                        "risk_signals_20": roll["risk"],
                        "event_tone_20": (roll["weighted"] / roll["weight"].where(roll["weight"] > 0))}, index=index)
    info = {"approved_articles": int(sum(d == "PASS" for d in decisions.values())),
            "approved_event_company_rows": len(rows)}
    return out.reset_index(), info


def news_matrix(frame: pd.DataFrame) -> pd.DataFrame:
    x = frame[NEWS_FEATURES].astype(float).copy()
    x[COUNTS] = np.log1p(x[COUNTS])
    return x


def contributions(frame: pd.DataFrame, price: list[str], first: int, prices: bool) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """Exact push of each feature on the test rows, the model's score and the price model's score."""
    price_x = frame.groupby("trade_date")[price].rank(pct=True).fillna(0.5) - 0.5
    raw = news_matrix(frame)
    target = frame.groupby("trade_date")["future_vol"].rank(pct=True)
    dates = np.sort(frame["trade_date"].unique())
    features = [*price, *NEWS_FEATURES] if prices else NEWS_FEATURES
    parts = pd.DataFrame(np.nan, index=frame.index, columns=features)
    score = pd.Series(np.nan, index=frame.index)
    for train_at, test_at in walk_forward_blocks(len(dates), first, rr.HORIZON + 1, rr.STEP):
        train = frame["trade_date"].isin(dates[train_at])
        test = frame["trade_date"].isin(dates[test_at])
        std = raw.loc[train].std(ddof=0).replace(0, np.nan)
        news = (raw / std).clip(-sd.CLIP, sd.CLIP).fillna(0.0)
        x = pd.concat([price_x, news], axis=1) if prices else news
        model = Ridge(alpha=rr.ALPHA).fit(x[train], target[train])
        parts.loc[test] = x[test].to_numpy() * model.coef_
        score[test] = model.predict(x[test])
    price_score = rr.walk_forward_ridge(frame, price, first=first)
    return parts, score, price_score


# ---------------------------------------------------------------- notes

def plain_value(feature: str, value) -> float | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    if feature in EVENT_FEATURES:
        return float(value)
    return sd.plain_value(feature, value)


def unit(feature: str) -> str:
    if feature in COUNTS:
        return "count"
    if feature == "event_tone_20":
        return "num"
    return sd.unit(feature)


def event_note(row: dict, push: float) -> dict:
    events, pending, risk, tone = (row[f] for f in EVENT_FEATURES)
    side = int(np.sign(push)) if abs(push) >= 0.005 else 0
    if not events:
        return {"headline": "No news events in the last 20 sessions", "side": side, "push": push,
                "evidence": "The LLM found no event about the company in approved articles over the last 20 sessions, "
                            "so its event measures are zero. Any effect shown comes only from comparing it with companies "
                            "that had events."}
    headline = ("Strong negative news events" if risk else "Pending news events" if pending else "News events reported")
    n = int(events)
    text = (f"{n} event{'s' if n != 1 else ''} in approved articles over the last 20 sessions; {int(pending)} still pending "
            f"(proposed, announced or approved) and {int(risk)} strongly negative.")
    if tone is not None and not (isinstance(tone, float) and math.isnan(tone)):
        text += f" Average event tone {tone:+.2f} on a scale of -1 to +1."
    return {"headline": headline, "side": side, "push": push, "evidence": text}


# ---------------------------------------------------------------- table

def build_table(prices: bool) -> tuple[pd.DataFrame, list[str], dict[str, str], dict]:
    laya, company_ids = sd.daily_sentiment()
    calendar = pd.DatetimeIndex(sorted(laya["trade_date"].unique()))
    events, info = daily_events(company_ids, calendar)
    tables, price = [], []
    for last, first_date, keep_rule in ((None, None, lambda d: d <= pd.Timestamp(sd.DEV_LAST_TEST)),
                                        (FINAL_LAST_PRICE, FINAL_START, lambda d: d >= pd.Timestamp(FINAL_START))):
        frame, price = rr.build_frame(last_date=last)
        frame = frame.assign(company_id=frame["instrument"].map(company_ids))
        frame = frame.merge(laya, on=["company_id", "trade_date"], how="left", validate="one_to_one")
        frame = frame.merge(events, on=["company_id", "trade_date"], how="left", validate="one_to_one")
        if frame["events_20"].isna().any():
            raise ValueError("Event features do not cover every company-day.")
        dates = np.sort(frame["trade_date"].unique())
        first = rr.FIRST_TEST_DATE if first_date is None else int(np.searchsorted(dates, np.datetime64(pd.Timestamp(first_date))))
        parts, score, price_score = contributions(frame, price, first, prices)
        keep = keep_rule(frame["trade_date"]) & score.notna()
        table = frame[keep].assign(score=score[keep], price_score=price_score[keep]).join(parts[keep].add_prefix("push_"))
        tables.append(table.assign(period="development" if first_date is None else "final_test"))
    table = pd.concat(tables, ignore_index=True)
    features = [*price, *NEWS_FEATURES] if prices else list(NEWS_FEATURES)

    pushes = table[[f"push_{f}" for f in features]]
    table[pushes.columns] = pushes - pushes.groupby(table["trade_date"]).transform("mean")
    by_date = table.groupby("trade_date")
    table["rank"] = by_date["score"].rank(ascending=False, method="first").astype(int)
    table["price_rank"] = by_date["price_score"].rank(ascending=False, method="first").astype(int)
    table["light"] = lights(table)
    table["actual_rank"] = by_date["future_vol"].rank(ascending=False, method="first")
    places = by_date[features].rank(ascending=False, method="min")
    table = table.join(places.add_prefix("place_")).join(by_date[features].transform("median").add_prefix("median_"))
    sizes = by_date["instrument"].transform("size")
    notes = []
    for row, size in zip(table.to_dict("records"), sizes, strict=True):
        n = {}
        if prices:
            values, medians, push = ({f: row[p + f] for f in price} for p in ("", "median_", "push_"))
            n = risk_reasons.group_notes(values, medians, {f: int(row["place_" + f]) for f in price}, push, int(size))
        n["news"] = sd.news_note(row, sum(row["push_" + f] for f in SENTIMENT_FEATURES))
        n["events"] = event_note(row, sum(row["push_" + f] for f in EVENT_FEATURES))
        notes.append(n)
    table["notes"] = notes
    main = [risk_reasons.main_note(n, light) for n, light in zip(table["notes"], table["light"], strict=True)]
    table["reason"], table["evidence"] = [m[0] for m in main], [m[1] for m in main]
    table["had_news"] = (table["news_intensity"].fillna(0) > 0) | (table["events_20"] > 0)
    return table, features, company_ids, info


# ---------------------------------------------------------------- stored blocks

def groups(prices: bool) -> dict[str, tuple[str, list[str]]]:
    return {**(PRICE_GROUPS if prices else {}), "news": TONE_GROUP, "events": EVENT_GROUP}


def explain_config(table: pd.DataFrame, prices: bool) -> dict:
    g = groups(prices)
    sizes = {f: float(table[f"push_{f}"].abs().mean()) for _, fs in g.values() for f in fs}
    size = {k: float(table[[f"push_{f}" for f in fs]].sum(axis=1).abs().mean()) for k, (_, fs) in g.items()}
    total = sum(size.values()) or 1.0
    return {"groups": [{"id": k, "label": label, "share": size[k] / total} for k, (label, _) in g.items()],
            "features": [{"id": f, "label": FEATURE_LABELS[f], "unit": unit(f), "group": k, "size": sizes[f]}
                         for k, (_, fs) in g.items() for f in fs]}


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
            "pushes": {f: [round(row[f"push_{f}"], 6), None if pd.isna(row[f"place_{f}"]) else int(row[f"place_{f}"]),
                           plain_value(f, row[f]), plain_value(f, row[f"median_{f}"])] for f in features},
            "notes": {g: {"headline": n["headline"], "evidence": n["evidence"]} for g, n in row["notes"].items()},
        }
    return days


def compare_block(table: pd.DataFrame, features: list[str]) -> dict:
    """This model against the price model, in the shape of news_analysis.model_compare_section."""
    from egx_mi.models.news_analysis import compare_scorecard

    work = table.assign(rank_M0=table["price_rank"], rank_model=table["rank"])
    by_metric, scores = compare_scorecard(work, "rank_model")
    periods = []
    for key, label in (("development", "Development"), ("final_test", "Unseen test")):
        part = work[(work["period"] == key) & work.groupby("trade_date")["actual_rank"].transform(lambda s: s.notna().all())]
        m = by_metric.get(key, {}).get("ndcg_3")
        if part.empty or m is None:
            continue
        top3 = part.groupby("trade_date").apply(
            lambda g: set(g.loc[g["rank_M0"] <= 3, "instrument"]) != set(g.loc[g["rank_model"] <= 3, "instrument"]))
        periods.append({"key": key, "label": label, "first": f"{part['trade_date'].min():%Y-%m-%d}",
                        "last": f"{part['trade_date'].max():%Y-%m-%d}", "dates": int(part["trade_date"].nunique()),
                        "randomScore": m["random"], "priceScore": m["price"], "newsScore": m["news"],
                        "difference": m["difference"], "low": m["low"], "high": m["high"],
                        "daysBetter": m["daysBetter"], "daysSame": m["daysSame"], "daysWorse": m["daysWorse"],
                        "top3Changed": float(top3.mean()),
                        "meanRankChange": float((part["rank_model"] - part["rank_M0"]).abs().mean()),
                        "metrics": by_metric[key]})
    days, daily = {}, []
    for d, part in work.sort_values("rank_model").groupby("trade_date", sort=True):
        key = f"{d:%Y-%m-%d}"
        days[key] = [{"ticker": r.instrument, "rank": int(r.rank_model), "priceRank": int(r.rank_M0),
                      "actualRank": None if pd.isna(r.actual_rank) else int(r.actual_rank),
                      "hadNews": bool(r.had_news), "period": r.period} for r in part.itertuples()]
        if key in scores:
            top = set(part.loc[part["rank_M0"] <= 3, "instrument"]) != set(part.loc[part["rank_model"] <= 3, "instrument"])
            daily.append({"date": key, "period": part["period"].iloc[0], "price": scores[key]["ndcg_3"][0],
                          "news": scores[key]["ndcg_3"][1], "top3Changed": bool(top),
                          "companiesWithNews": int(part["had_news"].sum()), "scores": scores[key]})
    return {"arm": "model", "features": [FEATURE_LABELS[f] for f in features if f in NEWS_FEATURES],
            "dates": sorted(days), "periods": periods, "daily": daily, "days": days}


def load(conn, label: str, table: pd.DataFrame, features: list[str], company_ids: dict[str, str],
         prices: bool, info: dict) -> int:
    """Replace this model's previous run in one transaction; other runs are not touched."""
    config = {"horizon_sessions": rr.HORIZON, "alpha": rr.ALPHA, "large_fall": LARGE_FALL, "clip": sd.CLIP,
              "uses_prices": prices, "news_features": NEWS_FEATURES, "event_window": WINDOW, "llm": info,
              "explain": explain_config(table, prices), "days": day_details(table, features, company_ids),
              "compare": compare_block(table, features)}
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("DELETE FROM model_runs WHERE model_label = %s", (label,))
        cur.execute("INSERT INTO model_runs (model_label, config, metrics) VALUES (%s, %s, %s) RETURNING run_id",
                    (label, json.dumps(config, ensure_ascii=False), json.dumps(sd.evaluation(table))))
        run_id = cur.fetchone()[0]
        cur.executemany(
            "INSERT INTO predictions (run_id, company_id, trade_date, score, rank) VALUES (%s, %s, %s, %s, %s)",
            [(run_id, company_ids[r.instrument], r.trade_date.date(), float(r.score), int(r.rank))
             for r in table.itertuples()])
    return run_id


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--model", choices=sorted(MODELS), action="append")
    args = parser.parse_args()
    for key in args.model or list(MODELS):
        spec = MODELS[key]
        table, features, company_ids, info = build_table(spec["prices"])
        block = compare_block(table, features)
        print(f"{key}: {table['trade_date'].nunique()} days, {len(table)} rows, {len(features)} features")
        for p in block["periods"]:
            print(f"  {p['label']}: NDCG@3 {p['newsScore']:.3f} vs price {p['priceScore']:.3f} "
                  f"(diff {p['difference']:+.3f} [{p['low']:+.3f}, {p['high']:+.3f}]), random {p['randomScore']:.3f}")
        if args.dry_run:
            continue
        from egx_mi.db import connect

        with connect() as conn:
            print(f"  loaded as run {load(conn, spec['label'], table, features, company_ids, spec['prices'], info)} ({spec['label']})")


if __name__ == "__main__":
    main()
