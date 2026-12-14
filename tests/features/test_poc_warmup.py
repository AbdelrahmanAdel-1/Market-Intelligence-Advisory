"""
Step 5 of the POC: the Apr-Jul 2021 warm-up rows (migration V9) work inside Qlib.

Checks, on the exported POC data (python -m egx_mi.features.qlib_export --poc --dump-bin):
1. Alpha158EGX has 157 features and no VWAP0.
2. Samples run exactly from poc.start (2021-08-01) to poc.end: no warm-up day is a sample.
3. Every feature, including all 60-day ones (ROC60, STD60, ...), is filled on the first day.
4. The warm-up days are in Qlib's data (calendar starts 2021-04-01) and join the POC
   year without a break (no one-day move above EGX's 10% limit at the seam).

Skipped when Qlib or the exported data is not available (e.g. on GitHub CI).
"""
from pathlib import Path

import pandas as pd
import pytest

qlib = pytest.importorskip("qlib")

from egx_mi.config import SETTINGS, path

POC = SETTINGS["poc"]
QLIB_DIR = path("qlib_data_poc")

pytestmark = pytest.mark.skipif(
    not (Path(QLIB_DIR) / "instruments" / f"{POC['instruments']}.txt").exists(),
    reason="POC Qlib data not exported: run qlib_export --poc --dump-bin",
)


@pytest.fixture(scope="module")
def features():
    from qlib.constant import REG_CN

    qlib.init(provider_uri=str(QLIB_DIR), region=REG_CN, kernels=1)
    from egx_mi.features.handlers import Alpha158EGX

    handler = Alpha158EGX(
        instruments=POC["instruments"],
        start_time=POC["start"], end_time=POC["end"],
        fit_start_time=POC["start"], fit_end_time=POC["end"],
        infer_processors=[], learn_processors=[],   # raw values: no filling that hides NaN
    )
    return handler.fetch(col_set="feature")


def test_157_features_without_vwap(features):
    assert features.shape[1] == 157
    assert "VWAP0" not in features.columns


def test_samples_cover_exactly_the_poc_year(features):
    dates = features.index.get_level_values("datetime")
    assert dates.min() == pd.Timestamp(POC["start"])
    assert dates.max() == pd.Timestamp(POC["end"])
    assert features.index.get_level_values("instrument").nunique() == 15


def test_all_features_filled_on_first_day(features):
    first = features.xs(pd.Timestamp(POC["start"]), level="datetime")
    window_60 = [c for c in features.columns if c.endswith("60")]
    assert len(first) == 15
    assert len(window_60) == 29
    assert not first[window_60].isna().any().any(), "60-day features empty on day 1"
    assert not first.isna().any().any(), "some feature empty on day 1"


def test_warmup_in_data_and_seam_is_continuous(features):
    from qlib.data import D

    calendar = D.calendar(start_time=POC["warmup_start"], end_time=POC["start"])
    assert calendar[0] == pd.Timestamp(POC["warmup_start"])

    # The poc15 universe hides warm-up days (that is its job), so name the stocks directly.
    symbols = D.list_instruments(D.instruments(POC["instruments"]), as_list=True)
    close = D.features(symbols, ["$close"],
                       start_time="2021-07-29", end_time=POC["start"])["$close"].unstack("instrument")
    seam_move = (close.loc[pd.Timestamp(POC["start"])] / close.loc[pd.Timestamp("2021-07-29")] - 1).abs()
    assert (seam_move <= 0.10).all(), seam_move[seam_move > 0.10].to_dict()


def test_provider_calendar_and_universe(features):
    from qlib.data import D

    calendar = D.calendar(freq="day")
    assert len(calendar) == POC["warmup_days"] + POC["eval_days"]
    assert (calendar[0], calendar[-1]) == (pd.Timestamp(POC["warmup_start"]), pd.Timestamp(POC["end"]))

    spans = D.list_instruments(D.instruments(POC["instruments"]))
    assert sorted(spans) == sorted(POC["companies"])           # exactly the approved 15
    assert SETTINGS["market"]["benchmark"] not in spans        # EGX30 is not a POC stock
    for ranges in spans.values():
        assert [(s.strftime("%Y-%m-%d"), e.strftime("%Y-%m-%d")) for s, e in ranges] == [(POC["start"], POC["end"])]


def test_warmup_and_evaluation_counts_per_stock(features):
    from qlib.data import D

    close = D.features(sorted(POC["companies"]), ["$close"],
                       start_time=POC["warmup_start"], end_time=POC["end"])["$close"]
    dates = close.index.get_level_values("datetime")
    per_stock = close.groupby(level="instrument").size()
    warm = close[dates < pd.Timestamp(POC["start"])].groupby(level="instrument").size()
    assert (per_stock == POC["warmup_days"] + POC["eval_days"]).all()
    assert (warm == POC["warmup_days"]).all()
    assert not close.index.duplicated().any()


def test_abuk_feature_generation(features):
    abuk = features.xs("ABUK", level="instrument")
    assert abuk.shape == (POC["eval_days"], 157)
    assert abuk.index.min() == pd.Timestamp(POC["start"]) and abuk.index.max() == pd.Timestamp(POC["end"])
    assert not abuk.filter(regex="60$").iloc[0].isna().any()


def test_true_opens_throughout_poc_year(features):
    """V10: from Feb 2022 the open must be the true open, not the previous close."""
    from qlib.data import D

    px = D.features(sorted(POC["companies"]), ["$open", "Ref($close, 1)"],
                    start_time=POC["start"], end_time=POC["end"])
    fake = (px["$open"] - px["Ref($close, 1)"]).abs() < 1e-6
    dates = px.index.get_level_values("datetime")
    first_half = fake[dates < pd.Timestamp("2022-02-01")].mean()
    second_half = fake[dates >= pd.Timestamp("2022-02-01")].mean()
    assert second_half < 0.2, f"{second_half:.0%} of Feb-Jul 2022 opens equal the previous close"
    assert abs(second_half - first_half) < 0.1
