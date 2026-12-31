"""Build the News analysis layer for the dashboard and load it into PostgreSQL.

Offline batch over the POC window. It joins, on canonical company_id and trade date:
* REAL: the frozen risk ranker's daily ranks (risk_daily), Laya article sentiment, the POC
  articles (headline, link, source), and the residual diagnostic (news_residuals summary).
* REAL: the JAIS event output (data/interim/llm_events/jais_v1.jsonl, made from the delivered file by
  ``python -m egx_mi.nlp.events.import_jais``). --llm-path can point at another file in the same contract (for
  example the illustrative one); provenance is read from the records (``provenance.kind``), never assumed.

Laya's file numbers articles differently from this database, so articles are joined on URL and
the database article id is used everywhere.

Storage: one row in model_runs (label ``news_analysis_layer``); this model's previous run is
replaced in one transaction.

    python -m egx_mi.models.news_analysis            # build and load
    python -m egx_mi.models.news_analysis --dry-run  # build and print a summary only
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from egx_mi.config import ROOT
from egx_mi.evaluation import guardrail_run as gr
from egx_mi.evaluation import news_market as nm
from egx_mi.evaluation import news_residuals as nr
from egx_mi.evaluation import ranking_scorecard as sc
from egx_mi.features.event_features import (
    agreement_table,
    article_company_view,
    daily_event_features,
    event_company_rows,
)
from egx_mi.features.sentiment_features import PROBABILITY_COLUMNS
from egx_mi.nlp.events.llm_schema import EVENT_LABELS, EVENT_STATUSES, EVENT_TYPES

MODEL_LABEL = "news_analysis_layer"
LLM_PATH = ROOT / "data" / "interim" / "llm_events" / "jais_v1.jsonl"
RESIDUALS_DIR = ROOT / "data" / "processed" / "nlp" / "news_residuals_v2"
LLM_RESIDUALS_DIR = ROOT / "data" / "processed" / "nlp" / "news_residuals_llm_v1"
LLM_TESTS = {"event_minus_no_news": "Event day vs no news", "event_minus_other_news": "Event day vs other news days",
             "risk_signal_minus_other_events": "Risk-signal day vs other event days"}
PENDING_LIST = 40


def _f(x) -> float | None:
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else float(x)


def _i(x) -> int | None:
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else int(x)


def _interval(result: dict) -> dict:
    return {"difference": _f(result["difference"]), "low": _f(result["ci95"][0]), "high": _f(result["ci95"][1]),
            "p": _f(result["p_value"]), "nA": result["n_a"], "nB": result["n_b"]}


# ---------------------------------------------------------------- inputs

def load_articles() -> pd.DataFrame:
    from egx_mi.db import read_sql

    db = read_sql("SELECT article_id, url, source, company_ids, clean_title AS title, effective_trade_date "
                  "FROM direct_poc_article_news")
    laya = pd.read_json(nr.SENTIMENT_PATH, lines=True)[["url", "predicted_sentiment", *PROBABILITY_COLUMNS]]
    out = db.merge(laya, on="url", how="left", validate="one_to_one")
    if out["predicted_sentiment"].isna().any():
        raise ValueError(f"{int(out['predicted_sentiment'].isna().sum())} articles have no Laya record.")
    out["article_id"] = out["article_id"].astype(str)
    out["trade_date"] = pd.to_datetime(out["effective_trade_date"])
    return out


def load_llm(path: Path) -> tuple[list[dict], str]:
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    kinds = {r.get("provenance", {}).get("kind", "real") for r in records}
    if kinds - {"real", "illustrative"} or len(kinds) != 1:
        raise ValueError(f"LLM records must all be real or all illustrative; found {sorted(kinds)}.")
    return records, kinds.pop()


def company_names() -> dict[str, dict]:
    from egx_mi.db import read_sql

    rows = read_sql("SELECT company_id, name_en, name_ar FROM companies")
    return {r.company_id: {"nameEn": r.name_en, "nameAr": r.name_ar} for r in rows.itertuples()}


# ---------------------------------------------------------------- sections

def research_section(summary: dict, frame: pd.DataFrame) -> dict:
    labels = {"20": "Next 20 sessions (the ranker's own target)", "5": "Next 5 sessions", "1": "Next session"}
    horizons = []
    for h, block in summary["horizons"].items():
        tests = block["tests"]
        horizons.append({
            "sessions": int(h), "label": labels[h],
            "newsVsNoNews": _interval(tests["news_minus_no_news"]["same_pred_rank"]),
            "negativeVsOtherNews": _interval(tests["negative_minus_other_news"]["same_pred_rank"]),
            "layaBeyondRank": {"r2": block["oos_r2_laya_beyond_rank"]["r2"],
                               "low": block["oos_r2_laya_beyond_rank"]["ci95"][0],
                               "high": block["oos_r2_laya_beyond_rank"]["ci95"][1]},
            "rankBaselineR2": block["oos_r2_rank_baseline_vs_zero"]["r2"]})
    h1 = summary["horizons"]["1"]["stability"]
    tests = [{"test": k, "p": v["p_value"], "holmP": v["holm_p"]} for k, v in summary["primary_tests_holm"].items()]
    calm = frame[(frame["pred_rank"] >= nr.CALM_RANK) & frame["actual_rank_1"].notna()]
    calm_news = calm["news_class"] != "none"
    return {
        "period": {"first": summary["data"]["first"], "last": summary["data"]["last"],
                   "scoredDates": summary["data"]["scored_dates"]},
        "horizons": horizons,
        "tests": tests,
        "smallestHolmP": min(t["holmP"] for t in tests),
        "calmHalfNextDay": _interval(h1["quant_calm_half"]["news_minus_no_news"]) | {
            "riskiest3WithNews": float((calm.loc[calm_news, "actual_rank_1"] <= 3).mean()),
            "riskiest3WithoutNews": float((calm.loc[~calm_news, "actual_rank_1"] <= 3).mean())},
        "nextDayStability": {
            "firstHalf": _f(h1["first_half"]["news_minus_no_news"]["difference"]),
            "secondHalf": _f(h1["second_half"]["news_minus_no_news"]["difference"]),
            "development": _f(h1["development"]["news_minus_no_news"]["difference"]),
            "finalTest": _f(h1["final_test"]["news_minus_no_news"]["difference"]),
            "leaveOneCompanyOut": [h1["leave_one_company_out_news_minus_no_news_same_rank"]["min"],
                                   h1["leave_one_company_out_news_minus_no_news_same_rank"]["max"]]},
    }


def pulse_section(articles: pd.DataFrame, links: pd.DataFrame, tickers: dict[str, str]) -> dict:
    weekly = articles.assign(week=articles["trade_date"].dt.to_period("W-SAT").dt.start_time)
    weeks = weekly.groupby(["week", "predicted_sentiment"]).size().unstack(fill_value=0)
    weeks = weeks.reindex(columns=["positive", "neutral", "negative"], fill_value=0)
    by_company = []
    for company, g in links.groupby("company_id"):
        if company not in tickers:
            continue
        by_company.append({"ticker": tickers[company], "articles": int(len(g)),
                           "negativeShare": float((g["predicted_sentiment"] == "negative").mean()),
                           "positiveShare": float((g["predicted_sentiment"] == "positive").mean()),
                           "netSentiment": float(g["net"].mean())})
    return {"articles": int(len(articles)), "links": int(len(links)),
            "labelCounts": articles["predicted_sentiment"].value_counts().reindex(
                ["positive", "neutral", "negative"], fill_value=0).astype(int).to_dict(),
            "weeks": [{"week": f"{w:%Y-%m-%d}", **{k: int(v) for k, v in row.items()}} for w, row in weeks.iterrows()],
            "companies": sorted(by_company, key=lambda c: -c["negativeShare"]),
            "latest": latest_headlines(links, tickers)}


def latest_headlines(links: pd.DataFrame, tickers: dict[str, str], n: int = 8) -> list[dict]:
    """The most recent article-company links, newest first: real headlines with their Laya reading."""
    recent = links[links["company_id"].isin(tickers)].sort_values(["trade_date", "article_id"], ascending=False).head(n)
    return [{"date": f"{r.trade_date:%Y-%m-%d}", "ticker": tickers[r.company_id], "title": r.title, "url": r.url,
             "label": r.predicted_sentiment} for r in recent.itertuples()]


def event_view(rows: pd.DataFrame) -> list[dict]:
    return [{"type": r.event_type, "label": EVENT_LABELS[r.event_type], "status": r.event_status,
             "horizon": r.time_horizon, "polarity": r.polarity, "intensity": r.intensity,
             "evidence": r.evidence_text, "riskSignal": bool(r.risk_signal), "pending": bool(r.pending)}
            for r in rows.itertuples()]


def events_section(rows: pd.DataFrame, agreement: pd.DataFrame, articles: pd.DataFrame,
                   tickers: dict[str, str]) -> dict:
    types = []
    for t in EVENT_TYPES:
        g = rows[rows["event_type"] == t]
        types.append({"type": t, "label": EVENT_LABELS[t], "count": int(len(g)),
                      **{p: int((g["polarity"] == p).sum()) for p in ("positive", "neutral", "negative")}})
    total = int(agreement.to_numpy().sum())
    pending = rows[rows["pending"] & rows["company_id"].isin(tickers)].sort_values("trade_date", ascending=False)
    pending = pending.merge(articles[["article_id", "url"]], on="article_id", how="left").head(PENDING_LIST)
    return {
        "eventRows": int(len(rows)),
        "types": sorted(types, key=lambda x: -x["count"]),
        "statuses": [{"status": s, "count": int((rows["event_status"] == s).sum())} for s in EVENT_STATUSES],
        "agreement": {"labels": list(agreement.index), "matrix": agreement.astype(int).to_numpy().tolist(),
                      "pairs": total, "rate": float(np.trace(agreement.to_numpy()) / total) if total else None},
        "pending": [{"date": f"{r.trade_date:%Y-%m-%d}", "ticker": tickers[r.company_id], "articleId": r.article_id,
                     "url": r.url, **event_view(pd.DataFrame([r._asdict()]))[0]} for r in pending.itertuples()],
    }


def company_detail(ticker: str, company: str, frame: pd.DataFrame, daily_events: pd.DataFrame,
                   links: pd.DataFrame, rows: pd.DataFrame, llm_view: pd.DataFrame, agreement: pd.DataFrame,
                   shown: pd.DataFrame | None = None, decisions: dict[str, str] | None = None) -> dict:
    """``rows``: the approved event rows behind every number. ``shown``: all event rows, listed under each headline
    with the article's Evaluation Layer decision, so a held article's events are visible but marked as unused."""
    shown = rows if shown is None else shown
    decisions = decisions or {}
    days = frame[frame["instrument"] == ticker].merge(
        daily_events[daily_events["company_id"] == company], on=["company_id", "trade_date"], how="left")
    mine = links[links["company_id"] == company].sort_values("trade_date", ascending=False)
    my_events = rows[rows["company_id"] == company]
    by_article = {a: g for a, g in shown[shown["company_id"] == company].groupby("article_id")}
    view = article_company_view(shown[shown["company_id"] == company]).set_index("article_id")["llm_polarity"].to_dict()
    calm = days[(days["pred_rank"] >= nr.CALM_RANK) & days["actual_rank_1"].notna()]
    calm_news = calm["news_class"] != "none"
    return {
        "days": [{
            "date": f"{d.trade_date:%Y-%m-%d}", "rank": int(d.pred_rank), "actualRank": _i(d.actual_rank_20),
            "nextDayRank": _i(d.actual_rank_1), "articles": int(np.expm1(d.news_intensity or 0).round()),
            "netSentiment": _f(d.net_sentiment), "events": _i(d.event_count) or 0,
            "eventSentiment": _f(d.net_event_sentiment), "pending": _i(d.pending_events) or 0,
            "riskSignals": _i(d.risk_signals) or 0} for d in days.itertuples()],
        "articles": [{
            "id": a.article_id, "date": f"{a.trade_date:%Y-%m-%d}", "source": a.source, "title": a.title,
            "url": a.url, "laya": {"label": a.predicted_sentiment, "positive": a.sentiment_positive_probability,
                                   "neutral": a.sentiment_neutral_probability,
                                   "negative": a.sentiment_negative_probability},
            "llmPolarity": view.get(a.article_id), "decision": decisions.get(a.article_id),
            "events": event_view(by_article[a.article_id]) if a.article_id in by_article else []}
            for a in mine.itertuples()],
        "profile": {
            "articles": int(len(mine)), "newsDays": int((days["news_class"] != "none").sum()),
            "negativeShare": float((mine["predicted_sentiment"] == "negative").mean()) if len(mine) else None,
            "events": int(len(my_events)), "pendingEvents": int(my_events["pending"].sum()),
            "riskSignals": int(my_events["risk_signal"].sum()),
            "eventTypes": [{"type": t, "label": EVENT_LABELS[t], "count": int(c)}
                           for t, c in my_events["event_type"].value_counts().items()],
            "agreement": {"labels": list(agreement.index), "matrix": agreement.astype(int).to_numpy().tolist(),
                          "pairs": int(agreement.to_numpy().sum()),
                          "rate": float(np.trace(agreement.to_numpy()) / agreement.to_numpy().sum())
                          if agreement.to_numpy().sum() else None},
            "calmNewsDays": int(calm_news.sum()),
            "calmNewsNextDayRiskiest3": float((calm.loc[calm_news, "actual_rank_1"] <= 3).mean()) if calm_news.any() else None,
            "calmQuietNextDayRiskiest3": float((calm.loc[~calm_news, "actual_rank_1"] <= 3).mean()) if (~calm_news).any() else None,
        },
    }


TOP_TYPES = 6
DISAGREEMENTS = 12
ABLATION_DIR = ROOT / "data" / "processed" / "ranking"
SENTIMENT_ORDER = ["net_sentiment", "negative_sentiment", "news_intensity", "sentiment_dispersion",
                   "sentiment_trend", "sentiment_shock"]
# Same names as the Explainability page (egx_mi.models.sentiment_daily.FEATURE_LABELS), so every page agrees.
FEATURE_LABELS = {"net_sentiment": "Net tone", "negative_sentiment": "Negative probability",
                  "news_intensity": "Number of articles", "sentiment_dispersion": "Disagreement between articles",
                  "sentiment_trend": "Tone against the last 5 sessions", "sentiment_shock": "Tone surprise (20 sessions)",
                  "news_x_quiet": "News on calm companies", "abs_shock_x_quiet": "Sentiment shock on calm companies"}


def arm_added(name: str, features: list[str]) -> str | None:
    """What an arm adds: M arms add one feature to the previous arm; X arms are their own feature set."""
    if not features and name.startswith("M") and name != "M0":
        features = SENTIMENT_ORDER[: int(name[1:].split("_")[0])]  # older summaries do not list arm features
    if not features:
        return None
    if name.startswith("M"):
        return FEATURE_LABELS.get(features[-1], features[-1])
    return "Only: " + ", ".join(FEATURE_LABELS.get(f, f) for f in features)


def daily_news(links: pd.DataFrame, rows: pd.DataFrame, tickers: dict[str, str]) -> pd.DataFrame:
    """Company-day news counts on the instrument key: Laya articles and LLM events."""
    laya = links.assign(negative=links["predicted_sentiment"] == "negative").groupby(["company_id", "trade_date"]).agg(
        articles=("article_id", "nunique"), negative_articles=("negative", "sum"), net_sum=("net", "sum")).reset_index()
    ev = rows.assign(positive_strong=(rows["polarity"] == "positive") & (rows["intensity"] >= nm.FLAGS["strong"])) \
        .groupby(["company_id", "trade_date"]).agg(events=("event_index", "size"), risk_signals=("risk_signal", "sum"),
                                                   pending_events=("pending", "sum"),
                                                   positive_strong=("positive_strong", "sum")).reset_index()
    out = laya.merge(ev, on=["company_id", "trade_date"], how="outer").fillna(0)
    out["instrument"] = out["company_id"].map(tickers)
    return out.drop(columns="company_id")


def monthly_events(rows: pd.DataFrame) -> dict:
    top = rows["event_type"].value_counts().head(TOP_TYPES).index.tolist()
    kind = rows["event_type"].where(rows["event_type"].isin(top), "other_types")
    month = rows["trade_date"].dt.strftime("%Y-%m")
    table = pd.crosstab(month, kind).reindex(columns=[*top, "other_types"], fill_value=0)
    labels = {**{t: EVENT_LABELS[t] for t in top}, "other_types": "All other types"}
    return {"series": [{"key": k, "label": labels[k]} for k in table.columns],
            "months": [{"month": m, **{k: int(v) for k, v in row.items()}} for m, row in table.iterrows()]}


def coverage(links: pd.DataFrame, tickers: dict[str, str]) -> dict:
    month = links["trade_date"].dt.strftime("%Y-%m")
    table = pd.crosstab(links["company_id"].map(tickers), month)
    return {"months": list(table.columns), "rows": [{"ticker": t, "counts": [int(v) for v in row]} for t, row in table.iterrows()]}


def disagreements(links: pd.DataFrame, llm_view: pd.DataFrame, rows: pd.DataFrame, tickers: dict[str, str]) -> list[dict]:
    pairs = links.merge(llm_view, on=["article_id", "company_id"], how="inner")
    opposite = pairs[((pairs["predicted_sentiment"] == "positive") & (pairs["llm_polarity"] == "negative")) |
                     ((pairs["predicted_sentiment"] == "negative") & (pairs["llm_polarity"] == "positive"))]
    opposite = opposite.assign(strength=(opposite["sentiment_positive_probability"] - opposite["sentiment_negative_probability"]).abs()) \
        .sort_values(["strength", "trade_date"], ascending=False).head(DISAGREEMENTS)
    out = []
    for r in opposite.itertuples():
        mine = rows[(rows["article_id"] == r.article_id) & (rows["company_id"] == r.company_id)]
        out.append({"date": f"{r.trade_date:%Y-%m-%d}", "ticker": tickers[r.company_id], "title": r.title, "url": r.url,
                    "laya": {"label": r.predicted_sentiment, "positive": r.sentiment_positive_probability,
                             "neutral": r.sentiment_neutral_probability, "negative": r.sentiment_negative_probability},
                    "llmPolarity": r.llm_polarity, "events": event_view(mine)})
    return out


def ranking_context(frame: pd.DataFrame, news: pd.DataFrame, rows: pd.DataFrame, links: pd.DataFrame,
                    tickers: dict[str, str]) -> dict:
    """Per ranked date and company: news in the last 5 sessions and the latest event within 20 sessions."""
    ranks = frame[["trade_date", "instrument", "pred_rank"]]
    week = nm.window_news(ranks, news[["trade_date", "instrument", "articles", "net_sum"]], nm.JUMP_SESSIONS)
    dates = np.sort(frame["trade_date"].unique())
    pos = {d: i for i, d in enumerate(dates)}
    ev = rows.assign(instrument=rows["company_id"].map(tickers)).sort_values("trade_date")
    out: dict[str, dict] = {}
    for r in week.itertuples():
        i = pos[r.trade_date]
        start = dates[max(0, i - 19)]
        recent = ev[(ev["instrument"] == r.instrument) & (ev["trade_date"] <= r.trade_date) & (ev["trade_date"] >= start)]
        latest = None
        if len(recent):
            e = recent.iloc[-1]
            latest = {"date": f"{e.trade_date:%Y-%m-%d}", "label": EVENT_LABELS[e.event_type], "status": e.event_status,
                      "polarity": e.polarity, "riskSignal": bool(e.risk_signal)}
        out.setdefault(f"{r.trade_date:%Y-%m-%d}", {})[r.instrument] = {
            "articles5": int(r.articles), "net5": float(r.net_sum / r.articles) if r.articles else None, "latestEvent": latest}
    return out


def market_section(frame: pd.DataFrame, news: pd.DataFrame, rows: pd.DataFrame, links: pd.DataFrame,
                   daily_feats: pd.DataFrame, tickers: dict[str, str]) -> dict:
    from egx_mi.models.risk_ranker_final_test import FINAL_LAST_PRICE

    panel = nm.abnormal_measures(nm.load_market(FINAL_LAST_PRICE))
    panel = panel[panel["trade_date"] >= links["trade_date"].min()]
    panel = panel.merge(daily_feats[["trade_date", "instrument", "news_class"]], on=["trade_date", "instrument"], how="left")
    panel["news_class"] = panel["news_class"].fillna("none")
    none = panel["news_class"] == "none"
    tone = {c: panel["news_class"] == c for c in ("negative", "mixed_neutral", "positive")}
    ev = rows.assign(instrument=rows["company_id"].map(tickers))
    top = ev["event_type"].value_counts().head(8).index
    by_type = {}
    for t in top:
        days = set(zip(ev.loc[ev["event_type"] == t, "trade_date"], ev.loc[ev["event_type"] == t, "instrument"]))
        by_type[EVENT_LABELS[t]] = pd.Series([k in days for k in zip(panel["trade_date"], panel["instrument"])], index=panel.index)
    risk_days = set(zip(ev.loc[ev["risk_signal"], "trade_date"], ev.loc[ev["risk_signal"], "instrument"]))
    by_type["Any risk signal"] = pd.Series([k in risk_days for k in zip(panel["trade_date"], panel["instrument"])], index=panel.index)

    ranks = frame[["trade_date", "instrument", "pred_rank"]]
    jumps = nm.find_jumps(ranks)
    windows = nm.window_news(ranks, news.drop(columns=["net_sum"]), nm.JUMP_SESSIONS)
    rates = nm.jump_rates(jumps, windows, {"Any news": "articles", "Negative news (Laya)": "negative_articles",
                                           "Any LLM event": "events", "LLM risk signal": "risk_signals"})
    jump_list = []
    for j in jumps.sort_values("trade_date", ascending=False).itertuples():
        w = windows[(windows["trade_date"] == j.trade_date) & (windows["instrument"] == j.instrument)].iloc[0]
        dates = np.sort(frame["trade_date"].unique())
        i = int(np.searchsorted(dates, np.datetime64(j.trade_date)))
        start = dates[max(0, i - nm.JUMP_SESSIONS)]
        heads = links[(links["company_id"].map(tickers) == j.instrument) & (links["trade_date"] >= start) &
                      (links["trade_date"] <= j.trade_date)].sort_values("net").head(3)
        jump_list.append({"date": f"{j.trade_date:%Y-%m-%d}", "ticker": j.instrument, "rankBefore": int(j.rank_before),
                          "rank": int(j.pred_rank), "articles": int(w["articles"]), "negative": int(w["negative_articles"]),
                          "events": int(w["events"]), "riskSignals": int(w["risk_signals"]),
                          "headlines": [{"title": h.title, "url": h.url, "label": h.predicted_sentiment,
                                         "date": f"{h.trade_date:%Y-%m-%d}"} for h in heads.itertuples()]})

    weekly = nm.weekly_panel(panel[["trade_date", "instrument", "ret", "range"]], news)
    corr = [
        {"label": "More articles, same week", "x": "News volume", "y": "Volatility, same week", "kind": "real",
         **nm.within_company_correlation(weekly, "articles", "volatility", np.log1p)},
        {"label": "More articles, next week", "x": "News volume", "y": "Volatility, next week", "kind": "real",
         **nm.within_company_correlation(weekly, "articles", "next_volatility", np.log1p)},
        {"label": "More negative tone, same week", "x": "Negative share", "y": "Volatility, same week", "kind": "real",
         **nm.within_company_correlation(weekly, "negative_share", "volatility")},
        {"label": "More negative tone, next week", "x": "Negative share", "y": "Volatility, next week", "kind": "real",
         **nm.within_company_correlation(weekly, "negative_share", "next_volatility")},
        {"label": "More LLM events, same week", "x": "Event count", "y": "Volatility, same week", "kind": "llm",
         **nm.within_company_correlation(weekly, "events", "volatility", np.log1p)},
        {"label": "More risk signals, next week", "x": "Risk signals", "y": "Volatility, next week", "kind": "llm",
         **nm.within_company_correlation(weekly, "risk_signals", "next_volatility", np.log1p)},
    ]
    market_weeks = weekly.groupby("week").agg(articles=("articles", "sum"), volatility=("volatility", "mean"),
                                              negative=("negative", "sum")).reset_index()
    return {
        "measures": [{"key": k, "label": v} for k, v in nm.MEASURES.items()],
        "noNewsDays": int(none.sum()),
        "reactionTone": nm.reaction_by_group(panel, tone, none),
        "reactionEvents": nm.reaction_by_group(panel, by_type, none),
        "jumpRule": {"places": nm.JUMP_PLACES, "sessions": nm.JUMP_SESSIONS},
        "jumpRates": rates,
        "jumps": jump_list,
        "correlations": corr,
        "weeks": [{"week": f"{w.week:%Y-%m-%d}", "articles": int(w.articles), "volatility": float(w.volatility),
                   "negativeShare": float(w.negative / w.articles) if w.articles else None} for w in market_weeks.itertuples()],
    }


def ablation_section(directory: Path = ABLATION_DIR) -> dict:
    """The M0-M6 experiments (Dec 23-24), read from their saved summaries."""
    def arms(summary: dict, period: str) -> list[dict]:
        block = summary["periods"].get(period)
        if block is None:
            return []
        out = []
        for name, m in block["arms"].items():
            if name != "M0" and not name.endswith("_fixed"):
                continue
            vs = block.get("vs_M0", {}).get(name, {}).get("ndcg_at_3")
            out.append({"arm": name.replace("_fixed", ""), "added": arm_added(name, summary.get("arms", {}).get(name, [])),
                        "ndcgAt3": m["ndcg_at_3"],
                        "difference": vs["mean_difference"] if vs else None,
                        "low": vs["ci95"][0] if vs else None, "high": vs["ci95"][1] if vs else None})
        return out

    runs = {"ridge20": "sentiment_comparison_dev_final", "lambdamart20": "sentiment_comparison_lambdamart",
            "ridge2": "short_horizon_h2_ridge", "ridge1": "short_horizon_h1_ridge"}
    labels = {"ridge20": "Ridge, next 20 sessions (the risk ranker)", "lambdamart20": "LambdaMART, next 20 sessions",
              "ridge2": "Ridge, next 2 sessions", "ridge1": "Ridge, next session"}
    out = []
    for key, folder in runs.items():
        path = directory / folder / "summary.json"
        if not path.exists():
            continue
        s = json.loads(path.read_text(encoding="utf-8"))
        dev = s["periods"]["development"]
        out.append({"key": key, "label": labels[key], "chosen": s["decision_on_development"]["chosen"].replace("_fixed", ""),
                    "passing": [a.replace("_fixed", "") for a in s["decision_on_development"]["arms_passing_rule"]],
                    "randomNdcgAt3": dev["random_ndcg_at_3"], "newsCoverage": dev["news_coverage"]["company_days_with_news"],
                    "development": arms(s, "development"), "finalTest": arms(s, "final_test")})
    return {"rule": "Adopt a sentiment version only if its 95% interval of the daily NDCG@3 gain over M0 is above 0 "
                    "and the gain is positive in both halves of development; fewest features wins.",
            "runs": out}


COMPARE_ARM = "M6_fixed"  # the experiment's price + sentiment model: all six Laya features
COMPARE_DIR = ABLATION_DIR / "sentiment_comparison_dev_final"


def model_compare_section(folder: Path = COMPARE_DIR) -> dict | None:
    """Price-only ranker (M0) vs price + Laya sentiment (M6), day by day, from the saved experiment."""
    table_path, summary_path = folder / "rank_by_rank.csv", folder / "summary.json"
    if not table_path.exists() or not summary_path.exists():
        return None
    table = pd.read_csv(table_path)
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    news_rank = f"rank_{COMPARE_ARM}"
    periods = []
    for key, label in (("development", "Development"), ("final_test", "Unseen test")):
        block = summary["periods"].get(key)
        if block is None:
            continue
        vs = block["vs_M0"][COMPARE_ARM]
        periods.append({"key": key, "label": label, "first": block["first"][:10], "last": block["last"][:10],
                        "dates": int(block["test_dates"]), "randomScore": block["random_ndcg_at_3"],
                        "priceScore": block["arms"]["M0"]["ndcg_at_3"], "newsScore": block["arms"][COMPARE_ARM]["ndcg_at_3"],
                        "difference": vs["ndcg_at_3"]["mean_difference"], "low": vs["ndcg_at_3"]["ci95"][0],
                        "high": vs["ndcg_at_3"]["ci95"][1], "daysBetter": vs["ndcg_at_3"]["days_better"],
                        "daysSame": vs["ndcg_at_3"]["days_equal"], "daysWorse": vs["ndcg_at_3"]["days_worse"],
                        "top3Changed": vs["share_days_top3_changed"], "meanRankChange": vs["mean_abs_rank_change"]})
    days = {}
    for d, part in table.sort_values(news_rank).groupby("trade_date", sort=True):
        days[str(d)[:10]] = [{"ticker": r.instrument, "rank": int(getattr(r, news_rank)), "priceRank": int(r.rank_M0),
                              "actualRank": None if pd.isna(r.actual_rank) else int(r.actual_rank),
                              "hadNews": bool(r.had_news), "period": r.period} for r in part.itertuples()]
    daily_path = folder / "daily_comparison.csv"
    daily = []
    if daily_path.exists():
        d = pd.read_csv(daily_path).sort_values("trade_date")
        daily = [{"date": str(r.trade_date)[:10], "period": r.period, "price": float(r.ndcg_at_3_price_only),
                  "news": float(r.ndcg_at_3_price_sentiment), "top3Changed": bool(r.top3_changed),
                  "companiesWithNews": int(r.companies_with_news)} for r in d.itertuples()]
    by_metric, scores = compare_scorecard(table, news_rank)
    for p in periods:
        p["metrics"] = by_metric.get(p["key"], {})
    for row in daily:
        row["scores"] = scores.get(row["date"], {})
    return {"arm": COMPARE_ARM.replace("_fixed", ""), "features": [FEATURE_LABELS[f] for f in SENTIMENT_ORDER],
            "dates": sorted(days), "periods": periods, "daily": daily, "days": days}


def compare_scorecard(table: pd.DataFrame, news_rank: str) -> tuple[dict, dict]:
    """Every metric of the scorecard for both models: per period with the paired 95% interval of the
    experiment, and per day as [price, price + sentiment]."""
    # Imported here: the experiment module pulls in the model libraries, needed only for this section.
    from egx_mi.models.sentiment_comparison import paired

    by_metric, scores = {}, {}
    for period, part in table.groupby("period"):
        price, news = sc.daily_table(part, "rank_M0"), sc.daily_table(part, news_rank)
        if price.empty:
            continue
        n = int(part.groupby("trade_date").size().max())
        random = sc.random_scores(n)
        block = {}
        for m in sc.METRICS:
            diff = paired(news[m] - price[m])
            sign = -1.0 if m in sc.LOWER_IS_BETTER else 1.0  # better / worse from the sentiment model's side
            gaps = (news[m] - price[m]).to_numpy() * sign
            block[m] = {"price": float(price[m].mean()), "news": float(news[m].mean()), "random": random[m],
                        "difference": diff["mean_difference"], "low": diff["ci95"][0], "high": diff["ci95"][1],
                        "daysBetter": float((gaps > 1e-12).mean()), "daysSame": float((np.abs(gaps) <= 1e-12).mean()),
                        "daysWorse": float((gaps < -1e-12).mean())}
        by_metric[period] = block
        for d in price.index:
            scores[str(d)[:10]] = {m: [float(price.at[d, m]), float(news.at[d, m])] for m in sc.METRICS}
    return by_metric, scores


def llm_residual_section(frame: pd.DataFrame, daily_events: pd.DataFrame,
                         folder: Path = LLM_RESIDUALS_DIR) -> tuple[list[dict], dict | None]:
    """The planned LLM residual check (v3) when its run is saved; otherwise the quick same-rank tests."""
    path = folder / "summary.json"
    if not path.exists():
        return nm.llm_residual_tests(frame, daily_events), None
    s = json.loads(path.read_text(encoding="utf-8"))
    holm = s["primary_tests_holm"]
    rows = []
    for h, block in s["horizons"].items():
        for key, label in LLM_TESTS.items():
            r = block["tests"][key]["same_pred_rank"]
            rows.append({"sessions": int(h), "test": label, "difference": r["difference"],
                         "low": r["ci95"][0] if r["ci95"] else None, "high": r["ci95"][1] if r["ci95"] else None,
                         "p": r["p_value"], "nA": r["n_a"], "nB": r["n_b"], "holmP": holm[f"h{h}_{key}"]["holm_p"]})
    summary = {"tests": len(holm), "smallestHolmP": min(v["holm_p"] for v in holm.values()),
               "approvedArticles": s["data"]["approved_articles"], "eventDays": s["data"]["day_class_counts"]["event"],
               "beyondRank": [{"sessions": int(h), "r2": b["oos_r2_jais_beyond_rank"]["r2"],
                               "low": b["oos_r2_jais_beyond_rank"]["ci95"][0], "high": b["oos_r2_jais_beyond_rank"]["ci95"][1]}
                              for h, b in s["horizons"].items()]}
    return rows, summary


def screening_section(news: pd.DataFrame, frame: pd.DataFrame) -> dict:
    dates = np.sort(frame["trade_date"].unique())
    start, end = dates[-nm.WINDOW], dates[-1]
    w = news[(news["trade_date"] >= start) & (news["trade_date"] <= end)].groupby("instrument").agg(
        articles=("articles", "sum"), negative_articles=("negative_articles", "sum"), net_sum=("net_sum", "sum"),
        pending_events=("pending_events", "sum"), positive_strong=("positive_strong", "sum"),
        risk_signals=("risk_signals", "sum"))
    w = w.reindex(sorted(frame["instrument"].unique()), fill_value=0)
    w["net_sentiment"] = np.where(w["articles"] > 0, w["net_sum"] / w["articles"].where(w["articles"] > 0), np.nan)
    s = nm.screening(w.reset_index().rename(columns={"index": "instrument"}))
    rank = frame[frame["trade_date"] == end].set_index("instrument")["pred_rank"]
    return {"from": f"{pd.Timestamp(start):%Y-%m-%d}", "to": f"{pd.Timestamp(end):%Y-%m-%d}", "sessions": nm.WINDOW,
            "thresholds": nm.FLAGS,
            "rows": [{"ticker": r.instrument, "rank": int(rank[r.instrument]), "articles": int(r.articles),
                      "negativeShare": _f(r.negative_share), "netSentiment": _f(r.net_sentiment),
                      "pendingEvents": int(r.pending_events), "positiveStrong": int(r.positive_strong),
                      "riskSignals": int(r.risk_signals), "flagNegative": bool(r.flag_negative),
                      "flagPending": bool(r.flag_pending), "flagPositive": bool(r.flag_positive)}
                     for r in s.sort_values("instrument").itertuples()]}


def guardrail_section(tickers: dict[str, str], names: dict[str, dict],
                      out: Path = gr.SUMMARY_DIR) -> tuple[dict | None, list[dict]]:
    """The saved Evaluation Layer run (egx_mi.evaluation.guardrail_run.SUMMARY_DIR: v1.9 on the JAIS events and
    Laya) and the article feed built from it. Only the guardrails and feed sections use it; the rankings don't."""
    if not (out / "run" / "run_manifest.json").exists():
        return None, []
    summary, feed = gr.summarise(tickers, out)
    ids = {t: c for c, t in tickers.items()}
    for c in summary["companies"]:
        c |= names.get(ids[c["ticker"]], {"nameEn": None, "nameAr": None})
    return summary, feed


