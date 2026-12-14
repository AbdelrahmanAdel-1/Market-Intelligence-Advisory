import json
from pathlib import Path

import pandas as pd
import pytest

from egx_mi.config import ROOT
from egx_mi.evaluation import walk_forward_splits as split_module
from egx_mi.evaluation.walk_forward_splits import _date, _segment_rows, derive_target_dates, generate_splits


def _fixture():
    calendar = list(pd.date_range("2021-08-01", "2022-07-31", freq="D"))
    signals = pd.date_range("2021-08-01", "2022-07-19", freq="D")
    rows = []
    for day in signals:
        for index in range(15):
            rows.append({
                "company_id": f"C{index:02d}",
                "instrument": f"T{index:02d}",
                "trade_date": day.strftime("%Y-%m-%d"),
                "daily_adjusted_return": 0.0,
                "volatility_20d": 0.1,
                "volatility_floor_p20": 0.1,
                "adjusted_volatility": 0.1,
                "forward_return_5d": 0.01,
                "risk_adjusted_return": float(index),
                "relevance_grade": index // 3,
                "feature_a": float(index) / 10,
            })
    dataset = pd.DataFrame(rows)
    config = json.loads((ROOT / "config" / "walk_forward_splits.json").read_text(encoding="utf-8"))
    return dataset, ["feature_a"], calendar, config


def _keys(frame):
    dates = pd.to_datetime(frame["trade_date"]).dt.strftime("%Y-%m-%d")
    return set(zip(frame["company_id"].astype(str), dates))


def test_target_dates_use_each_company_actual_session_calendar():
    dataset = pd.DataFrame({
        "instrument": ["A", "B"],
        "trade_date": ["2022-01-03", "2022-01-03"],
    })
    calendars = {
        "A": list(pd.to_datetime(["2022-01-02", "2022-01-03", "2022-01-04", "2022-01-05", "2022-01-06", "2022-01-09", "2022-01-10", "2022-01-11"])),
        "B": list(pd.to_datetime(["2022-01-02", "2022-01-03", "2022-01-04", "2022-01-05", "2022-01-09", "2022-01-10", "2022-01-11", "2022-01-12"])),
    }
    actual = derive_target_dates(dataset, calendars)
    assert actual["_entry_date"].tolist() == [pd.Timestamp("2022-01-04")] * 2
    assert actual["_target_exit_date"].tolist() == [pd.Timestamp("2022-01-11"), pd.Timestamp("2022-01-12")]


