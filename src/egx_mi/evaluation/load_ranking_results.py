"""Load a ranking-report stage (``egx_mi.models.ranking_report``) into PostgreSQL for the dashboard.

The report writes one directory per stage::

    <stage-dir>/summary.json, reproducibility.json
    <stage-dir>/round_N/ranked_lists.csv, daily_metrics.csv, round_report.json

This module validates that directory and copies it into ``model_runs``, ``predictions``,
``prediction_outcomes``, ``ranking_daily_metrics`` and ``ranking_evaluation_stages`` (V24).
It recomputes nothing: every score, rank, outcome and metric is the value the report wrote.

Development (R1-R4) and final lockbox (R5-R6) stages stay separate. Loading a lockbox stage
needs ``--allow-lockbox``: rows in a shared database are visible to everyone with access,
so get the project owner's disclosure approval first.

    python -m egx_mi.evaluation.load_ranking_results data/processed/ranking/ranking_evaluation/development
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from egx_mi.config import ROOT
from egx_mi.evaluation.ranking_evaluation import GROUP_SIZE, TOP_N

REPORT_VERSION = "ranking-report-v1"
# Not the live "A_quant_only" label: a reader picking the latest Model A run must never get an
# evaluation round (least of all a lockbox one). Evaluation runs also always have stage set.
MODEL_LABEL = "A_quant_only_evaluation"
STAGES = ("development", "lockbox")
MEAN_ROUND = "mean_R1_R4"
SPLIT_CONFIG = ROOT / "config" / "walk_forward_splits.json"

RANKED_REQUIRED = [
    "stage", "round", "trade_date", "rank", "instrument", "company_id", "predicted_score",
    "relevance_grade", "risk_adjusted_return", "forward_return_5d", "is_top3", "is_bottom3", "score_tie_size",
]
# The real US-03 split files do not carry these; the report writes them only when the input has them.
RANKED_OPTIONAL = ["target_entry_date", "target_exit_date"]
DAILY_METRIC_COLUMNS = [
    "trade_date", "ndcg_at_3", "ndcg_at_5", "ndcg_at_10", "ic", "rank_ic", "ic_return", "rank_ic_return",
    "n_distinct_scores", "top3_boundary_tie", "bottom3_boundary_tie",
    "top3_mean_target", "bottom3_mean_target", "spread_target", "spread_target_tie_aware",
    "top3_mean_return", "bottom3_mean_return", "spread_return", "spread_return_tie_aware",
]
DAILY_COLUMNS = ["stage", "round", *DAILY_METRIC_COLUMNS]
DAILY_NULLABLE = {"ic", "rank_ic", "ic_return", "rank_ic_return"}
RANKED_INTS = ["round", "rank", "relevance_grade", "score_tie_size"]
RANKED_FLOATS = ["predicted_score", "risk_adjusted_return", "forward_return_5d"]
DAILY_INTS = ["round", "n_distinct_scores"]
DAILY_FLOATS = [column for column in DAILY_METRIC_COLUMNS
                if column not in {"trade_date", "n_distinct_scores", "top3_boundary_tie", "bottom3_boundary_tie"}]
ROUND_FILES = ("ranked_lists.csv", "daily_metrics.csv", "round_report.json")


class RankingResultsError(ValueError):
    """The stage directory or the database state does not allow a faithful load."""


@dataclass(frozen=True)
class RoundData:
    round_number: int
    ranked: pd.DataFrame
    daily: pd.DataFrame
    report: dict[str, Any]
    source_sha256: str


@dataclass(frozen=True)
class StageData:
    stage: str
    summary: dict[str, Any]
    reproducibility: dict[str, Any]
    rounds: tuple[RoundData, ...]
    source_sha256: str


@dataclass(frozen=True)
class LoadResult:
    stage: str
    status: str  # "loaded", "replaced" or "unchanged"
    run_ids: dict[int, int]


def stage_rounds(stage: str, split_config: Path = SPLIT_CONFIG) -> tuple[int, ...]:
    """Rounds that belong to a stage, from the authoritative US-03 schedule."""
    config = json.loads(split_config.read_text(encoding="utf-8"))
    return tuple(int(value) for value in config[f"{stage}_rounds"])


def stage_windows(stage: str, split_config: Path = SPLIT_CONFIG) -> dict[int, tuple[pd.Timestamp, pd.Timestamp]]:
    """Each round's evaluation window: validation dates for development, test dates for lockbox."""
    config = json.loads(split_config.read_text(encoding="utf-8"))
    kind = "validation" if stage == "development" else "test"
    rounds = set(stage_rounds(stage, split_config))
    return {int(entry["round"]): (pd.Timestamp(entry[f"{kind}_start"]), pd.Timestamp(entry[f"{kind}_end"]))
            for entry in config["rounds"] if int(entry["round"]) in rounds}


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise RankingResultsError(f"Missing report file: {path.name}")
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as err:
        raise RankingResultsError(f"{path.name} is not valid JSON: {err}") from None
    if not isinstance(record, dict):
        raise RankingResultsError(f"{path.name} must hold a JSON object.")
    return record


