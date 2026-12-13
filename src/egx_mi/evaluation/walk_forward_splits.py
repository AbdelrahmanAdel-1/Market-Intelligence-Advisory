"""Create and validate the approved US-03 walk-forward ranking splits.

Run from the repository root with ``python -m egx_mi.evaluation.walk_forward_splits``.
Target maturity dates follow US-01's per-ticker trading-session shifts: entry
at t+1 and exit/availability at the close of t+6.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from egx_mi.config import ROOT

LOGGER = logging.getLogger("egx_mi.walk_forward_splits")
RANKING_DIR = ROOT / "data" / "processed" / "ranking"
OUTPUT_DIR = RANKING_DIR / "splits"
CONFIG_PATH = ROOT / "config" / "walk_forward_splits.json"
CALENDAR_FILES = (
    ROOT / "data/raw/quant/stock_prices/by_period/Pre_Feb_2022_2021-08-01_to_2022-01-31/daily_stock_prices.csv",
    ROOT / "data/raw/quant/stock_prices/by_period/Post_Feb_2022_2022-02-01_to_2022-07-31/daily_stock_prices.csv",
)
ID_COLUMNS = {"company_id", "instrument", "trade_date"}
TARGET_COLUMNS = {
    "daily_adjusted_return", "volatility_20d", "volatility_floor_p20",
    "adjusted_volatility", "forward_return_5d", "risk_adjusted_return",
    "relevance_grade",
}


def _date(value: Any) -> pd.Timestamp:
    result = pd.Timestamp(value).normalize()
    if pd.isna(result):
        raise ValueError(f"Invalid date value: {value!r}")
    return result


def load_trading_calendar(
    calendar_files: tuple[Path, ...] = CALENDAR_FILES,
    expected_tickers: set[str] | None = None,
) -> list[pd.Timestamp]:
    """Read the actual POC price-date calendar, checking ticker consistency."""
    frames = []
    for path in calendar_files:
        if not path.exists():
            raise FileNotFoundError(f"Required POC price calendar missing: {path}")
        frames.append(pd.read_csv(path, usecols=["date", "ticker"]))
    prices = pd.concat(frames, ignore_index=True)
    prices["ticker"] = prices["ticker"].astype(str).str.strip().str.upper()
    prices["date"] = pd.to_datetime(prices["date"], errors="raise").dt.normalize()
    if expected_tickers is not None:
        prices = prices.loc[prices["ticker"].isin(expected_tickers)].copy()
        actual = set(prices["ticker"].unique())
        if actual != expected_tickers:
            raise ValueError(
                f"Price calendar ticker mismatch; missing={sorted(expected_tickers - actual)}, "
                f"unexpected={sorted(actual - expected_tickers)}"
            )
    if prices.duplicated(["ticker", "date"]).any():
        raise ValueError("Duplicate ticker/date rows in source POC price calendar.")
    dates_by_ticker = prices.groupby("ticker")["date"].apply(set)
    if not dates_by_ticker.empty:
        reference = dates_by_ticker.iloc[0]
        inconsistent = [ticker for ticker, dates in dates_by_ticker.items() if dates != reference]
        if inconsistent:
            raise ValueError(f"POC tickers have different trading calendars: {inconsistent}")
    return sorted(prices["date"].drop_duplicates().tolist())


def load_us01_price_calendar(expected_tickers: set[str]) -> dict[str, list[pd.Timestamp]]:
    """Load US-01's adjusted-close session dates and cross-check raw prices."""
    from egx_mi.db import read_sql

    tickers = sorted(expected_tickers)
    prices = read_sql(
        """
        SELECT ticker, trade_date, adjusted_close
        FROM poc_stock_prices_daily
        WHERE ticker = ANY(%s)
          AND trade_date BETWEEN %s AND %s
        ORDER BY ticker, trade_date
        """,
        (tickers, "2021-08-01", "2022-07-31"),
    )
    if prices.empty:
        raise ValueError("No US-01 POC adjusted-close rows were returned from PostgreSQL.")
    prices["ticker"] = prices["ticker"].astype(str).str.strip().str.upper()
    prices["trade_date"] = pd.to_datetime(prices["trade_date"], errors="raise").dt.normalize()
    prices["adjusted_close"] = pd.to_numeric(prices["adjusted_close"], errors="raise")
    actual_tickers = set(prices["ticker"].unique())
    if actual_tickers != expected_tickers:
        raise ValueError(
            f"US-01 adjusted-close ticker mismatch; missing={sorted(expected_tickers - actual_tickers)}, "
            f"unexpected={sorted(actual_tickers - expected_tickers)}"
        )
    if prices["adjusted_close"].isna().any() or prices["adjusted_close"].le(0).any():
        raise ValueError("US-01 adjusted-close calendar contains missing or non-positive prices.")
    if prices.duplicated(["ticker", "trade_date"]).any():
        raise ValueError("Duplicate ticker/date rows in US-01 adjusted-close table.")
    dates_by_ticker = prices.groupby("ticker")["trade_date"].apply(set)
    reference = dates_by_ticker.iloc[0]
    inconsistent = [ticker for ticker, dates in dates_by_ticker.items() if dates != reference]
    if inconsistent:
        raise ValueError(f"US-01 tickers have different adjusted-close calendars: {inconsistent}")
    database_dates = {
        ticker: sorted(set(group["trade_date"]))
        for ticker, group in prices.groupby("ticker", sort=True)
    }
    raw_dates = load_trading_calendar(expected_tickers=expected_tickers)
    raw_date_set = set(raw_dates)
    if any(set(dates) != raw_date_set for dates in database_dates.values()):
        raise ValueError(
            "US-01 adjusted-close dates differ from local POC raw-price dates: "
            "at least one per-ticker calendar does not match the verified raw calendar"
        )
    return database_dates


