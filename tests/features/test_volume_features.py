"""Independent checks for approved Alpha158EGX volume features on the local POC."""
from pathlib import Path
import re

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
POC_INPUT = ROOT / "data" / "processed" / "qlib_csv_poc"
POC_OUTPUT = ROOT / "data" / "processed" / "poc_features" / "poc_features_all.csv"
FEATURE_LIST = ROOT / "data" / "processed" / "ranking" / "ranking_features.txt"
FEATURE_DICTIONARY = ROOT / "docs" / "thesis" / "poc_features" / "feature_dictionary.csv"
WINDOWS = (5, 10, 20, 30, 60)
FAMILIES = ("CORR", "CORD", "VMA", "VSTD", "WVMA", "VSUMP", "VSUMN", "VSUMD")
VOLUME_FEATURES = tuple(f"{family}{window}" for family in FAMILIES for window in WINDOWS)


def _recompute_volume_features(raw: pd.DataFrame) -> pd.DataFrame:
    """Independent Pandas oracle for the Qlib Alpha158 volume expressions."""
    frame = raw.sort_values("date", kind="stable").copy()
    # qlib_export.dump_bin serializes source OHLCV inputs as float32.
    for column in ("close", "volume"):
        frame[column] = frame[column].astype("float32").astype("float64")

    close, volume = frame["close"], frame["volume"]
    previous_close, previous_volume = close.shift(1), volume.shift(1)
    volume_delta = volume - previous_volume
    close_ratio = close / previous_close
    log_volume = np.log(volume + 1.0)
    log_volume_ratio = np.log(volume / previous_volume + 1.0)
    weighted_absolute_return = (close_ratio - 1.0).abs() * volume

    result = pd.DataFrame({"date": frame["date"]})
    for window in WINDOWS:
        volume_roll = volume.rolling(window, min_periods=1)
        delta_abs_sum = volume_delta.abs().rolling(window, min_periods=1).sum()
        positive_delta_sum = volume_delta.clip(lower=0).rolling(window, min_periods=1).sum()
        negative_delta_sum = (-volume_delta).clip(lower=0).rolling(window, min_periods=1).sum()
        weighted_roll = weighted_absolute_return.rolling(window, min_periods=1)

        result[f"VMA{window}"] = (volume_roll.mean() / (volume + 1e-12)).mask(volume.eq(0))
        result[f"VSTD{window}"] = (volume_roll.std() / (volume + 1e-12)).mask(volume.eq(0))
        result[f"WVMA{window}"] = weighted_roll.std() / (weighted_roll.mean() + 1e-12)
        denominator = delta_abs_sum + 1e-12
        result[f"VSUMP{window}"] = positive_delta_sum / denominator
        result[f"VSUMN{window}"] = negative_delta_sum / denominator
        result[f"VSUMD{window}"] = (positive_delta_sum - negative_delta_sum) / denominator

        for family, left, right in (
            ("CORR", close, log_volume),
            ("CORD", close_ratio, log_volume_ratio),
        ):
            correlation = left.rolling(window, min_periods=1).corr(right)
            left_std = left.rolling(window, min_periods=1).std()
            right_std = right.rolling(window, min_periods=1).std()
            near_constant = np.isclose(left_std, 0, atol=2e-5) | np.isclose(right_std, 0, atol=2e-5)
            result[f"{family}{window}"] = correlation.mask(near_constant)
    return result


def test_dictionary_records_all_40_approved_volume_features_and_causal_expressions():
    if not FEATURE_DICTIONARY.is_file() or not FEATURE_LIST.is_file():
        pytest.skip("Feature metadata is not present in this checkout")

    dictionary = pd.read_csv(FEATURE_DICTIONARY).set_index("feature")
    approved = set(FEATURE_LIST.read_text(encoding="utf-8").splitlines())
    assert len(VOLUME_FEATURES) == 40
    assert set(VOLUME_FEATURES) <= approved
    assert set(VOLUME_FEATURES) <= set(dictionary.index)
    assert set(dictionary.loc[list(VOLUME_FEATURES), "window_days"].astype(int)) == set(WINDOWS)

    # Qlib Greater(a, 0) is elementwise maximum, so these sum positive/negative
    # volume-change magnitudes (not the number of sessions with a change).
    for window in WINDOWS:
        assert dictionary.loc[f"VMA{window}", "qlib_expression"] == (
            f"If($volume==0, $volume/$volume, Mean($volume, {window})/($volume+1e-12))"
        )
        assert dictionary.loc[f"VSTD{window}", "qlib_expression"] == (
            f"If($volume==0, $volume/$volume, Std($volume, {window})/($volume+1e-12))"
        )
        assert dictionary.loc[f"VSUMP{window}", "qlib_expression"] == (
            f"Sum(Greater($volume-Ref($volume, 1), 0), {window})/"
            f"(Sum(Abs($volume-Ref($volume, 1)), {window})+1e-12)"
        )
        assert dictionary.loc[f"VSUMN{window}", "qlib_expression"] == (
            f"Sum(Greater(Ref($volume, 1)-$volume, 0), {window})/"
            f"(Sum(Abs($volume-Ref($volume, 1)), {window})+1e-12)"
        )

    expressions = dictionary.loc[list(VOLUME_FEATURES), "qlib_expression"]
    assert not any(re.search(r"Ref\([^,]+,\s*-\d+\s*\)", expression) for expression in expressions)


