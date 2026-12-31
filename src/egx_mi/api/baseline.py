"""/v1/baseline: the naive "recent volatility persists" baseline and the interval sensitivity table.

Read from the baseline run (egx_mi.models.naive_baseline). It is a reference point for the four
models, not a fifth model: the risk-ranking and comparison endpoints never list it.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from egx_mi.api.risk_ranking import Connection, Provenance

router = APIRouter(prefix="/v1/baseline", tags=["baseline"])

LABEL = "BASELINE_trailing_vol_20"  # egx_mi.models.naive_baseline.LABEL, kept here so the API does not import the models


class BaselineMetric(BaseModel):
    baseline: float
    price: float
    random: float
    difference: float
    low: float
    high: float
    daysBetter: float
    daysSame: float
    daysWorse: float


class BaselinePeriod(BaseModel):
    key: str
    label: str
    first: str
    last: str
    dates: int
    metrics: dict[str, BaselineMetric]


class IntervalMethod(BaseModel):
    key: str
    label: str
    block: int
    wrap: bool


class SensitivityRow(BaseModel):
    comparison: str
    label: str
    period: str
    periodLabel: str
    days: int
    mean: float
    intervals: dict[str, list[float]]


class Baseline(BaseModel):
    rule: str
    horizonSessions: int
    samples: int
    periods: list[BaselinePeriod]
    methods: list[IntervalMethod]
    sensitivity: list[SensitivityRow]


class BaselineEnvelope(BaseModel):
    data: Baseline
    provenance: Provenance


PROVENANCE = Provenance(
    kind="real",
    note="Real results: a fixed naive rule (rank by the last 20 sessions' volatility) scored on the same days, "
         "companies and actual ranks as the four models; intervals from the project's block bootstrap.",
    sources=["PostgreSQL: model_runs, predictions"])


@router.get("")
def baseline(conn: Connection) -> BaselineEnvelope:
    row = conn.execute("SELECT config FROM model_runs WHERE model_label = %s ORDER BY run_id DESC LIMIT 1",
                       (LABEL,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="No baseline run is loaded.")
    c = row["config"]
    methods = [IntervalMethod(**m) for m in c["bootstrap"]["methods"]]
    keys = [m.key for m in methods]
    return BaselineEnvelope(provenance=PROVENANCE, data=Baseline(
        rule=c["rule"], horizonSessions=c["horizon_sessions"], samples=c["bootstrap"]["samples"],
        periods=[BaselinePeriod(**p) for p in c["compare"]["periods"]], methods=methods,
        sensitivity=[SensitivityRow(comparison=r["comparison"], label=r["label"], period=r["period"],
                                    periodLabel=r["periodLabel"], days=r["days"], mean=r["mean"],
                                    intervals={k: r[k] for k in keys}) for r in c["sensitivity"]]))
