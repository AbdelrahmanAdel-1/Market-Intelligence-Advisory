import numpy as np
import pandas as pd
import pytest

# Needs the risk ranker (scikit-learn): runs in the quant CI job, skipped in core.
pytest.importorskip("sklearn")

from egx_mi.evaluation import news_market as nm


def market(n_dates=120, n_companies=6, seed=0, spike_on=None):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2022-01-02", periods=n_dates)
    rows = []
    for c in range(n_companies):
        for d in dates:
            rows.append({"trade_date": d, "instrument": f"C{c}", "ret": rng.normal(0, 0.01),
                         "range": abs(rng.normal(0.02, 0.003)), "value": abs(rng.normal(1e6, 1e5))})
    m = pd.DataFrame(rows)
    if spike_on is not None:
        m.loc[spike_on(m), "range"] *= 3
    return m


def test_abnormal_measures_use_only_the_past_and_net_out_the_day():
    m = nm.abnormal_measures(market())
    # A change on the last date must not change any earlier day's same-day measure.
    raw = market()
    raw.loc[raw["trade_date"] == raw["trade_date"].max(), "range"] *= 10
    changed = nm.abnormal_measures(raw)
    early = m["trade_date"] < m["trade_date"].max() - pd.Timedelta(days=10)
    assert np.allclose(m.loc[early, "abnormal_range_0"], changed.loc[early, "abnormal_range_0"], equal_nan=True)
    medians = m.groupby("trade_date")["abnormal_range_0"].median().dropna()
    assert np.allclose(medians, 0, atol=1e-12)


def test_reaction_finds_a_planted_news_day_spike():
    rng = np.random.default_rng(1)
    raw = market()
    news = (rng.random(len(raw)) < 0.1) & (raw["instrument"] != "C0")
    raw.loc[news, "range"] *= 2.5
    flags = raw.assign(news=news)[["trade_date", "instrument", "news"]]
    panel = nm.abnormal_measures(raw).merge(flags, on=["trade_date", "instrument"])
    out = nm.reaction_by_group(panel, {"news": panel["news"]}, ~panel["news"])
    same_day = out[0]["measures"]["abnormal_range_0"]
    assert same_day["difference"] > 0.5 and same_day["low"] > 0


def test_find_jumps_one_per_episode():
    dates = pd.bdate_range("2022-01-02", periods=12)
    ranks = pd.DataFrame({"trade_date": dates, "instrument": "A",
                          "pred_rank": [12, 12, 12, 12, 12, 12, 7, 6, 5, 5, 5, 5]})
    jumps = nm.find_jumps(ranks)
    assert len(jumps) == 1 and jumps.loc[0, "trade_date"] == dates[6]


def test_window_news_sums_the_past_week_only():
    dates = pd.bdate_range("2022-01-02", periods=10)
    ranks = pd.DataFrame({"trade_date": dates, "instrument": "A", "pred_rank": 5})
    news = pd.DataFrame({"trade_date": [dates[2]], "instrument": ["A"], "articles": [2]})
    w = nm.window_news(ranks, news).set_index("trade_date")["articles"]
    assert w[dates[1]] == 0 and w[dates[2]] == 2 and w[dates[7]] == 2 and w[dates[8]] == 0


def test_jump_rates_compare_with_the_base_rate():
    dates = pd.bdate_range("2022-01-02", periods=4)
    windows = pd.DataFrame({"trade_date": list(dates) * 2, "instrument": ["A"] * 4 + ["B"] * 4,
                            "articles": [1, 0, 0, 0, 1, 0, 0, 0]})
    jumps = pd.DataFrame({"trade_date": [dates[0], dates[0]], "instrument": ["A", "B"]})
    r = nm.jump_rates(jumps, windows, {"any news": "articles"})[0]
    assert r["jumpRate"] == 1.0 and r["baseRate"] == pytest.approx(0.25)


def test_within_company_correlation_ignores_level_differences():
    weeks = pd.date_range("2022-01-02", periods=40, freq="7D")
    rng = np.random.default_rng(0)
    rows = []
    for c, level in (("A", 0.0), ("B", 5.0)):
        x = rng.normal(size=40)
        rows += [{"instrument": c, "week": w, "x": level + xi, "y": -level + 2 * xi + rng.normal(0, 0.1)} for w, xi in zip(weeks, x)]
    r = nm.within_company_correlation(pd.DataFrame(rows), "x", "y")
    assert r["r"] > 0.95 and r["low"] > 0.9


def test_screening_flags():
    w = pd.DataFrame({"articles": [10, 2, 0], "negative_articles": [7, 2, 0], "net_sentiment": [-0.5, -0.9, np.nan],
                      "pending_events": [0, 4, 0], "positive_strong": [0, 0, 3], "risk_signals": [1, 0, 0]})
    s = nm.screening(w)
    assert s["flag_negative"].tolist() == [True, False, False]   # 2 articles is too few to call a concentration
    assert s["flag_pending"].tolist() == [False, True, False]
    assert s["flag_positive"].tolist() == [False, False, True]
    assert np.isnan(s.loc[2, "negative_share"])
