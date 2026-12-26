"""Qwen financial-event output schema, shared by direct and indirect news.

Two layers:
* ``ModelEvent`` / ``ModelOutput``: what the LLM must return (enforced with
  JSON-schema structured output and re-validated here).
* ``EventRecord`` / ``ArticleResult``: what we store. ``event_id`` and the
  article envelope (article_id, news_type, model name/version, status) are set
  by our code, never by the model.

Definitions the prompt and validation follow:
* sentiment_intensity = strength of the event's sentiment, not its financial
  materiality; neutral events use ``not_applicable`` (or null).
* time_horizon = expected period of the potential financial impact, not the
  time until the event happens; ``unclear`` when the article does not support one.
* confidence = confidence that the extraction is correct, not the probability
  that the event occurs.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = "qwen-events-1.0"

NewsType = Literal["direct", "indirect"]

# Hybrid taxonomy: predefined categories plus "other" (the description carries the detail).
EVENT_TYPES = (
    "earnings_results",          # reported profit/loss, quarterly or annual results
    "revenue_sales",             # sales volumes, revenue, bookings, contracted sales
    "dividend",                  # cash or stock dividend declared/paid
    "capital_action",            # capital increase, rights issue, buyback, share split
    "debt_financing",            # loans, bonds, refinancing, credit facilities
    "merger_acquisition",        # M&A, stake purchase or sale, partnerships with equity
    "investment_expansion",      # new plant, capacity expansion, capex, new market entry
    "contract_award",            # contracts, tenders, supply agreements won or lost
    "production_operations",     # output, shutdowns, maintenance, supply disruption
    "pricing",                   # product price changes by the company or market
    "input_cost",                # raw material, energy, wage or other cost changes
    "regulation_policy",         # laws, regulation, licences, taxes, government policy
    "monetary_policy",           # central bank rates, reserve requirements, liquidity
    "fx_currency",               # exchange-rate moves, devaluation, FX availability
    "commodity_market",          # global/local commodity price moves (metals, fertiliser, sugar, oil)
    "macro_economy",             # inflation, GDP, trade balance, sovereign rating, crisis
    "legal_dispute",             # lawsuits, arbitration, fines, investigations
    "management_governance",     # board/management changes, AGM/EGM decisions
    "credit_rating",             # company or sovereign rating action
    "stock_market_activity",     # share price moves, trading volumes, index inclusion
    "other",
)
EventType = Literal[EVENT_TYPES]  # type: ignore[valid-type]

IMPACT_SUBJECTS = (
    "revenue", "profitability", "costs", "margins", "debt", "liquidity", "cash_flow",
    "production", "capacity", "demand", "market_share", "pricing_power", "exports",
    "capital_structure", "dividends", "valuation", "regulatory_exposure",
    "operations", "reputation", "other",
)
ImpactSubject = Literal[IMPACT_SUBJECTS]  # type: ignore[valid-type]

Polarity = Literal["positive", "negative", "neutral"]
Intensity = Literal["weak", "moderate", "strong", "not_applicable"]
TimeHorizon = Literal["short", "medium", "long", "unclear"]


class ModelEvent(BaseModel):
    """One event as the model returns it."""

    model_config = ConfigDict(extra="forbid")

    event_type: EventType
    event_description: str = Field(min_length=1)
    sentiment_polarity: Polarity
    sentiment_intensity: Intensity | None
    impact_subject: list[ImpactSubject] = Field(min_length=1)
    time_horizon: TimeHorizon
    confidence: float = Field(ge=0.0, le=1.0)
    affected_companies: list[str] = Field(min_length=1)
    evidence_text: str = Field(min_length=1)

    @field_validator("impact_subject", "affected_companies")
    @classmethod
    def _unique(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(values))

    @model_validator(mode="after")
    def _intensity_matches_polarity(self) -> "ModelEvent":
        if self.sentiment_polarity == "neutral":
            if self.sentiment_intensity not in (None, "not_applicable"):
                raise ValueError("neutral events must have null or not_applicable intensity")
            self.sentiment_intensity = "not_applicable"
        elif self.sentiment_intensity in (None, "not_applicable"):
            raise ValueError("positive/negative events need weak, moderate or strong intensity")
        return self


class ModelOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: list[ModelEvent]


class EventRecord(ModelEvent):
    event_id: str


class ArticleResult(BaseModel):
    """One stored line per article and model run."""

    schema_version: str = SCHEMA_VERSION
    article_id: int
    news_type: NewsType
    model_name: str
    model_version: str
    prompt_version: str
    status: Literal["ok", "failed"]
    events: list[EventRecord] = Field(default_factory=list)
    rejected_events: list[dict] = Field(default_factory=list)  # events dropped by validation, with reasons
    error: str | None = None
    processed_at: str


def model_output_json_schema() -> dict:
    """JSON schema passed to the inference server for structured (guided) decoding."""
    return ModelOutput.model_json_schema()
