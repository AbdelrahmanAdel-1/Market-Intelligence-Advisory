"""Shared fixtures for the ranking-results loader and API tests.

``ranking_stage`` writes a synthetic ranking-report stage directory in the same layout as
egx_mi.models.ranking_report (that module imports LightGBM, so it is not used here). The quant
test tests/models/test_ranking_report.py::test_report_output_is_accepted_by_the_results_loader
keeps this layout honest by loading the real report's output.

``pg_dsn`` gives a throwaway schema with migrations V1, V5 and V24 applied. It needs
EGX_TEST_PG_DSN (never a database that holds real data); without it the DB tests skip.
"""
from __future__ import annotations

import csv
import json
import math
import os
import uuid
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from egx_mi.evaluation import ranking_evaluation as rev

ROOT = Path(__file__).resolve().parents[1]
REPORT_VERSION = "ranking-report-v1"
RANKED_LIST_COLUMNS = [
    "stage", "round", "trade_date", "rank", "instrument", "company_id", "predicted_score", "relevance_grade",
    "risk_adjusted_return", "forward_return_5d", "target_entry_date", "target_exit_date", "is_top3",
    "is_bottom3", "score_tie_size",
]
STAGE_ROUNDS = {"development": (1, 2, 3, 4), "lockbox": (5, 6)}
# Synthetic dates sit inside each round's real evaluation window, which the loader checks.
_SCHEDULE = json.loads((ROOT / "config" / "walk_forward_splits.json").read_text(encoding="utf-8"))
ROUND_WINDOWS = {int(r["round"]): (r.get("validation_start") or r["test_start"], r.get("validation_end") or r["test_end"])
                 for r in _SCHEDULE["rounds"]}
COMPANY_IDS = [f"EGXCO_T{i:02d}" for i in range(15)]
MIGRATIONS = ("V1__reference_and_companies.sql", "V5__model_outputs.sql", "V24__ranking_evaluation_results.sql")


def _json_safe(value):
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return None if math.isnan(value) or math.isinf(value) else float(value)
    if isinstance(value, np.bool_):
        return bool(value)
    return value


