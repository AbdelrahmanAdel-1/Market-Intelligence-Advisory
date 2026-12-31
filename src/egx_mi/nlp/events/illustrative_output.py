"""ILLUSTRATIVE LLM event output, so the app can be built before the real JAIS output exists.

Not a model result. It follows the contract in ``llm_schema`` exactly, one record per real POC
article, so replacing this file with the real output needs no code change. Seeded and
deterministic. Evidence text is the article's own headline (never invented Arabic text).

Every record carries ``model_name = "simulated-illustrative"``: the evaluation layer rejects any
input whose model id starts with ``simulated``, so this data can never reach Level 2 there.

To make the Laya-vs-LLM views meaningful, polarity agrees with Laya's article label about 70% of
the time; that rate is a generator setting, not a finding.

Run: python -m egx_mi.nlp.events.illustrative_output [--output PATH]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from egx_mi.config import ROOT
from egx_mi.nlp.events.llm_schema import EVENT_STATUSES, EVENT_TYPES, validate_record

LAYA_PATH = ROOT / "data" / "processed" / "nlp" / "laya" / "final_article_sentiment.jsonl"
OUTPUT = ROOT / "data" / "interim" / "llm_events" / "illustrative_v1.jsonl"
MODEL_NAME = "simulated-illustrative"
SEED = 20261226
AGREE_WITH_LAYA = 0.7

TYPE_WEIGHTS = dict(zip(EVENT_TYPES, (16, 5, 1, 8, 5, 3, 7, 10, 9, 4, 12, 4, 6), strict=True))
STATUS_WEIGHTS = dict(zip(EVENT_STATUSES, (14, 30, 12, 30, 3, 2, 9), strict=True))
EVENTS_PER_ARTICLE = (0.22, 0.58, 0.17, 0.03)      # P(0), P(1), P(2), P(3) events
HORIZON_BY_TYPE = {"earnings": "short", "dividends": "short", "analysis_financial": "short",
                   "stock_exchange_decision": "short", "project": "long", "acquisition": "medium",
                   "financing": "medium", "capital_increase": "medium", "regulatory_approval": "medium"}


def _choice(rng: np.random.Generator, weights: dict[str, float]) -> str:
    keys = list(weights)
    p = np.array([weights[k] for k in keys], dtype=float)
    return keys[rng.choice(len(keys), p=p / p.sum())]


def _polarity(rng: np.random.Generator, laya_label: str | None) -> str:
    if laya_label in ("positive", "negative", "neutral") and rng.random() < AGREE_WITH_LAYA:
        return laya_label
    return str(rng.choice(["positive", "negative", "neutral"], p=[0.38, 0.27, 0.35]))


def _intensity(rng: np.random.Generator, polarity: str) -> float:
    if polarity == "neutral":
        return 0.0
    value = round(float(rng.uniform(0.2, 1.0)), 2)
    return value if polarity == "positive" else -value


def illustrative_records(articles: pd.DataFrame, seed: int = SEED) -> list[dict]:
    """``articles``: article_id, company_ids (list), title, predicted_sentiment (Laya, may be missing)."""
    records = []
    for row in articles.sort_values("article_id").itertuples(index=False):
        rng = np.random.default_rng([seed, int(row.article_id)])
        companies = list(row.company_ids)
        n_events = int(rng.choice(len(EVENTS_PER_ARTICLE), p=EVENTS_PER_ARTICLE))
        events = []
        for _ in range(n_events):
            event_type = _choice(rng, TYPE_WEIGHTS)
            affected = companies if len(companies) == 1 or rng.random() < 0.5 else \
                [companies[int(rng.integers(len(companies)))]]
            parts = []
            for company in affected:
                polarity = _polarity(rng, getattr(row, "predicted_sentiment", None))
                parts.append({"company_id": company, "sentiment_polarity": polarity,
                              "sentiment_intensity": _intensity(rng, polarity)})
            events.append({
                "event_type": event_type, "event_status": _choice(rng, STATUS_WEIGHTS),
                "evidence_text": str(row.title).strip() or "—", "impact_scope": "firm_level",
                "time_horizon": HORIZON_BY_TYPE.get(event_type, str(rng.choice(["short", "medium", "long", "unclear"]))),
                "affected_companies": parts})
        record = {"article_id": str(row.article_id), "news_type": "direct", "events": events,
                  "confidence": round(float(rng.uniform(0.55, 0.97)), 2) if events else None,
                  "model_name": MODEL_NAME, "provenance": {"kind": "illustrative", "seed": seed}}
        problems = validate_record(record)
        if problems:
            raise ValueError(f"Generator broke the contract for article {row.article_id}: {problems}")
        records.append(record)
    return records


def load_articles() -> pd.DataFrame:
    """Real POC articles from PostgreSQL (database article ids), with Laya's label joined on URL.

    The Laya file numbers articles differently from this database, so the URL is the join key.
    """
    from egx_mi.db import read_sql

    db = read_sql("SELECT article_id, url, company_ids, clean_title AS title FROM direct_poc_article_news")
    laya = pd.read_json(LAYA_PATH, lines=True)[["url", "predicted_sentiment"]]
    articles = db.merge(laya, on="url", how="left", validate="one_to_one")
    if articles["predicted_sentiment"].isna().any():
        raise ValueError(f"{int(articles['predicted_sentiment'].isna().sum())} articles have no Laya record.")
    return articles


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    output = parser.parse_args().output
    records = illustrative_records(load_articles())
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"{len(records)} illustrative records ({sum(len(r['events']) for r in records)} events) -> {output}")


if __name__ == "__main__":
    main()