def derive_target_dates(
    dataset: pd.DataFrame,
    trading_dates: list[pd.Timestamp] | dict[str, list[pd.Timestamp]],
) -> pd.DataFrame:
    """Attach US-01 t+1/t+6 dates using each instrument's actual sessions."""
    signals = pd.to_datetime(dataset["trade_date"], errors="raise").dt.normalize()
    result = dataset.copy()
    result["_signal_date"] = signals
    result["_entry_date"] = pd.NaT
    result["_target_exit_date"] = pd.NaT
    calendars = trading_dates if isinstance(trading_dates, dict) else None
    for instrument, indices in result.groupby("instrument", sort=False).groups.items():
        if calendars is not None and instrument not in calendars:
            raise ValueError(f"No actual adjusted-close calendar for instrument {instrument}.")
        sessions = calendars[instrument] if calendars is not None else trading_dates
        sessions = sorted(_date(value) for value in sessions)
        position = {day: index for index, day in enumerate(sessions)}
        group_signals = signals.loc[indices]
        absent = sorted(set(group_signals) - set(position))
        if absent:
            raise ValueError(f"{instrument} signal dates absent from price calendar: {absent[:5]}")
        indexes = group_signals.map(position)
        if ((indexes + 6) >= len(sessions)).any():
            bad = sorted(group_signals.loc[(indexes + 6) >= len(sessions)].unique())
            raise ValueError(f"{instrument} has no actual t+6 target exit session: {bad[:5]}")
        result.loc[indices, "_entry_date"] = indexes.map(lambda i: sessions[int(i) + 1]).to_numpy()
        result.loc[indices, "_target_exit_date"] = indexes.map(lambda i: sessions[int(i) + 6]).to_numpy()
    return result


def _calendar_union(trading_dates: list[pd.Timestamp] | dict[str, list[pd.Timestamp]]) -> list[pd.Timestamp]:
    if isinstance(trading_dates, dict):
        return sorted({_date(day) for dates in trading_dates.values() for day in dates})
    return sorted({_date(day) for day in trading_dates})


def _segment_rows(
    enriched: pd.DataFrame,
    segment: str,
    round_config: dict[str, Any],
    validation_maturity_cutoff: pd.Timestamp,
) -> tuple[pd.DataFrame, dict[str, int]]:
    signal = enriched["_signal_date"]
    if segment == "train":
        cutoff = _date(round_config["training_cutoff"])
        candidate = enriched.loc[signal <= cutoff]
        mature = candidate.groupby("_signal_date")["_target_exit_date"].transform(lambda dates: dates.le(cutoff).all())
        keep = mature
        reasons = {"target_exit_after_training_cutoff": int((~keep).sum())}
    elif segment == "validation":
        start, end = _date(round_config["validation_start"]), _date(round_config["validation_end"])
        candidate = enriched.loc[signal.between(start, end)]
        # Validation outcomes are compared only after all development labels
        # mature and before the first lockbox period opens.
        mature = candidate.groupby("_signal_date")["_target_exit_date"].transform(lambda dates: dates.lt(validation_maturity_cutoff).all())
        keep = mature
        reasons = {"target_exit_not_available_before_lockbox_freeze": int((~keep).sum())}
    elif segment == "test":
        start, end = _date(round_config["test_start"]), _date(round_config["test_end"])
        candidate = enriched.loc[signal.between(start, end)]
        if candidate["risk_adjusted_return"].isna().any() or candidate["relevance_grade"].isna().any():
            raise ValueError(f"Round {round_config['round']} lockbox test has missing labels.")
        keep = pd.Series(True, index=candidate.index)
        reasons = {}
    else:
        raise ValueError(f"Unknown segment: {segment}")
    return candidate.loc[keep].copy(), reasons


def _ordered_output(rows: pd.DataFrame, original_columns: list[str]) -> pd.DataFrame:
    return (
        rows.sort_values(["_signal_date", "instrument"], kind="mergesort")
        .loc[:, original_columns]
        .reset_index(drop=True)
    )