def _digest(parts: list[tuple[str, bytes]]) -> str:
    digest = hashlib.sha256()
    for name, payload in parts:
        digest.update(name.encode("utf-8") + b"\0" + hashlib.sha256(payload).digest())
    return digest.hexdigest()


def _check_version(record: dict[str, Any], name: str) -> None:
    if record.get("report_version") != REPORT_VERSION:
        raise RankingResultsError(
            f"{name} has report_version {record.get('report_version')!r}; this loader reads {REPORT_VERSION!r}.")


def _flags(column: pd.Series):
    """A True/False CSV column as booleans; anything else is an error, never a silent cast."""
    if column.dtype == bool:
        return column.to_numpy()
    mapped = column.astype(str).map({"True": True, "False": False})
    if mapped.isna().any():
        raise RankingResultsError(f"Column {column.name!r} must hold only True/False.")
    return mapped.to_numpy(dtype=bool)


def _number(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"non-finite number {text!r} (missing values are written as empty cells)")
    return value


def _integer(text: str) -> int:
    try:
        return int(text)
    except ValueError:
        value = float(text)
        if not value.is_integer():
            raise
        return int(value)


def _read_text(path: Path, round_number: int) -> pd.DataFrame:
    if not path.is_file():
        raise RankingResultsError(f"Missing report file: round_{round_number}/{path.name}")
    # Every cell as text: Python's float() then reproduces the report's values exactly, which
    # pandas 2's default CSV float parser does not (it can be one unit off in the last place).
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def _convert(frame: pd.DataFrame, where: str, *, ints: list[str], floats: list[str], dates: list[str],
             nullable: set[str]) -> pd.DataFrame:
    empty = [column for column in frame.columns if column not in nullable and (frame[column] == "").any()]
    if empty:
        raise RankingResultsError(f"{where} has empty required values in {empty}.")
    try:
        for column in ints:
            frame[column] = [_integer(text) for text in frame[column]]
        for column in floats:
            frame[column] = [_number(text) if text else math.nan for text in frame[column]]
        for column in dates:
            frame[column] = pd.to_datetime(frame[column].where(frame[column] != ""), format="%Y-%m-%d")
    except ValueError as err:
        raise RankingResultsError(f"{where} has a malformed value: {err}") from None
    return frame


