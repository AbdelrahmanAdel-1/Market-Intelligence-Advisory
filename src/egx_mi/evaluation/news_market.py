"""Phase 2 and 3 analyses of the News analysis layer: how extracted news relates to the market.

All are associations over the POC window (15 companies), not causal claims. Baselines use only
data up to the day before, comparisons are against no-news company-days, and 95% intervals come
from a circular block bootstrap of dates (company-days on one date are not independent).

* market_panel / abnormal measures: daily return, high-low range and traded value, each made
  abnormal against the company's own recent history and that day's cross-section.
* reaction_by_group: market reaction on the news day and after, per news group (Laya tone, or
  LLM event type).
* risk_jumps: large moves up the risk ranking, and whether news came in the week before.
* news_volatility: weekly news activity against weekly volatility, within each company.
* llm_residual_tests: the residual diagnostic of news_residuals with LLM event features.
* screening: rule-based flags from the latest window; no new model, no new ranking.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from egx_mi.evaluation import news_residuals as nr

MEASURES = {
    "abnormal_range_0": "Price range, news day",
    "abnormal_range_1": "Price range, next session",
    "abnormal_range_5": "Price range, next 5 sessions",
    "abnormal_move_0": "Size of the move, news day",
    "abnormal_return_1": "Return, next session",
    "abnormal_volume_0": "Traded value, news day",
}
JUMP_PLACES = 4       # moved at least this many places riskier ...
JUMP_SESSIONS = 5     # ... within this many sessions
WINDOW = 20           # screening window, sessions
FLAGS = {"negative_share": 0.6, "negative_min_articles": 5, "pending": 3, "positive_strong": 3, "strong": 0.5}


# ---------------------------------------------------------------- market panel

def load_market(last_date: str) -> pd.DataFrame:
    """Daily return, log(high/low) and traded value for the 15 POC companies, long format."""
    from egx_mi.config import ROOT
    from egx_mi.features.volatility_features import read_qlib_returns
    from egx_mi.models import risk_ranker as rr
    from egx_mi.models.business_criteria_experiment import development_panel
    from egx_mi.models.volatility_experiment import load_experiment_config, load_rounds

    cfg = load_experiment_config()
    panel = development_panel(load_rounds(cfg)[0])
    names, qlib_dir = sorted(panel["instrument"].unique()), ROOT / cfg["qlib_dir"]
    qlib = read_qlib_returns(qlib_dir, names, last_date).pivot(index="trade_date", columns="instrument", values="qlib_return")
    official = panel.pivot(index="trade_date", columns="instrument", values="daily_adjusted_return")
    returns = official.combine_first(qlib).loc[qlib.index]
    raw = {f: rr.read_field(qlib_dir, names, f, last_date) for f in ("high", "low", "close", "volume")}
    wide = {"ret": returns, "range": np.log(raw["high"] / raw["low"]), "value": raw["close"] * raw["volume"]}
    long = [t.rename_axis(index="trade_date", columns="instrument").stack(dropna=False).rename(n) for n, t in wide.items()]
    return pd.concat(long, axis=1).reset_index()


def abnormal_measures(market: pd.DataFrame) -> pd.DataFrame:
    """Add the MEASURES columns. Baselines end the day before; each is net of that day's cross-sectional median."""
    m = market.sort_values(["instrument", "trade_date"]).copy()
    by = m.groupby("instrument")
    range60 = by["range"].transform(lambda s: s.rolling(60, min_periods=20).mean().shift(1))
    value20 = by["value"].transform(lambda s: s.rolling(20, min_periods=10).mean().shift(1))
    next1 = by["range"].shift(-1)
    next5 = by["range"].transform(lambda s: s.rolling(5).mean().shift(-5))
    with np.errstate(divide="ignore", invalid="ignore"):
        m["abnormal_range_0"] = np.log(m["range"] / range60)
        m["abnormal_range_1"] = np.log(next1 / range60)
        m["abnormal_range_5"] = np.log(next5 / range60)
        m["abnormal_volume_0"] = np.log(m["value"] / value20)
    m["abnormal_return_0"] = m["ret"]
    m["abnormal_return_1"] = by["ret"].shift(-1)
    m = m.replace([np.inf, -np.inf], np.nan)
    day = m.groupby("trade_date")
    for col in ("abnormal_range_0", "abnormal_range_1", "abnormal_range_5", "abnormal_volume_0",
                "abnormal_return_0", "abnormal_return_1"):
        m[col] = m[col] - day[col].transform("median")
    m["abnormal_move_0"] = m["abnormal_return_0"].abs() - m.groupby("trade_date")["abnormal_return_0"].transform(
        lambda s: s.abs().median())
    return m.sort_values(["trade_date", "instrument"], ignore_index=True)


