"""Response models. They mirror the Zod schemas in dashboard/lib/data/schemas.ts (camelCase JSON).

Every response is an envelope {data, provenance}, the contract the dashboard's HTTP adapter expects.
"""
from __future__ import annotations

import datetime as dt
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

T = TypeVar("T")


class Model(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, serialize_by_alias=True)


class Provenance(Model):
    kind: Literal["real", "illustrative", "mixed"]
    note: str
    sources: list[str] = []


class Envelope(Model, Generic[T]):
    data: T
    provenance: Provenance


class Stats(Model):
    """Daily values of one metric, summarized over a round (undefined days are counted, not dropped)."""
    mean: float | None
    std: float | None
    t_stat: float | None
    positive_share: float | None
    defined_dates: int | None
    undefined_dates: int | None


class CorrelationStats(Stats):
    ir: float | None


class RoundSummary(Model):
    round: int | None
    label: str
    is_mean: bool
    run_id: int | None
    first_date: dt.date | None
    last_date: dt.date | None
    n_dates: int | None
    n_observations: int | None
    model_iterations: int | None
    ndcg_at_3: float | None
    ndcg_at_5: float | None
    ndcg_at_10: float | None
    ic: CorrelationStats
    rank_ic: CorrelationStats
    ic_return: CorrelationStats
    rank_ic_return: CorrelationStats
    spread_target: Stats
    spread_return: Stats
    spread_target_tie_aware: Stats
    spread_return_tie_aware: Stats
    top3_mean_target: float | None
    bottom3_mean_target: float | None
    top3_mean_return: float | None
    bottom3_mean_return: float | None
    min_distinct_scores: int | None
    top3_boundary_tie_dates: int | None
    bottom3_boundary_tie_dates: int | None


class StageResults(Model):
    stage: Literal["development", "lockbox"]
    label: str
    note: str
    report_version: str
    loaded_at: dt.datetime
    rounds: list[RoundSummary]
    mean: RoundSummary | None


class RankingResults(Model):
    stages: list[StageResults]


class DailyMetric(Model):
    date: dt.date
    ndcg_at_3: float
    ndcg_at_5: float
    ndcg_at_10: float
    ic: float | None
    rank_ic: float | None
    ic_return: float | None
    rank_ic_return: float | None
    n_distinct_scores: int
    top3_boundary_tie: bool
    bottom3_boundary_tie: bool
    top3_mean_target: float
    bottom3_mean_target: float
    spread_target: float
    spread_target_tie_aware: float
    top3_mean_return: float
    bottom3_mean_return: float
    spread_return: float
    spread_return_tie_aware: float


class RoundDetail(Model):
    stage: Literal["development", "lockbox"]
    round: int
    summary: RoundSummary
    daily: list[DailyMetric]
    dates: list[dt.date]


class RankedListRow(Model):
    rank: int
    instrument: str
    company_id: str
    name_en: str | None
    name_ar: str | None
    score: float
    relevance_grade: int
    risk_adjusted_return: float
    forward_return_5d: float = Field(alias="forwardReturn5d")  # to_camel would give "forwardReturn5D"
    target_entry_date: dt.date | None
    target_exit_date: dt.date | None
    is_top3: bool
    is_bottom3: bool
    score_tie_size: int


class RankedList(Model):
    stage: Literal["development", "lockbox"]
    round: int
    date: dt.date
    rows: list[RankedListRow]