def _read_ranked(path: Path, stage: str, round_number: int) -> pd.DataFrame:
    ranked = _read_text(path, round_number)
    columns = set(ranked.columns)
    missing = [column for column in RANKED_REQUIRED if column not in columns]
    unexpected = sorted(columns - set(RANKED_REQUIRED) - set(RANKED_OPTIONAL))
    if missing or unexpected:
        raise RankingResultsError(
            f"R{round_number} ranked_lists.csv columns differ from the report format: "
            f"missing {missing}, unexpected {unexpected}.")
    present_optional = [column for column in RANKED_OPTIONAL if column in columns]
    if present_optional and len(present_optional) != len(RANKED_OPTIONAL):
        raise RankingResultsError(f"R{round_number} ranked_lists.csv has only {present_optional} of {RANKED_OPTIONAL}.")
    ranked = _convert(ranked, f"R{round_number} ranked_lists.csv", ints=RANKED_INTS, floats=RANKED_FLOATS,
                      dates=["trade_date", *present_optional], nullable=set(RANKED_OPTIONAL))
    if set(ranked["stage"]) != {stage} or set(ranked["round"]) != {round_number}:
        raise RankingResultsError(f"R{round_number} ranked_lists.csv rows belong to another stage or round.")
    if ranked.duplicated(["trade_date", "company_id"]).any():
        raise RankingResultsError(f"R{round_number} ranked_lists.csv repeats a company on a date.")
    for trade_date, group in ranked.groupby("trade_date", sort=True):
        if sorted(group["rank"]) != list(range(1, GROUP_SIZE + 1)):
            raise RankingResultsError(
                f"R{round_number} {trade_date.date()}: ranks must be exactly 1..{GROUP_SIZE} "
                f"({len(group)} rows found).")
    rank = ranked["rank"].to_numpy()
    if not ((_flags(ranked["is_top3"]) == (rank <= TOP_N)).all()
            and (_flags(ranked["is_bottom3"]) == (rank > GROUP_SIZE - TOP_N)).all()):
        raise RankingResultsError(f"R{round_number} ranked_lists.csv top/bottom-3 flags disagree with the ranks.")
    if not ranked["relevance_grade"].between(0, 4).all():
        raise RankingResultsError(f"R{round_number} ranked_lists.csv has grades outside 0..4.")
    if not ranked["score_tie_size"].between(1, GROUP_SIZE).all():
        raise RankingResultsError(f"R{round_number} ranked_lists.csv has score_tie_size outside 1..{GROUP_SIZE}.")
    return ranked.sort_values(["trade_date", "rank"], kind="mergesort").reset_index(drop=True)


def _read_daily(path: Path, stage: str, round_number: int, dates: pd.Series) -> pd.DataFrame:
    daily = _read_text(path, round_number)
    if list(daily.columns) != DAILY_COLUMNS:
        raise RankingResultsError(
            f"R{round_number} daily_metrics.csv columns differ from the report format: {list(daily.columns)}.")
    daily = _convert(daily, f"R{round_number} daily_metrics.csv", ints=DAILY_INTS, floats=DAILY_FLOATS,
                     dates=["trade_date"], nullable=DAILY_NULLABLE)
    if set(daily["stage"]) != {stage} or set(daily["round"]) != {round_number}:
        raise RankingResultsError(f"R{round_number} daily_metrics.csv rows belong to another stage or round.")
    for column in ("top3_boundary_tie", "bottom3_boundary_tie"):
        daily[column] = _flags(daily[column])
    if not daily["n_distinct_scores"].between(1, GROUP_SIZE).all():
        raise RankingResultsError(f"R{round_number} daily_metrics.csv has n_distinct_scores outside 1..{GROUP_SIZE}.")
    if daily["trade_date"].duplicated().any() or set(daily["trade_date"]) != set(dates):
        raise RankingResultsError(f"R{round_number} daily_metrics.csv dates differ from ranked_lists.csv dates.")
    return daily.sort_values("trade_date", kind="mergesort").reset_index(drop=True)