# ---------------------------------------------------------------- reaction

def reaction_by_group(panel: pd.DataFrame, groups: dict[str, pd.Series], baseline: pd.Series,
                      block: int = 5) -> list[dict]:
    """For each group: its size and, per measure, its mean minus the baseline mean, with a CI."""
    out = []
    for name, mask in groups.items():
        row = {"group": name, "companyDays": int(mask.sum()), "measures": {}}
        for col in MEASURES:
            r = nr.group_difference(panel, col, mask, baseline, block)
            row["measures"][col] = {"difference": r["difference"], "low": r["ci95"][0] if r["ci95"] else None,
                                    "high": r["ci95"][1] if r["ci95"] else None, "p": r["p_value"], "n": r["n_a"]}
        out.append(row)
    return out


# ---------------------------------------------------------------- risk jumps

def find_jumps(ranks: pd.DataFrame, places: int = JUMP_PLACES, sessions: int = JUMP_SESSIONS) -> pd.DataFrame:
    """Company-days where the predicted rank moved >= ``places`` riskier over ``sessions``; one per episode."""
    r = ranks.sort_values(["instrument", "trade_date"]).copy()
    r["rank_before"] = r.groupby("instrument")["pred_rank"].shift(sessions)
    r["jump"] = (r["rank_before"] - r["pred_rank"]) >= places
    rows, last = [], {}
    dates = {d: i for i, d in enumerate(np.sort(r["trade_date"].unique()))}
    for row in r[r["jump"]].itertuples():
        i = dates[row.trade_date]
        if row.instrument in last and i - last[row.instrument] <= sessions:
            continue
        last[row.instrument] = i
        rows.append(row)
    return pd.DataFrame(rows).drop(columns=["Index", "jump"], errors="ignore").reset_index(drop=True)


def window_news(ranks: pd.DataFrame, news: pd.DataFrame, sessions: int = JUMP_SESSIONS) -> pd.DataFrame:
    """For every company-day: news in the window t-sessions .. t (counts summed over the window)."""
    cols = [c for c in news.columns if c not in ("trade_date", "instrument")]
    base = ranks[["trade_date", "instrument"]].merge(news, on=["trade_date", "instrument"], how="left").fillna({c: 0 for c in cols})
    base = base.sort_values(["instrument", "trade_date"])
    rolled = base.groupby("instrument")[cols].transform(lambda s: s.rolling(sessions + 1, min_periods=1).sum())
    return pd.concat([base[["trade_date", "instrument"]], rolled], axis=1)


def jump_rates(jumps: pd.DataFrame, windows: pd.DataFrame, conditions: dict[str, str], seed: int = 0) -> list[dict]:
    """Share of jumps vs of all company-days whose window meets each condition (column > 0)."""
    keyed = windows.set_index(["trade_date", "instrument"])
    at_jumps = keyed.loc[list(zip(jumps["trade_date"], jumps["instrument"]))]
    rng = np.random.default_rng(seed)
    out = []
    for name, column in conditions.items():
        hit = (at_jumps[column] > 0).to_numpy()
        base = float((keyed[column] > 0).mean())
        draws = hit[rng.integers(0, len(hit), size=(5000, len(hit)))].mean(axis=1) if len(hit) else np.array([np.nan])
        out.append({"condition": name, "jumps": int(len(hit)), "jumpRate": float(hit.mean()) if len(hit) else None,
                    "low": float(np.percentile(draws, 2.5)), "high": float(np.percentile(draws, 97.5)), "baseRate": base})
    return out


# ---------------------------------------------------------------- news and volatility