def _segment_stats(
    rows: pd.DataFrame,
    round_config: dict[str, Any],
    segment: str,
    purge_reasons: dict[str, int],
) -> dict[str, Any]:
    if segment == "train":
        start, end = "2021-08-01", round_config["training_cutoff"]
    elif segment == "validation":
        start, end = round_config["validation_start"], round_config["validation_end"]
    else:
        start, end = round_config["test_start"], round_config["test_end"]
    signal_dates = sorted(rows["_signal_date"].unique())
    groups = rows.groupby("_signal_date", sort=True).size()
    exits = rows["_target_exit_date"]
    return {
        "round": int(round_config["round"]),
        "round_type": round_config["round_type"],
        "segment": segment,
        "start_date": start,
        "end_date": end,
        "actual_first_trading_date": signal_dates[0].date().isoformat() if signal_dates else None,
        "actual_last_trading_date": signal_dates[-1].date().isoformat() if signal_dates else None,
        "trading_date_count": int(len(signal_dates)),
        "observation_count": int(len(rows)),
        "company_count": int(rows["company_id"].nunique()),
        "ranking_group_count": int(len(groups)),
        "min_group_size": int(groups.min()) if len(groups) else 0,
        "max_group_size": int(groups.max()) if len(groups) else 0,
        "group_size_distribution": {str(int(k)): int(v) for k, v in groups.value_counts().sort_index().items()},
        "purged_observation_count": int(sum(purge_reasons.values())),
        "purged_by_reason": {key: value for key, value in purge_reasons.items() if value},
        "purge_reason": "; ".join(f"{reason}={count}" for reason, count in purge_reasons.items() if count) or "none",
        "earliest_target_exit_date": exits.min().date().isoformat() if len(exits) else None,
        "latest_target_exit_date": exits.max().date().isoformat() if len(exits) else None,
        "status": "reserved_lockbox_overlap" if not len(rows) and any("lockbox_test_period_reserved" in reason for reason in purge_reasons) else "passed" if len(rows) else "failed_empty_segment",
    }