def read_stage(directory: Path, *, allow_lockbox: bool = False, split_config: Path = SPLIT_CONFIG) -> StageData:
    """Validate a report stage directory without touching the database."""
    directory = Path(directory)
    summary = _read_json(directory / "summary.json")
    reproducibility = _read_json(directory / "reproducibility.json")
    _check_version(summary, "summary.json")
    _check_version(reproducibility, "reproducibility.json")
    stage = summary.get("stage")
    if stage not in STAGES or reproducibility.get("stage") != stage:
        raise RankingResultsError(f"summary.json and reproducibility.json disagree on the stage ({stage!r}).")
    if directory.name in STAGES and directory.name != stage:
        raise RankingResultsError(f"Directory {directory.name!r} holds a {stage!r} report.")
    if stage == "lockbox":
        if not allow_lockbox:
            raise RankingResultsError(
                "This is the final lockbox stage. Loading it needs --allow-lockbox, and the project owner's "
                "disclosure approval first: everyone with database access can read the rows.")
        if not reproducibility.get("manifest_sha256"):
            raise RankingResultsError("Lockbox reproducibility.json has no manifest_sha256; it was not written "
                                      "by the approved lockbox report.")

    expected = stage_rounds(stage, split_config)
    found = sorted(int(path.name.split("_", 1)[1]) for path in directory.glob("round_*")
                   if path.is_dir() and path.name.split("_", 1)[1].isdigit())
    if found != sorted(expected):
        raise RankingResultsError(f"The {stage} stage needs rounds {list(expected)}; found {found}.")
    if not isinstance(summary.get("rounds"), list) or not all(isinstance(row, dict) for row in summary["rounds"]):
        raise RankingResultsError("summary.json must hold a list of round objects under 'rounds'.")
    summary_rounds = [row.get("round") for row in summary["rounds"]]
    expected_rows = [str(n) for n in expected] + ([MEAN_ROUND] if stage == "development" else [])
    if sorted(map(str, summary_rounds)) != sorted(expected_rows):
        raise RankingResultsError(f"summary.json rounds {summary_rounds} do not match {expected_rows}.")

    windows = stage_windows(stage, split_config)
    rounds = []
    stage_parts = [("summary.json", (directory / "summary.json").read_bytes()),
                   ("reproducibility.json", (directory / "reproducibility.json").read_bytes())]
    for round_number in expected:
        round_dir = directory / f"round_{round_number}"
        report = _read_json(round_dir / "round_report.json")
        _check_version(report, f"R{round_number} round_report.json")
        if report.get("stage") != stage or report.get("round") != round_number:
            raise RankingResultsError(f"R{round_number} round_report.json belongs to another stage or round.")
        ranked = _read_ranked(round_dir / "ranked_lists.csv", stage, round_number)
        # The stage label alone must not decide where rows go: a mislabelled round could otherwise put
        # lockbox-period rankings into the development stage, which is served without any approval.
        start, end = windows[round_number]
        outside = ranked.loc[~ranked["trade_date"].between(start, end), "trade_date"]
        if len(outside):
            raise RankingResultsError(
                f"R{round_number} has ranking dates outside its {stage} window {start.date()}..{end.date()} "
                f"in config/walk_forward_splits.json (e.g. {outside.iloc[0].date()}).")
        dates = ranked["trade_date"].drop_duplicates()
        daily = _read_daily(round_dir / "daily_metrics.csv", stage, round_number, dates)
        if report.get("n_dates") != len(daily) or report.get("n_observations") != len(ranked):
            raise RankingResultsError(f"R{round_number} round_report.json counts differ from the CSV files.")
        parts = [(f"round_{round_number}/{name}", (round_dir / name).read_bytes()) for name in ROUND_FILES]
        stage_parts += parts
        rounds.append(RoundData(round_number, ranked, daily, report, _digest(parts)))
    return StageData(stage, summary, reproducibility, tuple(rounds), _digest(stage_parts))


def _value(value: Any) -> Any:
    """numpy/pandas scalars to plain Python; NaN/NaT to None."""
    if value is None or value is pd.NaT:
        return None
    if isinstance(value, pd.Timestamp):
        return value.date()
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def _rows(frame: pd.DataFrame, columns: list[str], prefix: tuple = ()) -> list[tuple]:
    return [prefix + tuple(_value(value) for value in row)
            for row in frame[columns].itertuples(index=False, name=None)]