def weekly_panel(market: pd.DataFrame, news: pd.DataFrame) -> pd.DataFrame:
    """Per company-week: realised volatility, mean range and news activity (weeks start Sunday, EGX)."""
    m = market.merge(news, on=["trade_date", "instrument"], how="left")
    m["week"] = m["trade_date"].dt.to_period("W-SAT").dt.start_time
    weekly = m.groupby(["instrument", "week"]).agg(
        volatility=("ret", "std"), mean_range=("range", "mean"), sessions=("ret", "count"),
        articles=("articles", "sum"), negative=("negative_articles", "sum"), events=("events", "sum"),
        risk_signals=("risk_signals", "sum"),
        net_sum=("net_sum", "sum")).reset_index()
    weekly = weekly[weekly["sessions"] >= 3].copy()
    weekly["net_sentiment"] = np.where(weekly["articles"] > 0, weekly["net_sum"] / weekly["articles"].where(weekly["articles"] > 0), np.nan)
    weekly["negative_share"] = np.where(weekly["articles"] > 0, weekly["negative"] / weekly["articles"].where(weekly["articles"] > 0), np.nan)
    weekly["next_volatility"] = weekly.groupby("instrument")["volatility"].shift(-1)
    return weekly.drop(columns="net_sum")


def within_company_correlation(weekly: pd.DataFrame, x: str, y: str, transform=None,
                               samples: int = 5000, seed: int = 0) -> dict:
    """Pearson correlation of x and y after removing each company's mean; CI resamples whole weeks."""
    part = weekly[["instrument", "week", x, y]].dropna()
    if transform is not None:
        part = part.assign(**{x: transform(part[x])})
    demeaned = part[[x, y]] - part.groupby("instrument")[[x, y]].transform("mean")
    part = part.assign(_x=demeaned[x], _y=demeaned[y])
    weeks = np.sort(part["week"].unique())
    if len(part) < 10:
        return {"r": None, "low": None, "high": None, "n": int(len(part))}
    stats = part.assign(xy=part["_x"] * part["_y"], xx=part["_x"] ** 2, yy=part["_y"] ** 2) \
        .groupby("week")[["xy", "xx", "yy"]].sum().reindex(weeks).to_numpy()
    total = stats.sum(axis=0)
    idx = nr.bootstrap_index(len(weeks), 4, samples, seed)
    boot = stats[idx].sum(axis=1)
    draws = boot[:, 0] / np.sqrt(boot[:, 1] * boot[:, 2])
    return {"r": float(total[0] / np.sqrt(total[1] * total[2])), "low": float(np.nanpercentile(draws, 2.5)),
            "high": float(np.nanpercentile(draws, 97.5)), "n": int(len(part))}


# ---------------------------------------------------------------- residuals with LLM features

def llm_residual_tests(frame: pd.DataFrame, events: pd.DataFrame) -> list[dict]:
    """Same-rank residual differences for LLM event days, as in news_residuals (positive = riskier than Quant said)."""
    f = frame.merge(events, on=["company_id", "trade_date"], how="left")
    has_event = f["event_count"].fillna(0) > 0
    news = f["news_class"] != "none"
    risk = f["risk_signals"].fillna(0) > 0
    pending = f["pending_events"].fillna(0) > 0
    out = []
    for h in nr.HORIZONS:
        resid, block = f"resid_{h}", max(5, h)
        for name, a, b in (("Event day vs no news", has_event, ~news),
                           ("Risk-signal day vs other news days", risk, news & ~risk),
                           ("Pending event vs other news days", pending, news & ~pending)):
            r = nr.stratified_difference(f, resid, a, b, block)
            out.append({"sessions": h, "test": name, "difference": r["difference"],
                        "low": r["ci95"][0] if r["ci95"] else None, "high": r["ci95"][1] if r["ci95"] else None,
                        "p": r["p_value"], "nA": r["n_a"], "nB": r["n_b"]})
    return out


# ---------------------------------------------------------------- screening

def screening(window: pd.DataFrame) -> pd.DataFrame:
    """Rule-based flags from one window of company news. ``window`` columns per company:
    articles, negative_articles, net_sentiment, pending_events, positive_strong, risk_signals."""
    s = window.copy()
    s["negative_share"] = np.where(s["articles"] > 0, s["negative_articles"] / s["articles"].where(s["articles"] > 0), np.nan)
    s["flag_negative"] = (s["articles"] >= FLAGS["negative_min_articles"]) & (s["negative_share"] >= FLAGS["negative_share"])
    s["flag_pending"] = s["pending_events"] >= FLAGS["pending"]
    s["flag_positive"] = s["positive_strong"] >= FLAGS["positive_strong"]
    return s