def generate_splits(
    dataset: pd.DataFrame,
    feature_columns: list[str],
    trading_dates: list[pd.Timestamp] | dict[str, list[pd.Timestamp]],
    config: dict[str, Any],
    output_dir: Path | None = None,
    calendar_validation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate Option B: four development rounds and two lockbox tests."""
    output_dir = output_dir or OUTPUT_DIR
    rounds = config["rounds"]
    if [int(rc["round"]) for rc in rounds] != [1, 2, 3, 4, 5, 6]:
        raise ValueError("Option B requires approved rounds 1 through 6 in chronological order.")
    expected_segments = {"development": ["train", "validation"], "lockbox": ["train", "test"]}
    for rc in rounds:
        if rc.get("segments") != expected_segments.get(rc["round_type"]):
            raise ValueError(f"Round {rc['round']} has invalid Option B segment roles.")
    if config.get("development_rounds") != [1, 2, 3, 4] or config.get("lockbox_rounds") != [5, 6]:
        raise ValueError("Option B development/lockbox round designation is invalid.")
    legacy_mappings = []
    for mapping in config["legacy_overlap_resolution"]:
        current = rounds[int(mapping["option_b_validation_round"]) - 1]
        matched = (
            current.get("round_type") == "development"
            and current.get("validation_start") == mapping["former_test_start"]
            and current.get("validation_end") == mapping["former_test_end"]
        )
        legacy_mappings.append({**mapping, "mapped_to_validation_only": matched})
        if not matched:
            raise ValueError(f"Former round {mapping['former_test_round']} test dates do not map to the approved Option B validation period.")
    freeze_policy = config.get("freeze_before_lockbox_access", {})
    if not freeze_policy.get("required") or freeze_policy.get("selection_source_rounds") != [1, 2, 3, 4]:
        raise ValueError("Lockbox freeze policy must restrict model selection to rounds 1-4.")
    required_freeze_scope = {
        "feature_selection", "hyperparameters", "objective", "relevance_label_settings",
        "preprocessing", "early_stopping", "model_selection_criteria", "training_procedure",
    }
    if not required_freeze_scope.issubset(set(freeze_policy.get("frozen_decision_scope", []))):
        raise ValueError("Lockbox freeze policy omits required model decisions.")

    original_columns = list(dataset.columns)
    required = ID_COLUMNS | TARGET_COLUMNS | set(feature_columns)
    missing = sorted(required - set(original_columns))
    if missing:
        raise ValueError(f"Ranking dataset is missing required columns: {missing}")
    if not feature_columns or len(set(feature_columns)) != len(feature_columns):
        raise ValueError("Feature list is empty or contains duplicates.")
    forbidden = set(feature_columns) & (ID_COLUMNS | TARGET_COLUMNS | {"LABEL0"})
    if forbidden:
        raise ValueError(f"Non-feature columns appear in feature whitelist: {sorted(forbidden)}")
    if dataset[["company_id", "instrument", "trade_date"]].isna().any().any():
        raise ValueError("Missing company, instrument, or trade date in ranking dataset.")
    if dataset[["risk_adjusted_return", "relevance_grade", "forward_return_5d"]].isna().any().any():
        raise ValueError("Source ranking rows contain missing target or relevance labels.")
    numeric_targets = dataset[["risk_adjusted_return", "forward_return_5d"]].apply(pd.to_numeric, errors="raise")
    if not np.isfinite(numeric_targets.to_numpy(dtype="float64")).all():
        raise ValueError("Source target labels contain non-finite values.")
    if dataset.duplicated(["company_id", "trade_date"]).any() or dataset.duplicated(["instrument", "trade_date"]).any():
        raise ValueError("Duplicate company/date observations in ranking dataset.")

    dataset = dataset.copy()
    enriched = derive_target_dates(dataset, trading_dates)
    source_groups = enriched.groupby("_signal_date").size()
    if (source_groups != 15).any():
        raise ValueError(f"US-02 eligibility requires complete 15-company daily groups; found {source_groups[source_groups != 15].to_dict()}")
    if enriched.groupby("_signal_date")["_target_exit_date"].nunique().gt(1).any():
        raise ValueError("A daily ranking group maps to multiple target exit dates; group-level maturity cannot be guaranteed.")
    if calendar_validation is not None and not calendar_validation.get("passed", False):
        raise ValueError("Actual POC price calendar and Alpha158EGX feature dates do not match.")

    calendar_union = _calendar_union(trading_dates)
    calendar_end = max(calendar_union)
    validation_cutoff = _date(config["development_validation_maturity_cutoff"])
    lockbox_test_ranges = [
        (_date(rc["test_start"]), _date(rc["test_end"]))
        for rc in rounds if rc["round_type"] == "lockbox"
    ]

    checks: dict[str, dict[str, Any]] = {
        "source_duplicates": {"passed": True, "company_date_duplicates": 0, "instrument_date_duplicates": 0},
        "source_target_completeness": {"passed": True, "missing_target_grade_or_forward_return_rows": 0},
        "source_group_integrity": {"passed": True, "required_group_size": 15, "actual_group_sizes": sorted(map(int, source_groups.unique()))},
        "feature_whitelist": {"passed": True, "feature_count": len(feature_columns), "target_labels_and_ids_excluded": True},
        "target_date_derivation": {"passed": True, "method": "per-instrument adjusted-close calendar, entry=t+1, exit=t+6", "calendar_date_count": len(calendar_union)},
        "no_random_splitting": {"passed": True, "method": "approved signal-date boundaries and actual target exits"},
    }
    if calendar_validation is not None:
        checks["price_feature_calendar_match"] = dict(calendar_validation)
    summary_rows: list[dict[str, Any]] = []
    round_reports: list[dict[str, Any]] = []
    train_keysets: list[set[tuple[str, str]]] = []
    all_train_validation_keys: set[tuple[str, str]] = set()
    lockbox_test_keys: set[tuple[str, str]] = set()
    source_keys = set(zip(dataset["company_id"].astype(str), enriched["_signal_date"].dt.strftime("%Y-%m-%d")))
    round_outputs: dict[int, dict[str, pd.DataFrame]] = {}
    pending_segment_outputs: dict[Path, pd.DataFrame] = {}

    for rc in rounds:
        round_number = int(rc["round"])
        round_dir = output_dir / f"round_{round_number}"
        segment_frames: dict[str, pd.DataFrame] = {}
        segment_reports = []
        for segment in rc["segments"]:
            if segment == "train":
                selected, purge_reasons = _segment_rows(enriched, "train", rc, validation_cutoff)
            elif segment == "validation":
                selected, purge_reasons = _segment_rows(enriched, "validation", rc, validation_cutoff)
            else:
                selected, purge_reasons = _segment_rows(enriched, "test", rc, validation_cutoff)
            selected = selected.sort_values(["_signal_date", "instrument"], kind="mergesort")
            if selected.empty:
                raise ValueError(f"Round {round_number} {segment} is unexpectedly empty.")
            if selected.duplicated(["company_id", "_signal_date"]).any():
                raise ValueError(f"Round {round_number} {segment} contains duplicate observations.")
            group_sizes = selected.groupby("_signal_date").size()
            if (group_sizes != 15).any():
                raise ValueError(f"Round {round_number} {segment} contains incomplete daily groups.")
            if segment == "train" and (selected["_target_exit_date"] > _date(rc["training_cutoff"])).any():
                raise ValueError(f"Round {round_number} training contains an immature target.")
            if segment == "validation":
                if not selected["_signal_date"].between(_date(rc["validation_start"]), _date(rc["validation_end"])).all():
                    raise ValueError(f"Round {round_number} validation escapes approved dates.")
                if (selected["_target_exit_date"] >= validation_cutoff).any():
                    raise ValueError(f"Round {round_number} validation labels are immature at model freeze.")
                if (selected["_signal_date"].between(*lockbox_test_ranges[0])).any() or (selected["_signal_date"].between(*lockbox_test_ranges[1])).any():
                    raise ValueError("Lockbox test observations appear in development validation.")
            if segment == "test":
                if not selected["_signal_date"].between(_date(rc["test_start"]), _date(rc["test_end"])).all():
                    raise ValueError(f"Round {round_number} test escapes approved dates.")
                if selected["_target_exit_date"].isna().any() or (selected["_target_exit_date"] > calendar_end).any():
                    raise ValueError(f"Round {round_number} test contains an incomplete future target.")

            keys = set(zip(selected["company_id"].astype(str), selected["_signal_date"].dt.strftime("%Y-%m-%d")))
            if not keys.issubset(source_keys):
                raise ValueError(f"Round {round_number} {segment} contains rows absent from US-02 source.")
            frame = _ordered_output(selected, original_columns)
            emitted = frame
            if list(emitted.columns) != original_columns or len(emitted) != len(selected):
                raise ValueError(f"Round {round_number} {segment} output does not reconcile to selected rows.")
            emitted_dates = pd.to_datetime(emitted["trade_date"], errors="raise").dt.normalize()
            if segment == "train":
                date_start, date_end = _date("2021-08-01"), _date(rc["training_cutoff"])
            elif segment == "validation":
                date_start, date_end = _date(rc["validation_start"]), _date(rc["validation_end"])
            else:
                date_start, date_end = _date(rc["test_start"]), _date(rc["test_end"])
            if not emitted_dates.between(date_start, date_end).all():
                raise ValueError(f"Round {round_number} {segment} output escapes approved date boundaries.")
            emitted_group_sizes = emitted.groupby(emitted_dates, sort=True).size()
            if not len(emitted_group_sizes) or not emitted_group_sizes.eq(15).all():
                raise ValueError(f"Round {round_number} {segment} output contains incomplete daily groups.")
            if emitted.duplicated(["company_id", "trade_date"]).any() or emitted.duplicated(["instrument", "trade_date"]).any():
                raise ValueError(f"Round {round_number} {segment} output contains duplicate observations.")
            emitted_keys = set(zip(emitted["company_id"].astype(str), emitted_dates.dt.strftime("%Y-%m-%d")))
            if not emitted_keys.issubset(source_keys):
                raise ValueError(f"Round {round_number} {segment} output failed source membership audit.")
            ordered_pairs = list(zip(emitted_dates.dt.strftime("%Y-%m-%d"), emitted["instrument"].astype(str)))
            if ordered_pairs != sorted(ordered_pairs):
                raise ValueError(f"Round {round_number} {segment} output is not chronologically sorted.")
            pending_segment_outputs[round_dir / f"{segment}.csv"] = frame
            segment_frames[segment] = selected
            stats = _segment_stats(selected, rc, segment, purge_reasons)
            summary_rows.append(stats)
            segment_reports.append({
                **stats,
                "actual_signal_dates": [day.date().isoformat() for day in sorted(selected["_signal_date"].unique())],
            })

        train = segment_frames["train"]
        train_keyset = set(zip(train["company_id"].astype(str), train["_signal_date"].dt.strftime("%Y-%m-%d")))
        train_keysets.append(train_keyset)
        all_train_validation_keys.update(train_keyset)
        if "validation" in segment_frames:
            validation = segment_frames["validation"]
            validation_keys = set(zip(validation["company_id"].astype(str), validation["_signal_date"].dt.strftime("%Y-%m-%d")))
            all_train_validation_keys.update(validation_keys)
            if train["_signal_date"].isin(validation["_signal_date"]).any():
                raise ValueError(f"Round {round_number} splits a daily group across train and validation.")
        if "test" in segment_frames:
            test = segment_frames["test"]
            test_keys = set(zip(test["company_id"].astype(str), test["_signal_date"].dt.strftime("%Y-%m-%d")))
            lockbox_test_keys.update(test_keys)
            if train["_signal_date"].isin(test["_signal_date"]).any():
                raise ValueError(f"Round {round_number} splits a daily group across train and test.")
        round_outputs[round_number] = segment_frames
        round_reports.append({
            "round": round_number,
            "round_type": rc["round_type"],
            "training_cutoff": rc["training_cutoff"],
            "segment_roles": list(rc["segments"]),
            "validation_start": rc.get("validation_start"),
            "validation_end": rc.get("validation_end"),
            "test_start": rc.get("test_start"),
            "test_end": rc.get("test_end"),
            "segments": segment_reports,
            "lockbox_results_used_for_model_selection": "not_performed_by_split_generator; prohibited_by_downstream_policy" if rc["round_type"] == "lockbox" else None,
        })

    expanding = all(train_keysets[i].issubset(train_keysets[i + 1]) for i in range(len(train_keysets) - 1))
    if not expanding:
        raise ValueError("Training windows do not expand monotonically.")
    lockbox_isolated = not bool(lockbox_test_keys & all_train_validation_keys)
    if not lockbox_isolated:
        raise ValueError("Lockbox test observations appear in a training or validation dataset.")

    r5_start, r5_end = lockbox_test_ranges[0]
    r6_train = round_outputs[6]["train"]
    r6_r5_test_overlap = r6_train["_signal_date"].between(r5_start, r5_end)
    if r6_r5_test_overlap.any():
        raise ValueError("Round 6 training contains round 5 lockbox test-period observations.")
    if (r6_train["_target_exit_date"] > _date(rounds[5]["training_cutoff"])).any():
        raise ValueError("Round 6 training contains labels not matured by 2022-05-23.")

    r5_test_dates = set(round_outputs[5]["test"]["_signal_date"])
    r6_test_dates = set(round_outputs[6]["test"]["_signal_date"])
    tests_separate = not bool(r5_test_dates & r6_test_dates) and max(r5_test_dates) < min(r6_test_dates)
    if not tests_separate:
        raise ValueError("Round 5 and round 6 lockbox testing periods overlap or are out of order.")

    freeze_deadline = _date(freeze_policy["freeze_deadline"])
    freeze_before_access = freeze_deadline < _date(rounds[4]["test_start"])
    same_config_policy = bool(freeze_policy.get("same_configuration_and_training_procedure_for_lockbox_rounds"))
    if not freeze_before_access or not same_config_policy:
        raise ValueError("Lockbox freeze policy must precede both tests and require the same configuration.")

    checks.update({
        "option_b_segment_structure": {"passed": True, "round_1_to_4": "train+validation", "round_5_to_6": "train+test", "segment_csv_count": 12},
        "legacy_test_validation_remapping": {"passed": all(mapping["mapped_to_validation_only"] for mapping in legacy_mappings), "mappings": legacy_mappings},
        "lockbox_rounds_have_no_validation": {"passed": all("validation" not in rc["segments"] for rc in rounds if rc["round_type"] == "lockbox")},
        "training_target_maturity": {"passed": True, "rule": "per-company target_exit_date <= training_cutoff in every train CSV"},
        "development_validation_maturity": {"passed": True, "rule": f"all validation targets mature strictly before model freeze cutoff {validation_cutoff.date().isoformat()}"},
        "lockbox_test_target_completeness": {"passed": True, "rule": "each test label is present in US-02 and each per-company t+6 exit exists in the adjusted-close calendar"},
        "group_integrity": {"passed": True, "rule": "all emitted dates contain exactly 15 companies; whole groups are filtered"},
        "chronological_order": {"passed": True, "rule": "signal date ascending, instrument ascending within date"},
        "expanding_training_windows": {"passed": expanding},
        "lockbox_test_isolation": {"passed": lockbox_isolated, "test_rows_excluded_from_all_train_and_validation": True, "round_6_train_excludes_round_5_test_period": not bool(r6_r5_test_overlap.any()), "round_6_target_exits_on_or_before_cutoff": True},
        "lockbox_test_labels_excluded_from_training": {"passed": not bool(lockbox_test_keys & set().union(*train_keysets)), "no_test_observation_key_is_fit_data": True},
        "lockbox_test_periods_separate": {"passed": tests_separate},
        "freeze_policy_declared": {"passed": freeze_before_access and same_config_policy, "freeze_deadline": freeze_deadline.date().isoformat(), "before_first_lockbox_test": freeze_before_access, "same_configuration_for_rounds_5_and_6_required": same_config_policy, "frozen_decision_scope": sorted(required_freeze_scope), "configuration_hash_attestation": "required from downstream training workflow before test access; not generated by split code"},
    })
    if not all(check.get("passed", False) for check in checks.values()):
        raise ValueError("One or more critical Option B checks failed.")

    # Verify the projected exact segment-file set before making any output changes.
    expected_segment_paths = {
        output_dir / f"round_{rc['round']}" / f"{segment}.csv"
        for rc in rounds for segment in rc["segments"]
    }
    if set(pending_segment_outputs) != expected_segment_paths:
        raise ValueError(
            "Pending segment outputs do not match the expected split segment paths."
        )
    obsolete_segment_paths = {
        output_dir / f"round_{rc['round']}" / f"{segment}.csv"
        for rc in rounds for segment in ({"train", "validation", "test"} - set(rc["segments"]))
    }
    existing_segment_paths = set(output_dir.glob("round_*/*.csv"))
    projected_segment_paths = (existing_segment_paths - obsolete_segment_paths) | expected_segment_paths
    if projected_segment_paths != expected_segment_paths:
        raise ValueError("Generated split segment CSV structure does not match Option B's exact 12 files.")
    checks["exact_output_structure"] = {"passed": True, "segment_csv_count": len(expected_segment_paths), "expected_segment_csv_count": 12}

    summary = pd.DataFrame(summary_rows)
    period_counts = {}
    for rc in rounds:
        for segment in rc["segments"]:
            if segment == "train":
                continue
            start, end = _date(rc[f"{segment}_start"]), _date(rc[f"{segment}_end"])
            actual = [day for day in calendar_union if start <= day <= end]
            period_counts[f"round_{rc['round']}_{segment}"] = {
                "start_date": start.date().isoformat(), "end_date": end.date().isoformat(),
                "trading_date_count": len(actual), "trading_dates": [day.date().isoformat() for day in actual],
                "expected_approximate_count": int(config["approximate_sessions_per_validation_or_test_block"]),
                "matches_approximate_count": len(actual) == int(config["approximate_sessions_per_validation_or_test_block"]),
            }
    warnings = [
        f"{key} contains {value['trading_date_count']} sessions; approximately {value['expected_approximate_count']} were expected. Approved boundaries were preserved."
        for key, value in period_counts.items() if not value["matches_approximate_count"]
    ]
    former_r4_window = config["former_round_4_test_window"]
    former_round4_test_window = enriched["_signal_date"].between(_date(former_r4_window["start"]), _date(former_r4_window["end"]))
    former_r4_in_r6 = enriched.loc[former_round4_test_window].copy()
    former_r4_in_r6["_mature_by_r6_cutoff"] = former_r4_in_r6["_target_exit_date"] <= _date(rounds[5]["training_cutoff"])
    r6_training_keys = set(zip(r6_train["company_id"].astype(str), r6_train["_signal_date"].dt.strftime("%Y-%m-%d")))
    former_r4_keys = set(zip(former_r4_in_r6.loc[former_r4_in_r6["_mature_by_r6_cutoff"], "company_id"].astype(str), former_r4_in_r6.loc[former_r4_in_r6["_mature_by_r6_cutoff"], "_signal_date"].dt.strftime("%Y-%m-%d")))
    former_r4_reuse = len(former_r4_keys & r6_training_keys)

    effective_config = dict(config)
    effective_config["implementation_conventions"] = {
        "training_maturity": "per-company target_exit_date <= training_cutoff; an entire daily group is purged if any member is immature",
        "development_validation_maturity": f"target exits must be strictly before {validation_cutoff.date().isoformat()}, the pre-lockbox freeze boundary; all four approved validation rounds mature by then",
        "target_calendar": "per-company positive adjusted_close dates from public.poc_stock_prices_daily, matched exactly against raw POC dates and Alpha158EGX feature dates",
        "target_entry": "first later trading session (t+1)",
        "target_exit_and_availability": "sixth later trading session (t+6), matching US-01",
        "purging": "actual target exit dates only; no calendar arithmetic or row-count deletion; groups remain intact",
        "grouping": "one intact 15-company group per signal date; rows sorted by date then instrument",
        "model_features": "ranking_features.txt is authoritative; identifiers, target columns, relevance_grade, and LABEL0 excluded",
        "option_b_segment_roles": "rounds 1-4 train+validation only; rounds 5-6 train+test only",
    }
    report = {
        "execution_status": "passed_with_warnings" if warnings else "passed",
        "methodology": "expanding chronological walk-forward",
        "strategy": "Option B",
        "source_dataset_path": "data/processed/ranking/ranking_dataset.csv",
        "source_dataset_row_count": int(len(dataset)),
        "company_count": int(dataset["company_id"].nunique()),
        "unique_ranking_dates": int(len(source_groups)),
        "source_group_size_distribution": {str(int(k)): int(v) for k, v in source_groups.value_counts().sort_index().items()},
        "feature_count": len(feature_columns),
        "feature_list_path": "data/processed/ranking/ranking_features.txt",
        "approved_schedule": config,
        "actual_trading_dates_by_active_segment": period_counts,
        "rounds": round_reports,
        "summary_row_count": int(len(summary)),
        "summary_observation_count_by_segment": {f"round_{row['round']}_{row['segment']}": int(row["observation_count"]) for row in summary_rows},
        "purging": {
            "training_rule": "target_exit_date <= training_cutoff; purge a whole date group when any member fails",
            "validation_rule": f"development validation target_exit_date < {validation_cutoff.date().isoformat()}, before the model freeze and either lockbox test",
            "counts_by_reason": {
                "target_exit_after_training_cutoff": int(sum(row["purged_observation_count"] for row in summary_rows if row["segment"] == "train")),
                "target_exit_not_available_before_lockbox_freeze": int(sum(row["purged_observation_count"] for row in summary_rows if row["segment"] == "validation")),
            },
            "total_purged_observations": int(sum(row["purged_observation_count"] for row in summary_rows)),
        },
        "target_maturity_validation": {
            "status": "passed", "entry_session_offset": 1, "exit_session_offset": 6,
            "exit_date_derived_per_company": True,
            "target_definition_source": "src/egx_mi/evaluation/calculate_LR_targets.py",
            "calendar_source": {"table": "public.poc_stock_prices_daily", "date_column": "trade_date", "price_column": "adjusted_close", "crosschecked_raw_files": [str(path.relative_to(ROOT)) for path in CALENDAR_FILES]},
            "calendar_unique_dates": len(calendar_union), "calendar_feature_crosscheck": calendar_validation or {"status": "not_run_in_unit_fixture"},
            "all_source_target_and_grade_labels_present": True,
        },
        "checks": checks,
        "option_b_overlap_resolution": {
            "former_test_to_validation_mappings": legacy_mappings,
            "former_round_4_test_is_not_an_evaluation_segment": True,
            "former_round_4_test_rows_reused_in_round_6_training": {
                "window": former_r4_window,
                "source_rows_in_window": int(len(former_r4_in_r6)),
                "eligible_rows_by_r6_maturity": int(len(former_r4_keys)),
                "included_rows": int(former_r4_reuse),
                "excluded_for_exit_after_r6_cutoff": int(len(former_r4_in_r6) - len(former_r4_keys)),
                "cutoff": rounds[5]["training_cutoff"],
            },
        },
        "lockbox": {
            "rounds": [5, 6], "no_validation_segments": True,
            "test_periods_are_separate_and_chronological": tests_separate,
            "test_rows_absent_from_every_training_and_validation_segment": lockbox_isolated,
            "round_6_excludes_round_5_test_period_by_signal_date": not bool(r6_r5_test_overlap.any()),
            "round_6_training_targets_mature_by_cutoff": True,
            "test_results_used_for_model_selection": "not_observable_by_split_generator; downstream workflow must enforce the declared prohibition",
            "model_selection_policy": "Only rounds 1-4 validation may inform decisions; feature selection, hyperparameters, objective, relevance settings, preprocessing, early stopping, selection criteria, and training procedure freeze before 2022-05-30; same frozen configuration and procedure for both lockbox rounds; no lockbox-based tuning, selection, or modification.",
            "policy_enforcement_limitation": "Split generation verifies data isolation and declares the freeze policy. It cannot observe future human decisions; the downstream model workflow must require and record a frozen configuration SHA-256 before exposing either test result.",
        },
        "warnings": warnings,
    }
    # All segment-level and cross-round validations have passed. Apply the
    # established obsolete-file cleanup and write each segment exactly once.
    output_dir.mkdir(parents=True, exist_ok=True)
    for obsolete in obsolete_segment_paths:
        if obsolete.exists():
            obsolete.unlink()
    for path, frame in pending_segment_outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(path, index=False)
    summary.to_csv(output_dir / "split_summary.csv", index=False)
    (output_dir / "split_config.json").write_text(json.dumps(effective_config, indent=2), encoding="utf-8")
    (output_dir / "split_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    for path in (RANKING_DIR / "ranking_dataset.csv", RANKING_DIR / "ranking_features.txt", CONFIG_PATH):
        if not path.exists():
            raise FileNotFoundError(f"Required US-03 input missing: {path}")
    dataset = pd.read_csv(RANKING_DIR / "ranking_dataset.csv")
    feature_columns = (RANKING_DIR / "ranking_features.txt").read_text(encoding="utf-8").splitlines()
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    calendar = load_us01_price_calendar(expected_tickers=set(dataset["instrument"].astype(str).str.upper()))
    feature_path = ROOT / "data" / "processed" / "poc_features" / "poc_features_all.csv"
    if not feature_path.exists():
        raise FileNotFoundError(f"Required Alpha158EGX date calendar missing: {feature_path}")
    feature_dates = set(pd.to_datetime(pd.read_csv(feature_path, usecols=["date"])["date"], errors="raise").dt.normalize())
    price_dates = set(_calendar_union(calendar))
    if feature_dates != price_dates:
        raise ValueError(
            "POC raw price calendar does not match Alpha158EGX feature dates: "
            f"price_only={len(price_dates - feature_dates)}, feature_only={len(feature_dates - price_dates)}"
        )
    calendar_validation = {
        "passed": True,
        "price_calendar_unique_dates": len(price_dates),
        "alpha158_feature_unique_dates": len(feature_dates),
        "database_adjusted_close_rows": len(price_dates) * dataset["instrument"].nunique(),
        "database_adjusted_close_missing_rows": 0,
        "database_raw_price_calendar_match": True,
        "date_sets_equal": True,
        "feature_source": "data/processed/poc_features/poc_features_all.csv",
    }
    LOGGER.info("Loaded %d source rows, %d model features, and %d US-01 adjusted-close sessions", len(dataset), len(feature_columns), len(_calendar_union(calendar)))
    report = generate_splits(dataset, feature_columns, calendar, config, calendar_validation=calendar_validation)
    LOGGER.info("US-03 split generation %s; outputs: %s", report["execution_status"], OUTPUT_DIR)
    for row in report["rounds"]:
        counts = ", ".join(f"{segment['segment']}={segment['observation_count']}" for segment in row["segments"])
        LOGGER.info("Round %s (%s): %s observations", row["round"], row["round_type"], counts)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        LOGGER.exception("US-03 split generation failed: %s", exc)
        raise SystemExit(1) from exc
