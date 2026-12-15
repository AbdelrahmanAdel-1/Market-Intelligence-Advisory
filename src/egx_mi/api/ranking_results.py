"""/v1/ranking-results: walk-forward LambdaMART ranking results loaded by load_ranking_results.

Values are served as the ranking report wrote them; nothing is recomputed here. The final lockbox
stage is hidden (404) unless the app was created with include_lockbox (EGX_API_INCLUDE_LOCKBOX=1),
because publishing lockbox results needs the project owner's approval.
"""
from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg.rows import dict_row

from egx_mi.api import schemas as s

# Same label load_ranking_results writes (not imported: that would pull pandas into the API).
MODEL_LABEL = "A_quant_only_evaluation"
CONNECT_TIMEOUT_SECONDS = 5
STATEMENT_TIMEOUT = "10s"
MEAN_ROUND = "mean_R1_R4"
STAGE_ORDER = ("development", "lockbox")
STAGE_LABELS = {
    "development": "Development: R1-R4 outer validation",
    "lockbox": "Final lockbox: R5-R6 test",
}
CORRELATIONS = ("ic", "rank_ic", "ic_return", "rank_ic_return")
SPREADS = ("spread_target", "spread_return", "spread_target_tie_aware", "spread_return_tie_aware")
# Blank on the stage mean row, as in report.md: an average count, t-statistic or standard deviation
# means nothing.
MEAN_ROW_BLANK = {"n_dates", "n_observations", "model_iterations", "min_distinct_scores",
                  "top3_boundary_tie_dates", "bottom3_boundary_tie_dates", "t_stat", "std",
                  "defined_dates", "undefined_dates"}
SOURCES = ["PostgreSQL: model_runs, predictions, prediction_outcomes, ranking_daily_metrics, ranking_evaluation_stages"]

router = APIRouter(prefix="/v1/ranking-results", tags=["ranking results"])


def connection(request: Request) -> Iterator[psycopg.Connection]:
    """One read-only connection per request."""
    # Without a timeout libpq waits on an unreachable host for as long as the OS lets it.
    conn = psycopg.connect(request.app.state.dsn, row_factory=dict_row, connect_timeout=CONNECT_TIMEOUT_SECONDS)
    conn.read_only = True
    # A query waiting on a lock (e.g. during a migration) fails with 503 instead of hanging.
    conn.execute(f"SET statement_timeout = '{STATEMENT_TIMEOUT}'")
    try:
        yield conn
    finally:
        conn.close()


Connection = Annotated[psycopg.Connection, Depends(connection)]


def _provenance(*stages: str) -> s.Provenance:
    note = ("Real results: Model A (LambdaMART, price features only) ranking the 15 PoC companies on each "
            "walk-forward evaluation date, copied from the ranking report into PostgreSQL. No trading costs; "
            "not evidence of profitability or of beating the EGX30.")
    if "development" in stages:
        note += " Development rounds R1-R4 were examined by earlier experiments, so they are not an independent estimate."
    if "lockbox" in stages:
        note += " Final lockbox: reported once and never used for tuning."
    return s.Provenance(kind="real", note=note, sources=SOURCES)


def _visible_stages(request: Request) -> tuple[str, ...]:
    return STAGE_ORDER if request.app.state.include_lockbox else ("development",)


def _check_stage(request: Request, stage: str) -> None:
    if stage not in _visible_stages(request):
        raise HTTPException(status_code=404, detail=f"No ranking results for stage {stage!r}.")


def _int(value: Any) -> int | None:
    return None if value is None else int(value)


def _float(value: Any) -> float | None:
    return None if value is None else float(value)


def _stats(record: dict[str, Any], name: str, blank: set[str], correlation: bool) -> dict[str, Any]:
    def get(key: str, cast):
        return None if key in blank else cast(record.get(f"{name}_{key}"))

    stats = {"mean": get("mean", _float), "std": get("std", _float), "t_stat": get("t_stat", _float),
             "positive_share": get("positive_share", _float), "defined_dates": get("defined_dates", _int),
             "undefined_dates": get("undefined_dates", _int)}
    if correlation:
        stats["ir"] = get("ir", _float)
    return stats


def _round_summary(record: dict[str, Any], *, round_number: int | None, run_id: int | None = None,
                   first: dt.date | None = None, last: dt.date | None = None) -> s.RoundSummary:
    is_mean = round_number is None
    blank = MEAN_ROW_BLANK if is_mean else set()

    def count(key: str) -> int | None:
        return None if key in blank else _int(record.get(key))

    return s.RoundSummary(
        round=round_number, label="Mean R1-R4" if is_mean else f"R{round_number}", is_mean=is_mean,
        run_id=run_id, first_date=first, last_date=last,
        n_dates=count("n_dates"), n_observations=count("n_observations"),
        model_iterations=count("model_iterations"),
        **{f"ndcg_at_{k}": _float(record.get(f"ndcg_at_{k}")) for k in (3, 5, 10)},
        **{name: _stats(record, name, blank, True) for name in CORRELATIONS},
        **{name: _stats(record, name, blank, False) for name in SPREADS},
        **{f"{side}_mean_{kind}": _float(record.get(f"{side}_mean_{kind}"))
           for side in ("top3", "bottom3") for kind in ("target", "return")},
        min_distinct_scores=count("min_distinct_scores"),
        top3_boundary_tie_dates=count("top3_boundary_tie_dates"),
        bottom3_boundary_tie_dates=count("bottom3_boundary_tie_dates"),
    )


