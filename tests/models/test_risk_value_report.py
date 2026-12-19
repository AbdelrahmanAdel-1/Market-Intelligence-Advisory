import numpy as np
import pandas as pd
import pytest

from egx_mi.models import risk_value_report as rv


def test_lights_give_five_companies_each_with_red_riskiest():
    frame = pd.DataFrame({"trade_date": "2022-01-03", "score": np.arange(15.0),
                          "future_drawdown": np.where(np.arange(15) >= 10, 0.2, 0.0)})
    colour = rv.lights(frame)
    assert colour.tolist() == ["green"] * 5 + ["yellow"] * 5 + ["red"] * 5
    report = rv.group_report(frame)
    assert (report["red"], report["green"], report["share_of_large_falls_in_red"]) == (1.0, 0.0, 1.0)


def test_portfolio_holds_only_chosen_companies_after_entry():
    dates = pd.bdate_range("2022-01-03", periods=8)
    returns = pd.DataFrame({"A": np.arange(8) / 100, "B": 9.0}, index=dates)
    chosen = pd.DataFrame({"A": [True, True], "B": [False, False]}, index=dates[:2])
    daily = rv.overlapping_portfolio(returns, chosen, horizon=3)
    assert daily.index.equals(dates[2:6])  # chosen on day 0, entered on day 1, first return on day 2
    assert daily.to_numpy() == pytest.approx([0.02, 0.03, 0.04, 0.05])


def test_worst_fall_counts_losses_from_the_start():
    stats = rv.portfolio_stats(pd.Series([-0.10, 0.50, -0.20]))
    assert stats["worst_fall"] == pytest.approx(0.20)
    assert rv.portfolio_stats(pd.Series([-0.10, 0.01]))["worst_fall"] == pytest.approx(0.10)
    assert stats["total_return"] == pytest.approx(0.9 * 1.5 * 0.8 - 1)