def _dump(path: Path, value) -> None:
    path.write_text(json.dumps(_json_safe(value), indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")


def _segment(round_number: int, n_dates: int, with_dates: bool, constant_first_date: bool, seed: int):
    rng = np.random.default_rng(seed + round_number)
    rows = []
    days = pd.bdate_range(*ROUND_WINDOWS[round_number])[:n_dates]
    if len(days) < n_dates:
        raise ValueError(f"R{round_number}'s window has only {len(days)} weekdays")
    for d, day in enumerate(days):
        target = rng.normal(size=15)
        grades = np.empty(15, dtype=int)
        grades[np.argsort(-target, kind="mergesort")] = np.repeat([4, 3, 2, 1, 0], 3)
        scores = np.zeros(15) if constant_first_date and d == 0 else target + rng.normal(size=15)
        for i in range(15):
            row = {"instrument": f"T{i:02d}", "company_id": COMPANY_IDS[i], "trade_date": day,
                   "relevance_grade": int(grades[i]), "risk_adjusted_return": float(target[i]),
                   "forward_return_5d": float(target[i] / 20), "predicted_score": float(scores[i])}
            if with_dates:
                row["target_entry_date"] = day + pd.offsets.BDay(1)
                row["target_exit_date"] = day + pd.offsets.BDay(6)
            rows.append(row)
    return pd.DataFrame(rows)


def write_ranking_stage(directory: Path, stage: str = "development", *, with_dates: bool = False,
                        n_dates: int = 3, constant_first_date: bool = False, seed: int = 0) -> Path:
    """Write a stage directory the way ranking_report._write_stage does."""
    directory.mkdir(parents=True)
    rows = []
    for round_number in STAGE_ROUNDS[stage]:
        frame = _segment(round_number, n_dates, with_dates, constant_first_date, seed)
        ranked, daily, summary = rev.evaluate_round(frame)
        ranked.insert(0, "stage", stage)
        ranked.insert(1, "round", round_number)
        ranked = ranked[[column for column in RANKED_LIST_COLUMNS if column in ranked.columns]]
        daily.insert(0, "stage", stage)
        daily.insert(1, "round", round_number)
        summary = {"stage": stage, "round": round_number, **summary, "model_iterations": 4}
        round_dir = directory / f"round_{round_number}"
        round_dir.mkdir()
        for name, table in (("ranked_lists.csv", ranked), ("daily_metrics.csv", daily)):
            table.to_csv(round_dir / name, index=False, date_format="%Y-%m-%d", lineterminator="\n")
        _dump(round_dir / "round_report.json", {"report_version": REPORT_VERSION, **summary})
        rows.append({"stage": stage, "round": str(round_number),
                     **{k: v for k, v in summary.items() if k not in ("stage", "round")}})
    table = pd.DataFrame(rows)
    if stage == "development":
        numeric = table.drop(columns=["stage", "round"]).mean(numeric_only=True)
        table = pd.concat([table, pd.DataFrame([{"stage": stage, "round": "mean_R1_R4", **numeric.to_dict()}])],
                          ignore_index=True)
    _dump(directory / "summary.json", {"report_version": REPORT_VERSION, "stage": stage,
                                       "rounds": table.to_dict("records"), "note": f"Synthetic {stage} stage."})
    reproducibility = {"report_version": REPORT_VERSION, "stage": stage, "models_refit_or_tuned": False}
    if stage == "lockbox":
        reproducibility["manifest_sha256"] = "b" * 64
    _dump(directory / "reproducibility.json", reproducibility)
    return directory


def _stored_exactly(conn, stage_dir: Path, run_ids: dict[int, int]) -> None:
    """Every stored number equals Python's float() of the CSV text (empty text = NULL)."""
    from egx_mi.evaluation.load_ranking_results import DAILY_FLOATS

    def number(text: str):
        return None if text == "" else float(text)

    def rows(path: Path) -> list[dict[str, str]]:
        with path.open(newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))

    for round_number, run_id in run_ids.items():
        round_dir = Path(stage_dir) / f"round_{round_number}"
        expected = {(r["company_id"], r["trade_date"]): tuple(number(r[c]) for c in
                    ("predicted_score", "risk_adjusted_return", "forward_return_5d"))
                    for r in rows(round_dir / "ranked_lists.csv")}
        stored = {(company, day.isoformat()): tuple(values) for company, day, *values in conn.execute(
            "SELECT p.company_id, p.trade_date, p.score, o.risk_adjusted_return, o.forward_return_5d "
            "FROM predictions p JOIN prediction_outcomes o USING (run_id, company_id, trade_date) "
            "WHERE p.run_id = %s", (run_id,))}
        assert stored == expected, f"R{round_number} ranked-list numbers differ from the CSV text"
        expected = {r["trade_date"]: tuple(number(r[c]) for c in DAILY_FLOATS)
                    for r in rows(round_dir / "daily_metrics.csv")}
        stored = {day.isoformat(): tuple(values) for day, *values in conn.execute(
            f"SELECT trade_date, {', '.join(DAILY_FLOATS)} FROM ranking_daily_metrics WHERE run_id = %s",
            (run_id,))}
        assert stored == expected, f"R{round_number} daily metrics differ from the CSV text"


@pytest.fixture
def stored_exactly():
    """stored_exactly(conn, stage_dir, run_ids): assert the database holds the report's numbers exactly."""
    return _stored_exactly


@pytest.fixture
def ranking_stage(tmp_path):
    """Factory: ranking_stage(stage="development", **options) -> stage directory."""
    counter = iter(range(1000))

    def make(stage: str = "development", **options) -> Path:
        return write_ranking_stage(tmp_path / f"report_{next(counter)}" / stage, stage, **options)

    return make


@pytest.fixture
def pg_dsn():
    """DSN of a fresh schema with V1, V5 and V24 applied and 15 synthetic companies; dropped afterwards."""
    base = os.environ.get("EGX_TEST_PG_DSN")
    if not base:
        pytest.skip("EGX_TEST_PG_DSN is not set (needs a throwaway PostgreSQL database)")
    import psycopg
    from psycopg.conninfo import make_conninfo

    schema = f"test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(base, autocommit=True) as conn:
        conn.execute(f'CREATE SCHEMA "{schema}"')
    dsn = make_conninfo(base, options=f"-c search_path={schema}")
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            for name in MIGRATIONS:
                conn.execute((ROOT / "database" / "migrations" / name).read_text(encoding="utf-8"))
            with conn.cursor() as cur:
                cur.executemany("INSERT INTO companies (company_id, isin, name_en, name_ar) VALUES (%s, %s, %s, %s)",
                                [(cid, f"EGT{i:09d}", f"Company {i:02d}", None) for i, cid in enumerate(COMPANY_IDS)])
        yield dsn
    finally:
        with psycopg.connect(base, autocommit=True) as conn:
            conn.execute(f'DROP SCHEMA "{schema}" CASCADE')
