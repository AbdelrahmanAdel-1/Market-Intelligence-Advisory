"""The LLM event-extraction output contract (JAIS, Direct-news POC) and a light validator.

Values follow the evaluation layer's ``llm_poc_numeric`` profile (config/nlp/evaluation_layer.yaml on
branch evaluation-layer). One record per article:

    {"article_id": "17407", "news_type": "direct", "confidence": 0.7,
     "events": [{"event_type": "dividends", "event_status": "proposed", "evidence_text": "...",
                 "impact_scope": "firm_level", "time_horizon": "short",
                 "affected_companies": [{"company_id": "EGXCO_...", "sentiment_polarity": "neutral",
                                         "sentiment_intensity": 0}]}]}

* ``confidence`` is one value per article (confidence that the extraction is correct).
* ``sentiment_intensity`` is signed: positive in (0, 1], negative in [-1, 0), neutral exactly 0.
"""
from __future__ import annotations

import math
from typing import Any

EVENT_TYPES = ("earnings", "capital_increase", "capital_decrease", "dividends", "acquisition",
               "sale_of_stake", "financing", "project", "board_decision", "regulatory_approval",
               "analysis_financial", "stock_exchange_decision", "other")
EVENT_STATUSES = ("proposed", "announced", "approved", "completed", "cancelled", "rejected", "unclear")
TIME_HORIZONS = ("short", "medium", "long", "unclear")
IMPACT_SCOPES = ("firm_level",)
POLARITIES = ("positive", "negative", "neutral")

# Derived groupings used by the feature layer (ours, not the model's).
PENDING_STATUSES = frozenset({"proposed", "announced", "approved"})      # decided or expected, not yet done
RESOLVED_STATUSES = frozenset({"completed", "cancelled", "rejected"})
EVENT_LABELS = {
    "earnings": "Earnings", "capital_increase": "Capital increase", "capital_decrease": "Capital decrease",
    "dividends": "Dividends", "acquisition": "Acquisition", "sale_of_stake": "Sale of stake",
    "financing": "Financing", "project": "Project", "board_decision": "Board decision",
    "regulatory_approval": "Regulatory approval", "analysis_financial": "Financial analysis",
    "stock_exchange_decision": "Stock exchange decision", "other": "Other",
}


def validate_record(record: dict[str, Any]) -> list[str]:
    """Problems with one article record; an empty list means it follows the contract."""
    problems: list[str] = []
    if not str(record.get("article_id", "")).strip():
        problems.append("article_id is missing")
    if record.get("news_type") != "direct":
        problems.append(f"news_type={record.get('news_type')!r}; the POC handles direct news only")
    events = record.get("events")
    if not isinstance(events, list):
        return problems + ["events must be a list"]
    confidence = record.get("confidence")
    if events and not (_number(confidence) and 0 <= confidence <= 1):
        problems.append(f"confidence={confidence!r} must be in [0, 1]")
    for i, event in enumerate(events):
        where = f"events[{i}]"
        for field, allowed in (("event_type", EVENT_TYPES), ("event_status", EVENT_STATUSES),
                               ("time_horizon", TIME_HORIZONS), ("impact_scope", IMPACT_SCOPES)):
            if event.get(field) not in allowed:
                problems.append(f"{where}.{field}={event.get(field)!r} is not allowed")
        if not str(event.get("evidence_text", "")).strip():
            problems.append(f"{where}.evidence_text is empty")
        companies = event.get("affected_companies")
        if not isinstance(companies, list) or not companies:
            problems.append(f"{where}.affected_companies must be a non-empty list")
            continue
        for j, company in enumerate(companies):
            at = f"{where}.affected_companies[{j}]"
            polarity, intensity = company.get("sentiment_polarity"), company.get("sentiment_intensity")
            if not str(company.get("company_id", "")).startswith("EGXCO_"):
                problems.append(f"{at}.company_id must be a canonical EGXCO_ id")
            if polarity not in POLARITIES:
                problems.append(f"{at}.sentiment_polarity={polarity!r} is not allowed")
            elif not (_number(intensity) and -1 <= intensity <= 1):
                problems.append(f"{at}.sentiment_intensity={intensity!r} must be a number in [-1, 1]")
            elif (polarity == "neutral" and intensity != 0) or (polarity == "positive" and intensity <= 0) \
                    or (polarity == "negative" and intensity >= 0):
                problems.append(f"{at}: intensity {intensity} does not match polarity {polarity}")
    return problems


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