def test_option_b_structure_maturity_groups_isolation_and_reproducibility(tmp_path):
    dataset, features, calendar, config = _fixture()
    original = dataset.copy(deep=True)
    first_dir, second_dir = tmp_path / "first", tmp_path / "second"
    (first_dir / "round_1").mkdir(parents=True)
    (first_dir / "round_1" / "test.csv").write_text("obsolete", encoding="utf-8")
    (first_dir / "round_5").mkdir(parents=True)
    (first_dir / "round_5" / "validation.csv").write_text("obsolete", encoding="utf-8")
    (first_dir / "keep.txt").write_text("unrelated", encoding="utf-8")
    first_report = generate_splits(dataset, features, calendar, config, output_dir=first_dir)
    second_report = generate_splits(dataset, features, calendar, config, output_dir=second_dir)

    assert dataset.equals(original)
    assert first_report == second_report
    first_files = sorted(first_dir.rglob("*.csv"))
    second_files = sorted(second_dir.rglob("*.csv"))
    assert len(first_files) == len(second_files) == 13  # 12 segments + summary
    assert len(list(first_dir.rglob("train.csv"))) == 6
    assert len(list(first_dir.rglob("validation.csv"))) == 4
    assert len(list(first_dir.rglob("test.csv"))) == 2
    assert not list((first_dir / "round_1").glob("test.csv"))
    assert not list((first_dir / "round_5").glob("validation.csv"))
    assert not list((first_dir / "round_6").glob("validation.csv"))
    assert (first_dir / "keep.txt").read_text(encoding="utf-8") == "unrelated"
    assert first_report["checks"]["option_b_segment_structure"]["passed"]
    assert first_report["checks"]["no_random_splitting"]["passed"]
    assert first_report["checks"]["training_target_maturity"]["passed"]
    assert first_report["checks"]["development_validation_maturity"]["passed"]
    assert first_report["checks"]["group_integrity"]["passed"]
    assert first_report["checks"]["lockbox_test_isolation"]["passed"]
    assert first_report["checks"]["freeze_policy_declared"]["passed"]

    first_hashes = {path.relative_to(first_dir): path.read_bytes() for path in first_dir.rglob("*") if path.is_file() and path.name != "keep.txt"}
    second_hashes = {path.relative_to(second_dir): path.read_bytes() for path in second_dir.rglob("*") if path.is_file()}
    assert first_hashes == second_hashes

    source_keys = _keys(dataset)
    train_sets, validation_sets, test_sets = {}, {}, {}
    for round_number, round_config in enumerate(config["rounds"], start=1):
        round_dir = first_dir / f"round_{round_number}"
        train = pd.read_csv(round_dir / "train.csv")
        train_sets[round_number] = _keys(train)
        expected_role = round_config["segments"]
        assert {path.stem for path in round_dir.glob("*.csv")} == set(expected_role)
        for segment in expected_role:
            frame = pd.read_csv(round_dir / f"{segment}.csv")
            assert list(frame.columns) == list(dataset.columns)
            assert _keys(frame).issubset(source_keys)
            assert not frame.duplicated(["company_id", "trade_date"]).any()
            assert (frame.groupby("trade_date").size() == 15).all()
            ordered = frame.sort_values(["trade_date", "instrument"], kind="mergesort").reset_index(drop=True)
            assert frame.reset_index(drop=True).equals(ordered)
            if segment == "validation":
                validation_sets[round_number] = _keys(frame)
                targets = derive_target_dates(frame, calendar)
                assert targets["_signal_date"].between(round_config["validation_start"], round_config["validation_end"]).all()
                assert (targets["_target_exit_date"] < pd.Timestamp(config["development_validation_maturity_cutoff"])).all()
            if segment == "test":
                test_sets[round_number] = _keys(frame)
                targets = derive_target_dates(frame, calendar)
                assert targets["_signal_date"].between(round_config["test_start"], round_config["test_end"]).all()
                assert targets["_target_exit_date"].le(max(calendar)).all()
        targets = derive_target_dates(train, calendar)
        assert (targets["_target_exit_date"] <= pd.Timestamp(round_config["training_cutoff"])).all()

    for round_number in range(1, 6):
        assert train_sets[round_number].issubset(train_sets[round_number + 1])
    all_train_validation = set().union(*train_sets.values(), *validation_sets.values())
    all_lockbox_test = test_sets[5] | test_sets[6]
    assert not all_train_validation.intersection(all_lockbox_test)
    r5_test_dates = {date for _, date in test_sets[5]}
    assert not any(date in r5_test_dates for _, date in train_sets[6])
    assert max(date for _, date in test_sets[5]) < min(date for _, date in test_sets[6])

    freeze = config["freeze_before_lockbox_access"]
    assert freeze["required"] is True
    assert freeze["selection_source_rounds"] == [1, 2, 3, 4]
    assert freeze["same_configuration_and_training_procedure_for_lockbox_rounds"] is True
    assert {"feature_selection", "hyperparameters", "objective", "relevance_label_settings", "preprocessing", "early_stopping", "model_selection_criteria", "training_procedure"}.issubset(set(freeze["frozen_decision_scope"]))
    assert pd.Timestamp(freeze["freeze_deadline"]) < pd.Timestamp(config["rounds"][4]["test_start"])
    assert freeze["configuration_sha256_must_be_recorded_by_model_workflow_before_test_access"] is True

    summary = pd.read_csv(first_dir / "split_summary.csv")
    assert len(summary) == 12
    report = json.loads((first_dir / "split_report.json").read_text(encoding="utf-8"))
    assert report["summary_row_count"] == len(summary)
    for row in summary.to_dict("records"):
        assert report["summary_observation_count_by_segment"][f"round_{int(row['round'])}_{row['segment']}"] == row["observation_count"]


