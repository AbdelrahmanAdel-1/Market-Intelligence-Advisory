import numpy as np
import pandas as pd
import pytest

# Needs the risk ranker (scikit-learn): runs in the quant CI job, skipped in core.
pytest.importorskip("sklearn")

from egx_mi.evaluation import news_residuals as nr
from egx_mi.features.sentiment_features import SENTIMENT_FEATURES


def synthetic(n_dates: int = 120, n_companies: int = 15, effect: float = 0.0, seed: int = 0) -> pd.DataFrame:
    """Company-days with random Quant scores and outcomes; news days push the outcome up by ``effect``."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2022-01-03", periods=n_dates)
    frame = pd.DataFrame([(d, f"C{c:02d}") for d in dates for c in range(n_companies)],
                         columns=["trade_date", "instrument"])
    n = len(frame)
    frame["score"] = rng.normal(size=n)
    had = rng.random(n) < 0.4
    tone = np.where(had, rng.uniform(-1, 1, n), np.nan)
    frame["news_intensity"] = np.where(had, np.log1p(rng.integers(1, 4, n)), 0.0)
    frame["net_sentiment"] = tone
    frame["negative_sentiment"] = np.where(had, (1 - tone) / 2, np.nan)
    for name in ("sentiment_dispersion", "sentiment_trend", "sentiment_shock"):
        frame[name] = np.where(had, rng.normal(size=n), np.nan)
    frame["future_vol"] = frame["score"] + rng.normal(size=n) + effect * had
    frame["news_class"] = nr.classify_news(frame)
    frame["period"] = "development"
    return nr.add_residuals(frame, {20: "future_vol"})


def test_residual_sign_and_within_day_sum():
    frame = pd.DataFrame({"trade_date": ["d"] * 3, "instrument": list("abc"),
                          "score": [3.0, 2.0, 1.0], "future_vol": [1.0, 2.0, 3.0]})
    out = nr.add_residuals(frame, {20: "future_vol"})
    # a was predicted riskiest (rank 1) but ended calmest (rank 3): two places calmer than Quant said.
    assert out["resid_20"].tolist() == [-2.0, 0.0, 2.0]
    assert out.groupby("trade_date")["resid_20"].sum().eq(0).all()


def test_incomplete_dates_get_no_residual():
    frame = pd.DataFrame({"trade_date": ["d1", "d1", "d2", "d2"], "instrument": list("abab"),
                          "score": [1.0, 2.0, 1.0, 2.0], "future_vol": [1.0, 2.0, np.nan, 2.0]})
    out = nr.add_residuals(frame, {20: "future_vol"})
    assert out.loc[out["trade_date"] == "d2", "resid_20"].isna().all()
    assert out.loc[out["trade_date"] == "d1", "resid_20"].notna().all()


def test_classify_news():
    frame = pd.DataFrame({"news_intensity": [0.0, 0.7, 0.7, 0.7, np.nan],
                          "net_sentiment": [np.nan, -0.5, 0.6, 0.1, np.nan]})
    assert nr.classify_news(frame).tolist() == ["none", "negative", "positive", "mixed_neutral", "none"]


def test_bootstrap_index_shape_and_range():
    idx = nr.bootstrap_index(37, 5, samples=50)
    assert idx.shape == (50, 37)
    assert idx.min() >= 0 and idx.max() < 37


def test_group_difference_finds_planted_effect_and_not_noise():
    planted = synthetic(effect=1.5)
    news = planted["news_class"] != "none"
    found = nr.group_difference(planted, "resid_20", news, ~news, block=5)
    assert found["difference"] > 0 and found["ci95"][0] > 0 and found["p_value"] < 0.01

    noise = synthetic(effect=0.0, seed=1)
    news = noise["news_class"] != "none"
    null = nr.group_difference(noise, "resid_20", news, ~news, block=5)
    assert null["ci95"][0] < 0 < null["ci95"][1]


def test_group_difference_empty_group():
    frame = synthetic()
    none = pd.Series(False, index=frame.index)
    out = nr.group_difference(frame, "resid_20", none, ~none, block=5)
    assert out["difference"] is None and out["n_a"] == 0


def test_laya_design_is_demeaned_within_day_and_has_no_missing():
    frame = synthetic()
    x = nr.laya_design(frame)
    assert list(x.columns) == SENTIMENT_FEATURES
    assert not x.isna().any().any()
    assert np.allclose(x.groupby(frame["trade_date"]).sum().to_numpy(), 0)


def test_oos_forecast_only_uses_earlier_dates():
    frame = synthetic(n_dates=80)
    _, base = nr.walk_forward_oos(frame, "resid_20", horizon=5, first=40, step=8)
    dates = np.sort(frame["trade_date"].unique())
    # Changing the residuals of the last block must not change any earlier forecast.
    changed = frame.copy()
    late = changed["trade_date"] >= dates[72]
    changed.loc[late, "resid_20"] = changed.loc[late, "resid_20"] * -5
    _, after = nr.walk_forward_oos(changed, "resid_20", horizon=5, first=40, step=8)
    assert np.allclose(base[~late], after[~late], equal_nan=True)
    assert base[frame["trade_date"] < dates[40]].isna().all()


def test_oos_r2_positive_for_planted_signal_and_not_for_noise():
    planted = synthetic(n_dates=150, effect=2.0)
    _, forecast = nr.walk_forward_oos(planted, "resid_20", horizon=1)
    assert nr.oos_r2(planted, "resid_20", forecast, block=5)["r2"] > 0.02

    noise = synthetic(n_dates=150, effect=0.0, seed=3)
    _, forecast = nr.walk_forward_oos(noise, "resid_20", horizon=1)
    assert nr.oos_r2(noise, "resid_20", forecast, block=5)["r2"] < 0.02


def test_coefficients_point_to_the_planted_feature():
    frame = synthetic(n_dates=150)
    # Negative tone makes the outcome riskier; recompute the residuals with that outcome.
    frame["future_vol"] = frame["future_vol"] - 3.0 * frame["net_sentiment"].fillna(0)
    frame = nr.add_residuals(frame, {20: "future_vol"})
    coef = nr.coefficients(frame, "resid_20", block=5)
    assert coef["net_sentiment"]["places_per_std"] < 0
    assert coef["net_sentiment"]["ci95"][1] < 0


def test_holm():
    adjusted = nr.holm({"a": 0.01, "b": 0.04, "c": 0.03})
    assert adjusted == pytest.approx({"a": 0.03, "c": 0.06, "b": 0.06})


def test_run_refuses_existing_output(tmp_path):
    with pytest.raises(FileExistsError):
        nr.run(tmp_path)


def test_same_rank_difference_removes_a_pure_rank_effect():
    """News only on companies Quant ranks risky, and no news effect at all: the raw difference is
    negative (bounded ranks), the same-rank difference is not."""
    frame = synthetic(n_dates=150, seed=5)
    news = frame["pred_rank"] <= 5
    frame["news_class"] = np.where(news, "negative", "none")
    raw = nr.group_difference(frame, "resid_20", news, ~news, block=5)
    assert raw["ci95"][1] < 0
    # Within one predicted rank only one group exists, so mix the groups randomly inside ranks 4..6.
    rng = np.random.default_rng(0)
    mixed = (frame["pred_rank"].between(4, 6)) & (rng.random(len(frame)) < 0.5)
    news = (frame["pred_rank"] <= 3) | mixed
    controlled = nr.stratified_difference(frame, "resid_20", news, ~news, block=5)
    assert controlled["ci95"][0] < 0 < controlled["ci95"][1]


def test_same_rank_difference_finds_planted_effect():
    frame = synthetic(n_dates=150, effect=1.5, seed=6)
    news = frame["news_class"] != "none"
    out = nr.stratified_difference(frame, "resid_20", news, ~news, block=5)
    assert out["difference"] > 0 and out["ci95"][0] > 0


def test_rank_baseline_forecast_beats_zero_on_a_pure_rank_effect():
    frame = synthetic(n_dates=150, seed=7)
    base, full = nr.walk_forward_oos(frame, "resid_20", horizon=1, rank_baseline=True)
    # Bounded ranks alone make the rank baseline better than zero; Laya adds nothing here.
    assert nr.oos_r2(frame, "resid_20", base, block=5)["r2"] > 0
    assert nr.oos_r2(frame, "resid_20", full, block=5, baseline=base)["r2"] < 0.02