def load(data: StageData, conn, *, replace: bool = False, model_label: str = MODEL_LABEL) -> LoadResult:
    """Write a validated stage in one transaction. Identical files are a no-op."""
    from psycopg.types.json import Jsonb

    with conn.transaction(), conn.cursor() as cur:
        cur.execute("SELECT source_sha256 FROM ranking_evaluation_stages WHERE model_label = %s AND stage = %s "
                    "FOR UPDATE", (model_label, data.stage))
        stage_row = cur.fetchone()
        cur.execute("SELECT walk_forward_round, run_id, source_sha256 FROM model_runs "
                    "WHERE model_label = %s AND stage = %s", (model_label, data.stage))
        existing = {row[0]: (row[1], row[2]) for row in cur.fetchall()}
        loaded = {r.round_number: r.source_sha256 for r in data.rounds}
        if stage_row and stage_row[0] == data.source_sha256 and \
                {n: sha for n, (_, sha) in existing.items()} == loaded:
            return LoadResult(data.stage, "unchanged", {n: run_id for n, (run_id, _) in existing.items()})
        if stage_row or existing:
            if not replace:
                raise RankingResultsError(
                    f"The {data.stage} stage is already loaded from different report files. "
                    "Rerun with --replace to delete it and load these files instead.")
            cur.execute("DELETE FROM model_runs WHERE model_label = %s AND stage = %s", (model_label, data.stage))
            cur.execute("DELETE FROM ranking_evaluation_stages WHERE model_label = %s AND stage = %s",
                        (model_label, data.stage))

        company_ids = sorted({cid for r in data.rounds for cid in r.ranked["company_id"]})
        cur.execute("SELECT company_id FROM companies WHERE company_id = ANY(%s)", (company_ids,))
        missing = sorted(set(company_ids) - {row[0] for row in cur.fetchall()})
        if missing:
            raise RankingResultsError(f"These company_id values are not in companies: {missing}. "
                                      "Load the company master first; nothing was written.")

        cur.execute("INSERT INTO ranking_evaluation_stages (model_label, stage, report_version, source_sha256, "
                    "summary, reproducibility) VALUES (%s, %s, %s, %s, %s, %s)",
                    (model_label, data.stage, REPORT_VERSION, data.source_sha256, Jsonb(data.summary),
                     Jsonb(data.reproducibility)))
        run_ids = {}
        for r in data.rounds:
            config = {"model": "lambdamart", "report_version": REPORT_VERSION, "stage": data.stage,
                      "round": r.round_number, "model_iterations": r.report.get("model_iterations"),
                      "ranked_list_has_target_dates": RANKED_OPTIONAL[0] in r.ranked.columns}
            cur.execute("INSERT INTO model_runs (model_label, config, metrics, stage, walk_forward_round, "
                        "source_sha256) VALUES (%s, %s, %s, %s, %s, %s) RETURNING run_id",
                        (model_label, Jsonb(config), Jsonb(r.report), data.stage, r.round_number, r.source_sha256))
            run_id = cur.fetchone()[0]
            run_ids[r.round_number] = run_id
            ranked = r.ranked
            for column in RANKED_OPTIONAL:
                if column not in ranked.columns:
                    ranked = ranked.assign(**{column: pd.NaT})
            cur.executemany("INSERT INTO predictions (run_id, company_id, trade_date, score, rank) "
                            "VALUES (%s, %s, %s, %s, %s)",
                            _rows(ranked, ["company_id", "trade_date", "predicted_score", "rank"], (run_id,)))
            cur.executemany(
                "INSERT INTO prediction_outcomes (run_id, company_id, trade_date, instrument, relevance_grade, "
                "risk_adjusted_return, forward_return_5d, target_entry_date, target_exit_date, score_tie_size) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                _rows(ranked, ["company_id", "trade_date", "instrument", "relevance_grade", "risk_adjusted_return",
                               "forward_return_5d", *RANKED_OPTIONAL, "score_tie_size"], (run_id,)))
            placeholders = ", ".join(["%s"] * (len(DAILY_METRIC_COLUMNS) + 1))
            cur.executemany(f"INSERT INTO ranking_daily_metrics (run_id, {', '.join(DAILY_METRIC_COLUMNS)}) "
                            f"VALUES ({placeholders})", _rows(r.daily, DAILY_METRIC_COLUMNS, (run_id,)))
    return LoadResult(data.stage, "replaced" if (stage_row or existing) else "loaded", run_ids)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stage_dir", type=Path, help="A ranking_report stage directory (development or lockbox)")
    parser.add_argument("--dsn", help="PostgreSQL connection string (default: PG_DSN from .env)")
    parser.add_argument("--replace", action="store_true", help="Replace a stage already loaded from other files")
    parser.add_argument("--allow-lockbox", action="store_true",
                        help="Allow the final lockbox stage (needs the project owner's disclosure approval)")
    args = parser.parse_args()
    try:
        data = read_stage(args.stage_dir, allow_lockbox=args.allow_lockbox)

        import psycopg

        from egx_mi.config import pg_dsn

        with psycopg.connect(args.dsn or pg_dsn()) as conn:
            result = load(data, conn, replace=args.replace)
    except RankingResultsError as err:
        parser.exit(2, f"{parser.prog}: error: {err}\n")
    print(json.dumps({"stage": result.stage, "status": result.status, "run_ids": result.run_ids}, indent=2))


if __name__ == "__main__":
    main()
