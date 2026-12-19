import numpy as np
import pandas as pd
import pytest

from egx_mi.models import risk_ranker as rr


def _returns(days=130, seed=0, spread=True):
    rng = np.random.default_rng(seed)
    scale = np.linspace(0.005, 0.05, 15) if spread else np.full(15, 0.02)
    return pd.DataFrame(rng.normal(size=(days, 15)) * scale, index=pd.bdate_range("2021-08-02", periods=days),
                        columns=[f"S{i:02d}" for i in range(15)])


def _frame(returns):
    tables = rr.past_features(returns, returns.abs(), returns.abs() + 1)
    frame = rr.to_long({**tables, "future_vol": rr.future_volatility(returns),
                        "future_drawdown": rr.future_drawdown(returns)}, returns.index)
    return frame.dropna(subset=["future_vol"]).reset_index(drop=True), list(tables)


def test_features_use_only_the_past():
    returns = _returns()
    changed = returns.copy()
    changed.iloc[81:] = 0.5
    before = rr.past_features(returns, returns.abs(), returns.abs())
    after = rr.past_features(changed, changed.abs(), changed.abs())
    for name in before:
        pd.testing.assert_frame_equal(before[name].iloc[:81], after[name].iloc[:81])


def test_targets_use_exactly_the_future_window():
    returns = _returns()
    expected = returns.iloc[52:72]
    pd.testing.assert_series_equal(rr.future_volatility(returns).iloc[50], expected.std(), check_names=False)
    path = np.vstack([np.ones(15), (1 + expected).cumprod()])
    by_hand = max(1 - path[j, 3] / path[i, 3] for i in range(21) for j in range(i, 21))
    assert rr.future_drawdown(returns).iloc[50, 3] == pytest.approx(by_hand)


def test_predictions_ignore_targets_that_have_not_matured():
    frame, features = _frame(_returns())
    dates = np.sort(frame["trade_date"].unique())
    first = frame["trade_date"].isin(dates[60:68])
    changed = frame.copy()
    # The first block is predicted at date 60, so targets from date 39 on are still unknown.
    late = changed["trade_date"] >= dates[39]
    changed.loc[late, "future_vol"] = np.random.default_rng(1).random(late.sum())
    a, b = (rr.walk_forward_ridge(f, features)[first] for f in (frame, changed))
    pd.testing.assert_series_equal(a, b)


def test_finds_real_risk_differences_but_not_noise():
    def score(spread):
        values = []
        for seed in range(6):
            frame, features = _frame(_returns(seed=seed, spread=spread))
            report = rr.evaluate(frame, {"risk_ranker": rr.walk_forward_ridge(frame, features)})
            values.append(report["scores"]["risk_ranker"]["ndcg_at_3"])
        return np.mean(values)
    assert score(True) > 0.6
    assert score(False) == pytest.approx(0.347, abs=0.12)


def test_existing_output_is_not_overwritten(tmp_path, monkeypatch):
    monkeypatch.setattr(rr, "build_frame", lambda: pytest.fail("data was read"))
    with pytest.raises(FileExistsError):
        rr.run(tmp_path)


def test_final_test_cannot_run_twice_or_after_changes(tmp_path, monkeypatch):
    from egx_mi.models import risk_ranker_final_test as final
    monkeypatch.setattr(final, "OUTPUT", tmp_path)
    monkeypatch.setattr(final, "final_report", lambda *a: {"ok": True})
    monkeypatch.setattr("sys.argv", ["x", "--freeze"])
    final.main()
    monkeypatch.setattr("sys.argv", ["x", "--run-once"])
    hashes = final.frozen_hashes()
    with monkeypatch.context() as m:
        m.setattr(final, "frozen_hashes", lambda: {**hashes, "changed": "1"})
        with pytest.raises(RuntimeError, match="changed"):
            final.main()
    final.main()
    with pytest.raises(FileExistsError):
        final.main()
