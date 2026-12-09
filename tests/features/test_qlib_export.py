"""Exporter checks and safety, on small synthetic data (no database, no Qlib needed)."""
from decimal import Decimal

import pandas as pd
import pytest

from egx_mi.features import qlib_export as qe

FIELDS = qe.POC_FIELDS
CAL = ["2021-07-28", "2021-07-29", "2021-08-01", "2021-08-02", "2021-08-03"]
POC = {"start": "2021-08-01", "end": "2021-08-03", "warmup_days": 2, "eval_days": 3,
       "companies": {"AAA": "EGXCO_A", "BBB": "EGXCO_B"}}


def frame(symbol, dates, company_id=None):
    df = pd.DataFrame({"symbol": symbol, "date": dates, "open": 10.0, "high": 11.0, "low": 9.0,
                       "close": 10.5, "volume": 100.0, "factor": 1.0})
    if company_id:
        df.insert(1, "company_id", company_id)
    return df


def poc_data():
    stocks = pd.concat([frame("AAA", CAL, "EGXCO_A"), frame("BBB", CAL, "EGXCO_B")], ignore_index=True)
    return stocks, frame("EGX30", CAL[2:])


def test_valid_poc_passes_with_counts_and_dates():
    stocks, index = poc_data()
    summary = qe.validate_poc(stocks, index, CAL, POC, "EGX30")
    assert summary["warmup_days"].tolist() == [2, 2]
    assert summary["eval_days"].tolist() == [3, 3]
    assert set(summary["first_eval"]) == {"2021-08-01"} and set(summary["last_date"]) == {"2021-08-03"}


def test_wrong_universe_is_rejected():
    stocks, index = poc_data()
    stocks.loc[stocks.symbol == "BBB", "company_id"] = "EGXCO_X"       # right ticker, wrong company
    with pytest.raises(qe.ExportError, match="universe"):
        qe.validate_poc(stocks, index, CAL, POC, "EGX30")


def test_missing_warmup_day_is_rejected():
    stocks, index = poc_data()
    stocks = stocks[~((stocks.symbol == "AAA") & (stocks.date == "2021-07-28"))]
    with pytest.raises(qe.ExportError, match="warm-up 1/2"):
        qe.validate_poc(stocks, index, CAL, POC, "EGX30")


def test_missing_evaluation_day_is_rejected():
    stocks, index = poc_data()
    stocks = stocks[~((stocks.symbol == "BBB") & (stocks.date == "2021-08-02"))]
    with pytest.raises(qe.ExportError, match="evaluation 2/3"):
        qe.validate_poc(stocks, index, CAL, POC, "EGX30")


def test_duplicates_are_rejected():
    stocks, index = poc_data()
    stocks = pd.concat([stocks, stocks.iloc[[0]]], ignore_index=True)
    with pytest.raises(qe.ExportError, match="Duplicate"):
        qe.validate_poc(stocks, index, CAL, POC, "EGX30")


def test_missing_price_is_not_filled_but_rejected():
    stocks, index = poc_data()
    stocks.loc[0, "close"] = float("nan")
    with pytest.raises(qe.ExportError, match="Missing price"):
        qe.validate_poc(stocks, index, CAL, POC, "EGX30")


def test_benchmark_must_cover_evaluation_days_only():
    stocks, index = poc_data()
    with pytest.raises(qe.ExportError, match="EGX30"):
        qe.validate_poc(stocks, index.iloc[:2], CAL, POC, "EGX30")


def test_export_frame_types_and_order():
    raw = frame("AAA", ["2021-08-02", "2021-08-01"])
    raw["close"] = [Decimal("10.500000"), Decimal("10.400000")]
    out = qe.to_export_frame(raw, FIELDS)
    assert out["date"].tolist() == ["2021-08-01", "2021-08-02"]
    assert all(out[f].dtype == "float64" for f in FIELDS)


def test_csv_columns_and_content(tmp_path):
    df = qe.to_export_frame(pd.concat([frame("AAA", CAL), frame("EGX30", CAL[2:])]), FIELDS)
    assert qe.write_symbol_csvs(df, tmp_path, FIELDS) == 2
    back = pd.read_csv(tmp_path / "AAA.csv")
    assert list(back.columns) == ["symbol", "date"] + FIELDS
    assert back["date"].tolist() == CAL


def test_existing_output_needs_overwrite(tmp_path):
    target = tmp_path / "csv"
    target.mkdir()
    (target / "AAA.csv").write_text("x")
    with pytest.raises(qe.ExportError, match="--overwrite"):
        qe.check_target(target, "csv", overwrite=False, allowed_root=tmp_path)
    assert qe.check_target(target, "csv", overwrite=True, allowed_root=tmp_path) == target.resolve()


def test_foreign_folder_is_never_replaced(tmp_path):
    target = tmp_path / "qlib"
    target.mkdir()
    (target / "my_notes.txt").write_text("keep me")
    with pytest.raises(qe.ExportError, match="not a qlib export"):
        qe.check_target(target, "qlib", overwrite=True, allowed_root=tmp_path)
    assert (target / "my_notes.txt").exists()


def test_output_outside_data_folder_is_refused(tmp_path):
    with pytest.raises(qe.ExportError, match="must be inside"):
        qe.check_target(tmp_path / "out", "csv", overwrite=True, allowed_root=tmp_path / "data")


def test_partial_folder_swaps_in_and_replaces_old_export(tmp_path):
    target = tmp_path / "csv"
    target.mkdir()
    (target / "OLD.csv").write_text("old")
    partial = qe.new_partial(target, "csv")
    (partial / "NEW.csv").write_text("new")
    qe.swap_in(partial, target)
    assert sorted(p.name for p in target.iterdir()) == [qe.MARKER, "NEW.csv"]
    assert not partial.exists() and not target.with_name("csv.old").exists()
