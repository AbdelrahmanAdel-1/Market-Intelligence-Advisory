"""The closed list of intents and the strict schema for what the language model may return.

The model returns JSON only. Sentinel values ("none", "", 0) stand for "not given" so the JSON schema stays
simple; `parse_understood` turns them into None and rejects anything outside the allowlists.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from egx_mi.assistant.glossary import TERMS

INTENTS: tuple[str, ...] = (
    "ranking",                       # 1 ranking or top N for a model and date
    "company_rank",                  # 2 one company's rank and predicted volatility
    "why_rank",                      # 3 why a company has its rank (exact contributions)
    "rank_change",                   # 4 why its rank changed between two dates
    "predicted_vs_actual",           # 5 predicted against actual result
    "compare_companies",             # 6 compare 2-3 companies
    "compare_models",                # 7 compare models A-D and the naive baseline
    "news_help",                     # 8 does news help?
    "company_summary",               # 9 company summary
    "news",                          # 10 news for a company or period
    "available_data",                # 11 dates, companies, models, article counts
    "glossary",                      # 12 meaning of a term used in the app
    "capabilities",                  # 13 what Dalil can do
    "clarification_needed",          # 14
    "buy_sell_or_price_prediction",  # 15
    "not_supported",                 # 16
)
Intent = Literal[
    "ranking", "company_rank", "why_rank", "rank_change", "predicted_vs_actual", "compare_companies",
    "compare_models", "news_help", "company_summary", "news", "available_data", "glossary", "capabilities",
    "clarification_needed", "buy_sell_or_price_prediction", "not_supported",
    "company_list",   # button only ("See the 15 companies"): not in INTENTS, so the language model never returns it
]
Language = Literal["en", "ar"]
ModelLetter = Literal["A", "B", "C", "D"]
DateKeyword = Literal["latest", "first"]
Period = Literal["unseen", "development"]
UnsupportedPart = Literal["advice", "price_prediction", "outside_app", "code_or_changes"]
UNSUPPORTED_PARTS: tuple[str, ...] = ("advice", "price_prediction", "outside_app", "code_or_changes")

MAX_COMPANIES = 3
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ARABIC = re.compile(r"[\u0600-\u06FF]")


class Understood(BaseModel):
    """A validated reading of the question. Raw company mentions are kept only for resolution, never shown."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    intent: Intent
    language: Language
    companies: tuple[str, ...] = Field(default=(), max_length=MAX_COMPANIES)
    model: ModelLetter | None = None
    date: dt.date | None = None
    date_from: dt.date | None = None
    date_keyword: DateKeyword | None = None
    top_n: int | None = Field(default=None, ge=1, le=15)
    term: str | None = None
    period: Period | None = None
    unsupported_part: UnsupportedPart | None = None
    # "least": a ranking from the least volatile up. Only our own buttons set it (not in the model's JSON schema).
    order: Literal["least"] | None = None
    # The question names a company that is none of ours (a yes/no from the reader, never a name or any text).
    other_company: bool | None = None   # True or unset

    @field_validator("term")
    @classmethod
    def _known_term(cls, v: str | None) -> str | None:
        if v is not None and v not in TERMS:
            raise ValueError("unknown glossary term")
        return v

    @field_validator("companies")
    @classmethod
    def _short_mentions(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        out = tuple(m.strip() for m in v if m and m.strip())
        if any(len(m) > 60 for m in out):
            raise ValueError("company mention too long")
        return out


def json_schema() -> dict:
    """The response schema sent to the model: enums everywhere, sentinels instead of nulls."""
    return {
        "type": "object",
        "properties": {
            "intent": {"type": "string", "enum": list(INTENTS)},
            "language": {"type": "string", "enum": ["en", "ar"]},
            "companies": {"type": "array", "items": {"type": "string"}, "maxItems": MAX_COMPANIES},
            "model": {"type": "string", "enum": ["A", "B", "C", "D", "none"]},
            "date": {"type": "string", "description": "YYYY-MM-DD or empty"},
            "date_from": {"type": "string", "description": "YYYY-MM-DD or empty"},
            "date_keyword": {"type": "string", "enum": ["latest", "first", "none"]},
            "top_n": {"type": "integer", "description": "1 to 15, or 0 when not given"},
            "term": {"type": "string", "enum": [*TERMS.keys(), "none"]},
            "period": {"type": "string", "enum": ["unseen", "development", "none"]},
            "unsupported_part": {"type": "string", "enum": [*UNSUPPORTED_PARTS, "none"]},
            "other_company": {"type": "boolean", "description": "true if the question names a company that is not "
                              "one of the study companies"},
        },
        "required": ["intent", "language", "companies", "model", "date", "date_from", "date_keyword", "top_n",
                     "term", "period", "unsupported_part", "other_company"],
    }


class InvalidUnderstanding(ValueError):
    """The model's output was not valid JSON for the schema. Never shown; the user gets a fixed message."""


def _date(v: object) -> dt.date | None:
    if v in (None, "", "none"):
        return None
    if not isinstance(v, str) or not _ISO.match(v):
        raise InvalidUnderstanding("date is not YYYY-MM-DD")
    try:
        return dt.date.fromisoformat(v)
    except ValueError as e:
        raise InvalidUnderstanding("date is not a calendar date") from e


def detect_language(question: str) -> Language:
    """Our own check: Arabic letters mean an Arabic answer, whatever the model said."""
    return "ar" if _ARABIC.search(question) else "en"


def parse_understood(raw: str | bytes | dict, question: str) -> Understood:
    """Parse and validate the model's JSON. Anything outside the schema raises InvalidUnderstanding."""
    try:
        data = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
    except (json.JSONDecodeError, TypeError) as e:
        raise InvalidUnderstanding("not JSON") from e
    if not isinstance(data, dict):
        raise InvalidUnderstanding("not an object")
    allowed = set(json_schema()["properties"])
    if set(data) - allowed:
        raise InvalidUnderstanding("unexpected keys")
    companies = data.get("companies") or []
    if not isinstance(companies, list) or not all(isinstance(c, str) for c in companies):
        raise InvalidUnderstanding("companies is not a list of strings")
    top_n = data.get("top_n")
    if top_n in (0, None):
        top_n = None
    elif not isinstance(top_n, int) or isinstance(top_n, bool):
        raise InvalidUnderstanding("top_n is not an integer")
    try:
        return Understood(
            intent=data.get("intent"),
            language=detect_language(question),
            companies=tuple(companies[:MAX_COMPANIES]),
            model=None if data.get("model") in (None, "none", "") else data.get("model"),
            date=_date(data.get("date")),
            date_from=_date(data.get("date_from")),
            date_keyword=None if data.get("date_keyword") in (None, "none", "") else data.get("date_keyword"),
            top_n=top_n,
            term=None if data.get("term") in (None, "none", "") else data.get("term"),
            period=None if data.get("period") in (None, "none", "") else data.get("period"),
            unsupported_part=None if data.get("unsupported_part") in (None, "none", "", False) else data.get("unsupported_part"),
            other_company=True if data.get("other_company") is True else None,
        )
    except ValidationError as e:
        raise InvalidUnderstanding("schema violation") from e