def test_option_b_old_test_validation_overlap_becomes_validation_only(tmp_path):
    dataset, features, calendar, config = _fixture()
    report = generate_splits(dataset, features, calendar, config, output_dir=tmp_path)
    r2_val = pd.read_csv(tmp_path / "round_2" / "validation.csv")
    r3_val = pd.read_csv(tmp_path / "round_3" / "validation.csv")
    r4_val = pd.read_csv(tmp_path / "round_4" / "validation.csv")
    expected_dates = [
        ("2022-01-26", "2022-02-17"),
        ("2022-02-24", "2022-03-17"),
        ("2022-03-24", "2022-04-14"),
    ]
    for frame, (start, end) in zip((r2_val, r3_val, r4_val), expected_dates):
        actual = set(pd.to_datetime(frame["trade_date"]).dt.strftime("%Y-%m-%d"))
        expected = set(dataset.loc[dataset["trade_date"].between(start, end), "trade_date"])
        assert actual == expected
    assert all("test" not in round_row["segment_roles"] for round_row in report["rounds"][:4])
    assert report["option_b_overlap_resolution"]["former_round_4_test_is_not_an_evaluation_segment"] is True
    assert report["option_b_overlap_resolution"]["former_round_4_test_rows_reused_in_round_6_training"]["included_rows"] > 0


def test_validation_maturity_purges_whole_daily_group(tmp_path):
    dataset, features, calendar, config = _fixture()
    enriched = derive_target_dates(dataset, calendar)
    round_config = config["rounds"][0]
    selected, purge_reasons = _segment_rows(
        enriched, "validation", round_config, _date("2022-01-10")
    )
    assert (selected.groupby("_signal_date").size() == 15).all()
    assert purge_reasons["target_exit_not_available_before_lockbox_freeze"] >= 15


def test_split_generator_does_not_reread_generated_lockbox_tests(tmp_path, monkeypatch):
    dataset, features, calendar, config = _fixture()
    real_read_csv = pd.read_csv
    real_to_csv = pd.DataFrame.to_csv
    reads = []
    writes = []

    def guarded_read_csv(path, *args, **kwargs):
        candidate = Path(path)
        if candidate.name.casefold() == "test.csv" and candidate.parent.name.casefold() in {"round_5", "round_6"}:
            pytest.fail(f"Split generation reread lockbox test output: {candidate}")
        reads.append(candidate)
        return real_read_csv(path, *args, **kwargs)

    def counted_to_csv(frame, path_or_buf=None, *args, **kwargs):
        candidate = Path(path_or_buf)
        if candidate.name in {"train.csv", "validation.csv", "test.csv"}:
            writes.append(candidate)
        return real_to_csv(frame, path_or_buf, *args, **kwargs)

    monkeypatch.setattr(pd, "read_csv", guarded_read_csv)
    monkeypatch.setattr(pd.DataFrame, "to_csv", counted_to_csv)
    report = generate_splits(dataset, features, calendar, config, output_dir=tmp_path)

    for round_number in (5, 6):
        test_path = tmp_path / f"round_{round_number}" / "test.csv"
        assert test_path.is_file()
        summary = next(
            segment
            for round_data in report["rounds"] if round_data["round"] == round_number
            for segment in round_data["segments"] if segment["segment"] == "test"
        )
        assert summary["observation_count"] > 0
    assert not any(path.name.casefold() == "test.csv" and path.parent.name.casefold() in {"round_5", "round_6"}
                   for path in reads)
    expected = {
        tmp_path / f"round_{round_data['round']}" / f"{segment}.csv"
        for round_data in report["rounds"] for segment in round_data["segment_roles"]
    }
    assert set(writes) == expected
    assert len(writes) == len(expected) == 12


def test_invalid_in_memory_test_output_writes_no_segments(tmp_path, monkeypatch):
    dataset, features, calendar, config = _fixture()
    output_dir = tmp_path / "not-yet-created"
    real_ordered_output = split_module._ordered_output
    real_to_csv = pd.DataFrame.to_csv
    writes = []

    def corrupt_lockbox_test(rows, columns):
        frame = real_ordered_output(rows, columns)
        if rows["_signal_date"].between(pd.Timestamp("2022-05-30"), pd.Timestamp("2022-06-20")).all():
            frame.loc[0, "trade_date"] = "2022-01-01"
        return frame

    def counted_to_csv(frame, path_or_buf=None, *args, **kwargs):
        writes.append(Path(path_or_buf))
        return real_to_csv(frame, path_or_buf, *args, **kwargs)

    monkeypatch.setattr(split_module, "_ordered_output", corrupt_lockbox_test)
    monkeypatch.setattr(pd.DataFrame, "to_csv", counted_to_csv)
    with pytest.raises(ValueError, match="date boundaries"):
        generate_splits(dataset, features, calendar, config, output_dir=output_dir)

    assert writes == []
    assert not output_dir.exists()
    assert not list(output_dir.glob("round_5/test.csv"))
    assert not list(output_dir.glob("round_6/test.csv"))
