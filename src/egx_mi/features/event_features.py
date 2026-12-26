"""Features derived from the LLM event output (contract: egx_mi.nlp.events.llm_schema).

Three levels, all keyed on the canonical company_id:
* event rows: one per (article, event, affected company), with derived flags.
* article-company: the LLM's overall view of one company in one article, for Laya-vs-LLM agreement.
* company-day: counts and a confidence-weighted sentiment on the risk ranker's trading calendar.

No events is not neutral: counts are 0 on days without events, but sentiment stays missing (NaN).

Derived flags (ours, documented so they can be argued with):
* pending: status proposed / announced / approved (expected or decided, not yet done).
* risk_signal: negative polarity with |intensity| >= 0.5, or a negative event that was
  cancelled or rejected.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from egx_mi.nlp.events.llm_schema import PENDING_STATUSES, validate_record

STRONG = 0.5
EVENT_DAY_FEATURES = ["event_count", "positive_events", "negative_events", "pending_events",
                      "risk_signals", "net_event_sentiment"]


def event_company_rows(records: list[dict], articles: pd.DataFrame) -> pd.DataFrame:
    """``articles``: article_id (str or int) and trade_date. Records that break the contract are refused."""
    dates = dict(zip(articles["article_id"].astype(str), pd.to_datetime(articles["trade_date"]), strict=True))
    rows = []
    for record in records:
        problems = validate_record(record)
        if problems:
            raise ValueError(f"Article {record.get('article_id')}: {problems[:3]}")
        article = str(record["article_id"])
        if article not in dates:
            raise ValueError(f"Article {article} has no trade date.")
        for i, event in enumerate(record["events"]):
            for company in event["affected_companies"]:
                rows.append({
                    "article_id": article, "event_index": i, "company_id": company["company_id"],
                    "trade_date": dates[article], "event_type": event["event_type"],
                    "event_status": event["event_status"], "time_horizon": event["time_horizon"],
                    "evidence_text": event["evidence_text"], "polarity": company["sentiment_polarity"],
                    "intensity": float(company["sentiment_intensity"]), "confidence": float(record["confidence"])})
    columns = ["article_id", "event_index", "company_id", "trade_date", "event_type", "event_status",
               "time_horizon", "evidence_text", "polarity", "intensity", "confidence"]
    out = pd.DataFrame(rows, columns=columns)
    out["pending"] = out["event_status"].isin(PENDING_STATUSES)
    out["risk_signal"] = (out["polarity"] == "negative") & (
        (out["intensity"].abs() >= STRONG) | out["event_status"].isin(["cancelled", "rejected"]))
    return out


def article_company_view(rows: pd.DataFrame) -> pd.DataFrame:
    """The LLM's overall polarity for each (article, company): the sign of its summed intensities."""
    if rows.empty:
        return pd.DataFrame(columns=["article_id", "company_id", "events", "llm_polarity"])
    grouped = rows.groupby(["article_id", "company_id"])
    out = grouped.agg(events=("event_index", "size"), total=("intensity", "sum")).reset_index()
    out["llm_polarity"] = np.select([out["total"] > 0, out["total"] < 0], ["positive", "negative"], "neutral")
    return out.drop(columns="total")


def daily_event_features(rows: pd.DataFrame, company_ids: list[str], dates: pd.DatetimeIndex) -> pd.DataFrame:
    """Company-day features on the full calendar; rows outside it are refused."""
    dates = pd.DatetimeIndex(pd.to_datetime(dates)).normalize().unique().sort_values()
    outside = set(pd.to_datetime(rows["trade_date"])) - set(dates)
    if outside:
        raise ValueError(f"Event dates outside the calendar: {sorted(outside)[:3]}")
    unknown = set(rows["company_id"]) - set(company_ids)
    if unknown:
        raise ValueError(f"Unknown company ids: {sorted(unknown)[:3]}")
    work = rows.assign(weighted=rows["intensity"] * rows["confidence"],
                       positive=rows["polarity"] == "positive", negative=rows["polarity"] == "negative")
    daily = work.groupby(["company_id", "trade_date"]).agg(
        event_count=("event_index", "size"), positive_events=("positive", "sum"),
        negative_events=("negative", "sum"), pending_events=("pending", "sum"),
        risk_signals=("risk_signal", "sum"), weighted=("weighted", "sum"), weight=("confidence", "sum"))
    daily["net_event_sentiment"] = daily["weighted"] / daily["weight"]
    index = pd.MultiIndex.from_product([sorted(set(company_ids)), dates], names=["company_id", "trade_date"])
    out = daily.drop(columns=["weighted", "weight"]).reindex(index).reset_index()
    counts = EVENT_DAY_FEATURES[:-1]
    out[counts] = out[counts].fillna(0).astype(int)
    return out.sort_values(["trade_date", "company_id"], ignore_index=True)


def agreement_table(laya: pd.DataFrame, llm: pd.DataFrame) -> pd.DataFrame:
    """Counts of (Laya label, LLM polarity) over article-company pairs where both exist.

    ``laya``: article_id, company_id, laya_label. ``llm``: output of ``article_company_view``.
    """
    both = laya.merge(llm, on=["article_id", "company_id"], how="inner", validate="one_to_one")
    labels = ["positive", "neutral", "negative"]
    return pd.crosstab(both["laya_label"], both["llm_polarity"]).reindex(index=labels, columns=labels, fill_value=0)