def event_scope(records: list[dict], every: pd.DataFrame, shown: pd.DataFrame, used: pd.DataFrame,
                decisions: dict[str, str], kind: str, path: Path) -> dict:
    """How much of the LLM output the numbers rest on, in articles and event-company records."""
    with_events = set(shown["article_id"])
    return {
        "kind": kind, "source": path.name, "model": records[0].get("model_name") if records else None,
        "articles": len(records), "articlesWithEvents": int(sum(bool(r["events"]) for r in records)),
        "records": int(len(every)), "recordsOnCompanies": int(len(shown)),
        "usedArticles": int(used["article_id"].nunique()), "usedRecords": int(len(used)),
        "heldArticlesWithEvents": int(sum(decisions.get(a) not in (None, "PASS") for a in with_events)),
        "approvedOnly": bool(decisions),
    }


def llm_file_match(records: list[dict], out: Path = gr.SUMMARY_DIR) -> dict | None:
    """Does the loaded LLM file hold the same events the run checked? Compared per article on the companies each
    one names; needs the records' own source ids (``provenance.source_article_id``), which the importer keeps."""
    source = [r.get("provenance", {}).get("source_article_id") for r in records]
    if None in source:
        return None
    run, decision = gr.run_event_companies(out), gr.run_decisions(out)
    same = [{c["company_id"] for e in r["events"] for c in e["affected_companies"]} == run.get(s, set())
            for r, s in zip(records, source, strict=True)]
    passed = [d == "PASS" for d in (decision.get(s) for s in source)]
    return {"articles": len(records), "same": int(sum(same)),
            "approved": int(sum(passed)), "approvedSame": int(sum(s and p for s, p in zip(same, passed, strict=True)))}