def _runs(conn: psycopg.Connection, stages: tuple[str, ...]) -> list[dict[str, Any]]:
    return conn.execute(
        "SELECT r.run_id, r.stage, r.walk_forward_round, r.metrics, "
        "       min(d.trade_date) AS first_date, max(d.trade_date) AS last_date "
        "FROM model_runs r LEFT JOIN ranking_daily_metrics d USING (run_id) "
        "WHERE r.model_label = %s AND r.stage = ANY(%s) "
        "GROUP BY r.run_id ORDER BY r.walk_forward_round",
        (MODEL_LABEL, list(stages))).fetchall()


def _run(conn: psycopg.Connection, stage: str, round_number: int) -> dict[str, Any]:
    runs = [run for run in _runs(conn, (stage,)) if run["walk_forward_round"] == round_number]
    if not runs:
        raise HTTPException(status_code=404, detail=f"No {stage} results for round {round_number}.")
    return runs[0]


@router.get("", response_model=s.Envelope[s.RankingResults])
def list_results(request: Request, conn: Connection):
    stages = _visible_stages(request)
    stage_rows = conn.execute(
        "SELECT stage, report_version, summary, loaded_at FROM ranking_evaluation_stages "
        "WHERE model_label = %s AND stage = ANY(%s)", (MODEL_LABEL, list(stages))).fetchall()
    runs = _runs(conn, stages)
    results = []
    for row in sorted(stage_rows, key=lambda r: STAGE_ORDER.index(r["stage"])):
        rounds = [_round_summary(run["metrics"], round_number=run["walk_forward_round"], run_id=run["run_id"],
                                 first=run["first_date"], last=run["last_date"])
                  for run in runs if run["stage"] == row["stage"]]
        if not rounds:  # a stage row whose runs were deleted by hand: don't list a mean without rounds
            continue
        mean = next((record for record in row["summary"].get("rounds", []) if record.get("round") == MEAN_ROUND),
                    None)
        results.append(s.StageResults(
            stage=row["stage"], label=STAGE_LABELS[row["stage"]], note=row["summary"].get("note", ""),
            report_version=row["report_version"], loaded_at=row["loaded_at"], rounds=rounds,
            mean=_round_summary(mean, round_number=None) if mean else None))
    return s.Envelope[s.RankingResults](data=s.RankingResults(stages=results),
                                         provenance=_provenance(*(stage.stage for stage in results)))


@router.get("/{stage}/rounds/{round_number}", response_model=s.Envelope[s.RoundDetail])
def round_detail(stage: str, round_number: int, request: Request,
                 conn: Connection):
    _check_stage(request, stage)
    run = _run(conn, stage, round_number)
    daily = conn.execute(
        "SELECT trade_date AS date, ndcg_at_3, ndcg_at_5, ndcg_at_10, ic, rank_ic, ic_return, rank_ic_return, "
        "       n_distinct_scores, top3_boundary_tie, bottom3_boundary_tie, top3_mean_target, "
        "       bottom3_mean_target, spread_target, spread_target_tie_aware, top3_mean_return, "
        "       bottom3_mean_return, spread_return, spread_return_tie_aware "
        "FROM ranking_daily_metrics WHERE run_id = %s ORDER BY trade_date", (run["run_id"],)).fetchall()
    detail = s.RoundDetail(
        stage=stage, round=round_number,
        summary=_round_summary(run["metrics"], round_number=round_number, run_id=run["run_id"],
                               first=run["first_date"], last=run["last_date"]),
        daily=[s.DailyMetric(**row) for row in daily], dates=[row["date"] for row in daily])
    return s.Envelope[s.RoundDetail](data=detail, provenance=_provenance(stage))


@router.get("/{stage}/rounds/{round_number}/ranked-lists/{trade_date}", response_model=s.Envelope[s.RankedList])
def ranked_list(stage: str, round_number: int, trade_date: dt.date, request: Request,
                conn: Connection):
    _check_stage(request, stage)
    run = _run(conn, stage, round_number)
    rows = conn.execute(
        "SELECT p.rank, o.instrument, p.company_id, c.name_en, c.name_ar, p.score, o.relevance_grade, "
        "       o.risk_adjusted_return, o.forward_return_5d, o.target_entry_date, o.target_exit_date, "
        "       o.score_tie_size "
        "FROM predictions p "
        "JOIN prediction_outcomes o USING (run_id, company_id, trade_date) "
        "LEFT JOIN companies c ON c.company_id = p.company_id "
        "WHERE p.run_id = %s AND p.trade_date = %s ORDER BY p.rank", (run["run_id"], trade_date)).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail=f"R{round_number} has no ranked list on {trade_date}.")
    size = len(rows)
    # Flags follow from the rank; the loader checked that they equal the report's own flags.
    ranked = [s.RankedListRow(**row, is_top3=row["rank"] <= 3, is_bottom3=row["rank"] > size - 3) for row in rows]
    return s.Envelope[s.RankedList](
        data=s.RankedList(stage=stage, round=round_number, date=trade_date, rows=ranked),
        provenance=_provenance(stage))
