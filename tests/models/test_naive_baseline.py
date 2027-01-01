import numpy as np
import pandas as pd
import pytest

from egx_mi.evaluation import block_bootstrap as bb
from egx_mi.models import naive_baseline as nb
from egx_mi.models import risk_ranker as rr
from egx_mi.models.ridge_compat import block_bootstrap_ci


def _returns(n=120, companies=4, seed=1):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2021-08-01", periods=n)
    scale = np.linspace(0.01, 0.04, companies)
    return pd.DataFrame(rng.normal(0, scale, size=(n, companies)), index=dates,
                        columns=[f"C{i}" for i in range(companies)])


def test_baseline_uses_no_future_data():
    """Changing every return after date t leaves the baseline on t (and before) unchanged."""
    returns = _returns()
    before = rr.trailing_volatility(returns)
    t = 70
    changed = returns.copy()
    changed.iloc[t + 1:] = changed.iloc[t + 1:] * 50 + 0.3
    after = rr.trailing_volatility(changed)
    pd.testing.assert_frame_equal(before.iloc[:t + 1], after.iloc[:t + 1])
    assert not np.allclose(before.iloc[t + 1:].dropna(), after.iloc[t + 1:].dropna())


def test_baseline_is_the_last_20_returns_up_to_t():
    returns = _returns()
    vol = rr.trailing_volatility(returns)
    t = 50
    expected = returns.iloc[t - 19:t + 1].std()
    pd.testing.assert_series_equal(vol.iloc[t], expected, check_names=False)
    assert vol.iloc[:19].isna().all().all()  # fewer than 20 returns: unknown, never filled


def test_target_is_the_same_measure_read_21_sessions_later():
    returns = _returns()
    trailing, future = rr.trailing_volatility(returns), rr.future_volatility(returns)
    t = 40
    pd.testing.assert_series_equal(future.iloc[t], trailing.iloc[t + rr.HORIZON + 1], check_names=False)
    # The target on t only uses returns from t+2 on: none of them is known at t.
    pd.testing.assert_series_equal(future.iloc[t], returns.iloc[t + 2:t + 2 + rr.HORIZON].std(), check_names=False)


def test_baseline_rank_orders_by_volatility_and_puts_missing_last():
    day = pd.DataFrame({"instrument": ["AAA", "BBB", "CCC", "DDD"], "trailing_vol": [0.02, np.nan, 0.05, 0.02]})
    assert nb.baseline_rank(day).tolist() == [2, 4, 1, 3]  # tie: alphabetical order


def test_main_interval_matches_the_project_method():
    values = np.random.default_rng(3).normal(0.05, 0.2, 42)
    assert bb.block_ci(values, 20) == block_bootstrap_ci([values], 20, 5000, 0)


def test_no_wrap_blocks_stay_inside_the_series():
    index = bb.block_index(42, 20, samples=500, wrap=False)
    assert index.min() >= 0 and index.max() <= 41
    # each block of 20 is a run of consecutive days, never jumping from the end to the start
    blocks = index[:, :40].reshape(500, 2, 20)
    assert (np.diff(blocks, axis=2) == 1).all()


def test_sensitivity_reports_every_method():
    out = bb.sensitivity(np.linspace(-0.1, 0.2, 42))
    assert out["days"] == 42 and out["mean"] == pytest.approx(0.05)
    for s in bb.SENSITIVITY:
        low, high = out[s["key"]]
        assert low <= out["mean"] <= high


def test_daily_differences_and_rows_cover_all_comparisons_and_periods():
    dates = pd.to_datetime(["2022-03-14", "2022-03-15", "2022-03-16", "2022-04-18", "2022-04-19", "2022-04-20"])
    rows = []
    for d in dates:
        for i, name in enumerate(["A", "B", "C", "D", "E", "F"]):
            rows.append({"trade_date": d, "instrument": name, "actual_rank": i + 1,
                         "baseline_rank": 6 - i, "price_rank": i + 1})
    table = pd.DataFrame(rows)
    table["period"] = nb.period_of(table["trade_date"])
    stored = {m: [{"date": f"{d:%Y-%m-%d}", "period": p, "scores": {"ndcg_3": [0.7, 0.6]}}
                  for d, p in zip(dates, nb.period_of(pd.Series(dates)), strict=True)]
              for m in ("sentiment", "analysis", "newsOnly")}
    diffs = nb.daily_differences(table, stored)
    assert set(diffs) == {key for key, _ in nb.COMPARISONS}
    assert (diffs["price_vs_baseline"]["development"] > 0).all()  # perfect order beats the reversed one
    assert diffs["analysis_vs_price"]["final_test"] == pytest.approx([-0.1] * 3)
    rows = nb.sensitivity(diffs)
    assert len(rows) == len(nb.COMPARISONS) * len(nb.PERIODS)
    assert all(all(s["key"] in r for s in bb.SENSITIVITY) for r in rows)
