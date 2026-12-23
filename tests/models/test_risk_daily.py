import numpy as np
import pandas as pd
import pytest

from egx_mi.models import risk_daily as rd


def test_contributions_add_up_to_the_frozen_model():
    rng = np.random.default_rng(0)
    returns = pd.DataFrame(rng.normal(size=(120, 15)) * np.linspace(0.005, 0.05, 15),
                           index=pd.bdate_range("2021-08-02", periods=120), columns=[f"S{i:02d}" for i in range(15)])
    tables = rd.rr.past_features(returns, returns.abs(), returns.abs() + 1)
    frame = rd.rr.to_long({**tables, "future_vol": rd.rr.future_volatility(returns)}, returns.index)
    _, score = rd.contributions(frame, list(tables), 60)
    expected = rd.rr.walk_forward_ridge(frame, list(tables))
    assert score.notna().sum() == 60 * 15  # includes the last 21 dates, whose outcome is unknown
    np.testing.assert_allclose(score, expected, atol=1e-9)


def test_unknown_outcomes_stay_unknown():
    table = pd.DataFrame({"trade_date": [pd.Timestamp("2022-07-31")], "instrument": ["AAA"], "reason": ["x"], "evidence": ["y"], "notes": [{}],
                          "vol_20": [0.02], "actual_rank": [np.nan], "future_drawdown": [np.nan],
                          **{f"push_{f}": [0.1] for f in rd.FEATURE_LABELS},
                          **{f"place_{f}": [1] for f in rd.FEATURE_LABELS},
                          **{f"median_{f}": [0.01] for f in rd.FEATURE_LABELS},
                          **{f: [0.02] for f in rd.FEATURE_LABELS if f != "vol_20"}})
    row = rd.day_details(table, {"AAA": "ID"})["2022-07-31"]["ID"]
    assert row["actual_rank"] is None and row["largest_fall"] is None
    assert row["daily_move_20"] == pytest.approx(0.02)


def test_group_shares_cancel_opposite_pushes_and_sum_to_one():
    table = pd.DataFrame({f"push_{f}": [0.0, 0.0] for f in rd.FEATURE_LABELS})
    table["push_vol_5"], table["push_range_5"] = [0.3, -0.3], [-0.3, 0.3]  # the same group, cancelling
    table["push_vol_60"], table["push_traded_value_20"] = [0.3, -0.3], [0.1, -0.1]
    shares = rd.group_importance(table)
    assert shares["recent"] == pytest.approx(0)
    assert shares["usual"] == pytest.approx(0.75) and shares["trading"] == pytest.approx(0.25)