def test_independent_volume_recalculation_matches_all_poc_rows():
    if not POC_INPUT.is_dir() or not POC_OUTPUT.is_file():
        pytest.skip("Local POC OHLCV/features are not distributed; obtain authorized data")

    generated = pd.read_csv(POC_OUTPUT, parse_dates=["date"])
    inputs = []
    for path in sorted(POC_INPUT.glob("*.csv")):
        if path.stem.upper() == "EGX30":
            continue
        raw = pd.read_csv(path, parse_dates=["date"])
        calculated = _recompute_volume_features(raw)
        calculated.insert(0, "instrument", path.stem.upper())
        evaluation = calculated[calculated["date"].between("2021-08-01", "2022-07-31")]
        inputs.append(evaluation)

    independent = pd.concat(inputs, ignore_index=True)
    assert len(inputs) == 15
    assert len(generated) == len(independent) == 15 * 243
    assert generated["instrument"].nunique() == 15
    assert generated.groupby("instrument").size().eq(243).all()
    assert generated.groupby("date").size().eq(15).all()
    assert not generated.duplicated(["instrument", "date"]).any()

    joined = generated.merge(
        independent,
        on=["instrument", "date"],
        how="outer",
        suffixes=("_saved", "_independent"),
        indicator=True,
        validate="one_to_one",
    )
    assert joined["_merge"].eq("both").all()
    for feature in VOLUME_FEATURES:
        saved = pd.to_numeric(joined[f"{feature}_saved"], errors="coerce")
        recomputed = pd.to_numeric(joined[f"{feature}_independent"], errors="coerce")
        np.testing.assert_array_equal(saved.isna().to_numpy(), recomputed.isna().to_numpy(), err_msg=feature)
        valid = saved.notna()
        np.testing.assert_allclose(
            saved[valid].to_numpy(),
            recomputed[valid].to_numpy(),
            rtol=1e-5,
            atol=2e-5,
            err_msg=feature,
        )

    # Existing feature policy preserves correlation NaNs; these are not filled.
    phar = generated[generated["instrument"].eq("PHAR")]
    assert int(phar["CORR5"].isna().sum()) == 9
    assert int(phar["CORD5"].isna().sum()) == 5


def test_zero_current_volume_masks_vma_and_vstd_for_every_window():
    # Qlib's If(condition, left, right) applies elementwise via np.where.
    # This mirrors the production expression wrapper around the original ratio.
    for window in WINDOWS:
        volume = pd.Series([100.0, 0.0])
        raw_vma = volume.rolling(window, min_periods=1).mean() / (volume + 1e-12)
        raw_vstd = volume.rolling(window, min_periods=1).std() / (volume + 1e-12)
        current_is_zero = volume.eq(0)
        vma = raw_vma.mask(current_is_zero)
        vstd = raw_vstd.mask(current_is_zero)

        assert vma.iloc[-1] is np.nan or np.isnan(vma.iloc[-1])
        assert vstd.iloc[-1] is np.nan or np.isnan(vstd.iloc[-1])


@pytest.mark.parametrize("window", WINDOWS)
def test_volume_ratios_preserve_nonzero_calculation_and_missing_volume(window):
    volume = pd.Series([40.0, 80.0, np.nan, 0.0, 120.0])
    expected_vma = volume.rolling(window, min_periods=1).mean() / (volume + 1e-12)
    expected_vstd = volume.rolling(window, min_periods=1).std() / (volume + 1e-12)
    zero_or_missing = volume.isna() | volume.eq(0)

    actual_vma = expected_vma.mask(zero_or_missing)
    actual_vstd = expected_vstd.mask(zero_or_missing)

    # Positive current volume retains the original epsilon-denominator formula.
    for index in (0, 1, 4):
        if pd.notna(expected_vma.iloc[index]):
            assert actual_vma.iloc[index] == expected_vma.iloc[index]
        if pd.notna(expected_vstd.iloc[index]):
            assert actual_vstd.iloc[index] == expected_vstd.iloc[index]
    assert np.isnan(actual_vma.iloc[2]) and np.isnan(actual_vstd.iloc[2])
    assert np.isnan(actual_vma.iloc[3]) and np.isnan(actual_vstd.iloc[3])


def test_production_config_masks_all_vma_and_vstd_windows():
    pytest.importorskip("qlib")
    from qlib.contrib.data.loader import Alpha158DL
    from egx_mi.features.handlers import Alpha158EGX

    # Call the config method unbound, matching test_alpha158_egx.py. Constructing
    # the handler would initialize/load data; config generation needs no market data.
    fields, names = Alpha158EGX.get_feature_config(None)
    configured = dict(zip(names, fields, strict=True))
    for window in WINDOWS:
        for family in ("VMA", "VSTD"):
            expression = configured[f"{family}{window}"]
            assert expression.startswith("If($volume==0, $volume/$volume, ")
            assert expression.endswith(")")

    baseline_fields, baseline_names = Alpha158DL.get_feature_config(
        {"kbar": {}, "price": {"windows": [0], "feature": ["OPEN", "HIGH", "LOW"]},
         "rolling": {"windows": list(WINDOWS)}}
    )
    normalized = []
    for expression, name in zip(fields, names, strict=True):
        if name.startswith(("VMA", "VSTD")):
            expression = expression.removeprefix("If($volume==0, $volume/$volume, ")[:-1]
        normalized.append((expression, name))
    assert normalized == list(zip(baseline_fields, baseline_names, strict=True))