def build(llm_path: Path = LLM_PATH, residuals_dir: Path = RESIDUALS_DIR) -> dict:
    summary = json.loads((residuals_dir / "summary.json").read_text(encoding="utf-8"))
    frame, _ = nr.build_residual_frame()
    tickers = frame.drop_duplicates("company_id").set_index("company_id")["instrument"].to_dict()
    names = company_names()
    articles = load_articles()
    links = articles.explode("company_ids").rename(columns={"company_ids": "company_id"})
    links["net"] = links["sentiment_positive_probability"] - links["sentiment_negative_probability"]
    links = links[links["company_id"].isin(tickers)]

    records, llm_kind = load_llm(llm_path)
    every = event_company_rows(records, articles[["article_id", "trade_date"]])
    shown = every[every["company_id"].isin(tickers)].reset_index(drop=True)
    quality, feed = guardrail_section(tickers, names)
    decisions = {r["id"]: r["decision"] for r in feed}
    # Data rule: only articles the Evaluation Layer approved (PASS) feed any number. Without a run, all rows count.
    rows = shown[shown["article_id"].map(decisions).eq("PASS")].reset_index(drop=True) if decisions else shown
    scope = event_scope(records, every, shown, rows, decisions, llm_kind, llm_path)
    if quality is not None:
        quality["run"]["llmFile"] = llm_file_match(records)
    from egx_mi.models.risk_daily import build_daily_frame
    from egx_mi.models.risk_ranker_final_test import FINAL_LAST_PRICE
    full, _, _ = build_daily_frame(FINAL_LAST_PRICE)
    calendar = pd.DatetimeIndex(full["trade_date"].drop_duplicates())
    daily_events = daily_event_features(rows, sorted(tickers), calendar)
    llm_rows, llm_summary = llm_residual_section(frame, daily_events)
    llm_view = article_company_view(rows)
    laya_pairs = links[["article_id", "company_id", "predicted_sentiment"]].rename(
        columns={"predicted_sentiment": "laya_label"})
    news = daily_news(links, rows, tickers)
    daily_feats = full[["trade_date", "instrument"]].merge(frame[["trade_date", "instrument", "news_class"]],
                                                           on=["trade_date", "instrument"], how="left")
    laya_daily = news.assign(news_class=np.select(
        [news["articles"] == 0, news["net_sum"] / news["articles"].where(news["articles"] > 0) <= -nr.TONE,
         news["net_sum"] / news["articles"].where(news["articles"] > 0) >= nr.TONE],
        ["none", "negative", "positive"], "mixed_neutral"))[["trade_date", "instrument", "news_class"]]
    daily_feats = daily_feats.drop(columns="news_class").merge(laya_daily, on=["trade_date", "instrument"], how="left")

    latest = frame[frame["trade_date"] == frame["trade_date"].max()].set_index("company_id")["pred_rank"]
    companies, details = [], {}
    for company, ticker in sorted(tickers.items(), key=lambda kv: kv[1]):
        agree = agreement_table(laya_pairs[laya_pairs["company_id"] == company],
                                llm_view[llm_view["company_id"] == company])
        detail = company_detail(ticker, company, frame, daily_events, links, rows, llm_view, agree, shown, decisions)
        details[ticker] = detail
        p = detail["profile"]
        companies.append({"ticker": ticker, "companyId": company, **names.get(company, {"nameEn": None, "nameAr": None}),
                          "latestRank": int(latest[company]), "articles": p["articles"], "newsDays": p["newsDays"],
                          "negativeShare": p["negativeShare"], "pendingEvents": p["pendingEvents"],
                          "riskSignals": p["riskSignals"]})
    events = events_section(rows, agreement_table(laya_pairs, llm_view), articles, tickers)
    events |= {"monthly": monthly_events(rows), "disagreements": disagreements(links, llm_view, rows, tickers),
               "scope": scope}
    pulse = pulse_section(articles, links, tickers) | {"coverage": coverage(links, tickers)}
    return {
        "llmProvenance": llm_kind, "llmSource": str(llm_path.relative_to(ROOT)) if llm_path.is_relative_to(ROOT) else str(llm_path),
        "dates": sorted(f"{d:%Y-%m-%d}" for d in frame["trade_date"].unique()),
        "pulse": pulse,
        "events": events,
        "companies": companies,
        "context": ranking_context(frame, news, rows, links, tickers),
        "market": market_section(frame, news, rows, links, daily_feats, tickers),
        "value": {"research": research_section(summary, frame),
                  "llmResidual": llm_rows, "llmResidualSummary": llm_summary,
                  "ablation": ablation_section(),
                  "screening": screening_section(news, frame)},
        "compare": model_compare_section(),
        "guardrails": quality,
        "feed": feed,
        "details": details,
    }


