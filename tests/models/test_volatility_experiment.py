import numpy as np
import pandas as pd
import pytest
import yaml

from egx_mi.features.volatility_features import (
    add_volatility_features,
    build_return_history,
)
from egx_mi.models import volatility_experiment as ve


def _history(days=40, names=("AAA", "BBB", "CCC")):
    rng = np.random.default_rng(1)
    dates = pd.bdate_range("2021-08-02", periods=days)
    return pd.DataFrame([
        {"instrument": n, "trade_date": d, "daily_return": rng.normal(0, 0.02)} for n in names for d in dates
    ])


def _frame(history):
    vol = history.groupby("instrument")["daily_return"].transform(lambda s: s.rolling(20).std())
    return history.drop(columns="daily_return").assign(volatility_20d=vol)


def test_features_ignore_future_returns():
    history = _history()
    frame = _frame(history)
    cutoff = history["trade_date"].unique()[30]
    changed = history.copy()
    changed.loc[changed["trade_date"] > cutoff, "daily_return"] = 9.0
    before = add_volatility_features(frame, history)
    after = add_volatility_features(frame, changed)
    past = frame["trade_date"] <= cutoff
    pd.testing.assert_frame_equal(before[past], after[past])
    assert not before[~past]["rv5"].equals(after[~past]["rv5"])


def test_feature_values_do_not_mix_companies():
    history = _history()
    out = add_volatility_features(_frame(history), history).set_index(["instrument", "trade_date"])
    one = history[history["instrument"] == "BBB"]
    day = one["trade_date"].iloc[25]
    assert out.loc[("BBB", day), "rv5"] == pytest.approx(one["daily_return"].iloc[21:26].std())
    assert out.loc[("BBB", day), "rv5_lag5"] == pytest.approx(one["daily_return"].iloc[16:21].std())
    assert out["rv5"].groupby("instrument").head(4).isna().all()


def test_history_fills_only_missing_sessions():
    qlib = _history(5).rename(columns={"daily_return": "qlib_return"})
    gap = qlib["trade_date"].unique()[2]
    observed = qlib[qlib["trade_date"] != gap].drop(columns="qlib_return").assign(daily_adjusted_return=0.5)
    history, filled = build_return_history(observed, qlib)
    assert filled == 3
    is_gap = history["trade_date"] == gap
    assert (history.loc[~is_gap, "daily_return"] == 0.5).all()
    expected = qlib[qlib["trade_date"] == gap]["qlib_return"]
    assert history.loc[is_gap, "daily_return"].to_numpy() == pytest.approx(expected.to_numpy())


@pytest.mark.parametrize("rounds", [[5], [1, 2, 6], []])
def test_lockbox_rounds_are_rejected(tmp_path, rounds):
    cfg = ve.load_experiment_config()
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump({**cfg, "development_rounds": rounds}), encoding="utf-8")
    with pytest.raises(ValueError, match="development rounds"):
        ve.load_experiment_config(path)


def test_existing_output_is_not_overwritten(tmp_path, monkeypatch):
    monkeypatch.setattr(ve, "load_rounds", lambda cfg: pytest.fail("data was read"))
    with pytest.raises(FileExistsError):
        ve.run(tmp_path)


def test_random_ndcg_matches_simulation_and_perfect_score_is_one():
    frame = pd.DataFrame({
        "trade_date": pd.Timestamp("2022-01-03"), "instrument": [f"S{i:02d}" for i in range(15)],
        "relevance_grade": np.repeat(np.arange(5), 3), "risk_adjusted_return": np.arange(15.0),
    })
    rng = np.random.default_rng(0)
    simulated = np.mean([ve.daily_metrics(frame, rng.random(15))["ndcg_at_3"][0] for _ in range(1500)])
    assert ve.expected_random_ndcg(frame) == pytest.approx(simulated, abs=0.03)
    perfect = ve.daily_metrics(frame, np.arange(15))
    assert perfect["ndcg_at_3"][0] == pytest.approx(1) and perfect["rank_ic"][0] == pytest.approx(1)


def test_bootstrap_of_constant_is_constant():
    assert ve.block_bootstrap_ci([np.full(16, 0.2)] * 4, 8, 100, 0) == pytest.approx([0.2, 0.2])


def test_bootstrap_weights_every_date_equally():
    edge_heavy = np.r_[1.0, np.zeros(14), 1.0]
    low, high = ve.block_bootstrap_ci([edge_heavy] * 400, 8, 2000, 0)
    assert (low + high) / 2 == pytest.approx(edge_heavy.mean(), abs=0.005)
