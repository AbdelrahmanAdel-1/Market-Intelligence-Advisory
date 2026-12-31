import numpy as np
import pandas as pd
import pytest

from egx_mi.models import risk_ranker as rr
from egx_mi.models import sentiment_comparison as sc

PRICE = ["p1", "p2"]


def synthetic(n_dates: int = 60, n_companies: int = 6, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2021-01-03", periods=n_dates)
    rows = [{"trade_date": d, "instrument": f"C{c}", "company_id": f"ID{c}"}
            for d in dates for c in range(n_companies)]
    frame = pd.DataFrame(rows)
    level = frame["instrument"].str[1:].astype(int) / n_companies
    frame["p1"] = level + rng.normal(0, 0.1, len(frame))
    frame["p2"] = rng.normal(size=len(frame))
    frame["future_vol"] = level + rng.normal(0, 0.05, len(frame))
    news = rng.random(len(frame)) < 0.2
    for f in sc.SENTIMENT_FEATURES:
        frame[f] = np.where(news, rng.normal(size=len(frame)), np.nan)
    frame["news_intensity"] = np.where(news, np.log1p(1), 0.0)
    frame["had_news"] = news
    return frame


def test_m0_reproduces_frozen_walk_forward():
    frame = synthetic()
    score, _ = sc.walk_forward(frame, PRICE, [], "fixed", first=30)
    assert np.allclose(score, rr.walk_forward_ridge(frame, PRICE, first=30), equal_nan=True, atol=1e-12)


def test_scale_transform_uses_training_rows_and_zeroes_no_news():
    values = pd.DataFrame({"s": [1.0, -1.0, np.nan, 100.0]})
    train = pd.Series([True, True, True, False])
    out = sc.scale_transform(values, train)["s"]
    assert out[2] == 0.0                     # no news -> 0
    assert out[0] == pytest.approx(1.0)      # std of training rows only (1.0), not inflated by the test row
    assert out[3] == sc.CLIP                 # clipped


def test_lone_company_with_negative_news_is_not_ranked_top_by_fixed_transform():
    day = pd.DataFrame({"trade_date": pd.Timestamp("2022-01-02"), "s": [np.nan] * 4 + [-0.9]})
    ranked = sc.rank_transform(day, ["s"])["s"]
    assert ranked.iloc[-1] == 0.5            # the flaw: rank transform puts it on top
    history = pd.DataFrame({"s": [0.5, -0.5]})              # earlier training rows with news
    values = pd.concat([history, day[["s"]]], ignore_index=True)
    train = pd.Series([True, True] + [False] * 5)
    fixed = sc.scale_transform(values, train)["s"].iloc[2:]
    assert fixed.iloc[-1] < 0 and (fixed.iloc[:-1] == 0).all()


def test_rank_by_rank_columns():
    test = pd.DataFrame({"trade_date": pd.Timestamp("2022-01-02"), "instrument": list("ABC"),
                         "company_id": list("abc"), "had_news": [True, False, False],
                         "future_vol": [0.3, 0.2, 0.1], "actual_rank": [1.0, 2.0, 3.0]})
    scores = {"M0": pd.Series([1.0, 3.0, 2.0]), "M6_fixed": pd.Series([3.0, 1.0, 2.0])}
    out = {"test": test, "scores": scores, "summary": {"period": "development"}}
    table = sc.rank_by_rank(out, "M6_fixed").set_index("instrument")
    assert table.loc["A", "rank_M0"] == 3 and table.loc["A", "rank_M6_fixed"] == 1
    assert table.loc["A", "rank_change"] == 2               # moved up two places with sentiment
    assert table.loc["A", "error_price_only"] == 2 and table.loc["A", "error_price_sentiment"] == 0
    assert table.loc["A", "closer"] == "price_sentiment"
    assert table.loc["B", "closer"] == "same"               # rank 1 vs 3, actual 2: both off by one


def test_lambdamart_scores_same_test_rows_and_reports_gain_shares(monkeypatch):
    monkeypatch.setattr(sc, "LGBM_SEEDS", (0, 1))
    frame = synthetic(n_companies=15, seed=2)
    ridge, _ = sc.walk_forward(frame, PRICE, [], "fixed", first=30)
    lgbm, weights = sc.walk_forward(frame, PRICE, sc.SENTIMENT_FEATURES, "fixed", first=30, model="lambdamart")
    assert lgbm.notna().equals(ridge.notna())
    shares = [sum(v for k, v in w.items() if k != "first_test_date") for w in weights]
    assert all(0 <= s <= 1 + 1e-9 for s in shares)


def test_unknown_model_rejected():
    with pytest.raises(ValueError):
        sc.walk_forward(synthetic(), PRICE, [], "fixed", first=30, model="xgb")


def test_sentiment_arms_change_scores_only_through_inputs():
    frame = synthetic(seed=1)
    m0, _ = sc.walk_forward(frame, PRICE, [], "fixed", first=30)
    m6, weights = sc.walk_forward(frame, PRICE, sc.SENTIMENT_FEATURES, "fixed", first=30)
    assert m0.notna().equals(m6.notna())
    assert weights and set(sc.SENTIMENT_FEATURES) <= set(weights[0])