def load(conn, payload: dict) -> int:
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("DELETE FROM model_runs WHERE model_label = %s", (MODEL_LABEL,))
        cur.execute("INSERT INTO model_runs (model_label, config, metrics) VALUES (%s, %s, %s) RETURNING run_id",
                    (MODEL_LABEL, json.dumps(payload, ensure_ascii=False),
                     json.dumps({"smallest_holm_p": payload["value"]["research"]["smallestHolmP"],
                                 "llm_provenance": payload["llmProvenance"]})))
        return cur.fetchone()[0]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--llm-path", type=Path, default=LLM_PATH)
    parser.add_argument("--residuals-dir", type=Path, default=RESIDUALS_DIR)
    args = parser.parse_args()
    payload = build(args.llm_path, args.residuals_dir)
    size = len(json.dumps(payload, ensure_ascii=False).encode()) / 1e6
    print(f"{len(payload['companies'])} companies, {payload['pulse']['articles']} articles, "
          f"{payload['events']['eventRows']} event rows ({payload['llmProvenance']}), {size:.1f} MB")
    if args.dry_run:
        return
    from egx_mi.db import connect
    with connect() as conn:
        print(f"Loaded as run {load(conn, payload)} ({MODEL_LABEL})")


if __name__ == "__main__":
    main()
