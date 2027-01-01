"""Rank the 15 companies by expected risk: volatility over the next 20 sessions.

This is a different target from US-04 (which ranks risk-adjusted return), so the two
NDCG@3 values must not be compared as if one model improved on the other.
Grade 4 = the three companies that turn out most volatile. Development period only.
Run: python -m egx_mi.models.risk_ranker --output-dir NEW_DIR
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from egx_mi.config import ROOT
from egx_mi.features.volatility_features import read_qlib_returns
from egx_mi.models.ridge_compat import (
    block_bootstrap_ci,
    daily_metrics,
    development_panel,
    expected_random_ndcg,
    load_ridge_config,
    load_ridge_rounds,
    walk_forward_blocks,
)

HORIZON = 20
FIRST_TEST_DATE = 60
STEP = 8
ALPHA = 10.0
DRAWDOWN = 0.10


def read_field(qlib_dir: Path, names: list[str], field: str, last_date: str) -> pd.DataFrame:
    calendar = pd.to_datetime((qlib_dir / "calendars" / "day.txt").read_text(encoding="utf-8").split())
    columns = {}
    for name in names:
        raw = np.fromfile(qlib_dir / "features" / name.lower() / f"{field}.day.bin", dtype="<f4")
        start = int(raw[0])
        columns[name] = pd.Series(raw[1:].astype(float), index=calendar[start:start + len(raw) - 1])
    wide = pd.DataFrame(columns)
    return wide[wide.index <= pd.Timestamp(last_date)]


def past_features(returns: pd.DataFrame, high_low: pd.DataFrame, value: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Date x company tables; the value on date t uses data up to and including t."""
    features = {f"vol_{w}": returns.rolling(w, min_periods=max(5, w // 2)).std() for w in (5, 10, 20, 60)}
    features |= {f"range_{w}": high_low.rolling(w, min_periods=5).mean() for w in (5, 20, 60)}
    features["vol_all_history"] = returns.expanding(20).std()
    features["downside_20"] = np.sqrt((returns.clip(upper=0) ** 2).rolling(20).mean())
    features["largest_move_20"] = returns.abs().rolling(20).max()
    features["traded_value_20"] = value.rolling(20).mean()
    return features


def trailing_volatility(returns: pd.DataFrame, horizon: int = HORIZON) -> pd.DataFrame:
    """Std of the last ``horizon`` daily returns up to and including t (returns t-horizon+1 ... t).

    Known at the close of t. The target below is this same quantity, read ``horizon + 1`` sessions
    later, so a ranking by it is the naive "recent volatility persists" baseline.
    """
    return returns.rolling(horizon).std()


def future_volatility(returns: pd.DataFrame, horizon: int = HORIZON) -> pd.DataFrame:
    """Std of the ``horizon`` daily returns after entry at t+1 (returns t+2 ... t+1+horizon)."""
    return trailing_volatility(returns, horizon).shift(-(horizon + 1))


def future_drawdown(returns: pd.DataFrame, horizon: int = HORIZON) -> pd.DataFrame:
    """Largest peak-to-trough fall over the same future window, as a positive fraction."""
    out = pd.DataFrame(np.nan, index=returns.index, columns=returns.columns)
    values = returns.to_numpy()
    for i in range(len(values) - horizon - 1):
        path = np.vstack([np.ones(values.shape[1]), np.cumprod(1 + values[i + 2:i + 2 + horizon], axis=0)])
        out.iloc[i] = (1 - path / np.maximum.accumulate(path)).max(axis=0)
    return out


def to_long(tables: dict[str, pd.DataFrame], dates: pd.DatetimeIndex) -> pd.DataFrame:
    parts = [t.loc[dates].rename_axis(index="trade_date", columns="instrument").unstack().rename(n)
             for n, t in tables.items()]
    return pd.concat(parts, axis=1).reset_index().sort_values(["trade_date", "instrument"], ignore_index=True)


def walk_forward_ridge(frame: pd.DataFrame, features: list[str], horizon: int = HORIZON,
                       alpha: float = ALPHA, first: int = FIRST_TEST_DATE) -> pd.Series:
    """Out-of-sample scores. Training targets end before each test block starts."""
    ranks = frame.groupby("trade_date")[features].rank(pct=True).fillna(0.5) - 0.5
    target = frame.groupby("trade_date")["future_vol"].rank(pct=True)
    dates = np.sort(frame["trade_date"].unique())
    scores = pd.Series(np.nan, index=frame.index)
    for train_at, test_at in walk_forward_blocks(len(dates), first, horizon + 1, STEP):
        train = frame["trade_date"].isin(dates[train_at])
        test = frame["trade_date"].isin(dates[test_at])
        scores[test] = Ridge(alpha=alpha).fit(ranks[train], target[train]).predict(ranks[test])
    return scores


def grade(frame: pd.DataFrame) -> pd.Series:
    """Grades 0-4, three companies each; 4 = most volatile in the future window."""
    return ((frame.groupby("trade_date")["future_vol"].rank(method="first") - 1) // 3).astype(int)


def build_frame(horizon: int = HORIZON, last_date: str | None = None) -> tuple[pd.DataFrame, list[str]]:
    cfg = load_ridge_config()
    panel = development_panel(load_ridge_rounds(cfg)[0])
    names, last = sorted(panel["instrument"].unique()), last_date or cfg["last_price_date"]
    qlib_dir = ROOT / cfg["qlib_dir"]
    qlib = read_qlib_returns(qlib_dir, names, last).pivot(
        index="trade_date", columns="instrument", values="qlib_return")
    official = panel.pivot(index="trade_date", columns="instrument", values="daily_adjusted_return")
    returns = official.combine_first(qlib).loc[qlib.index]
    raw = {f: read_field(qlib_dir, names, f, last) for f in ("high", "low", "close", "volume")}
    features = past_features(returns, np.log(raw["high"] / raw["low"]), raw["close"] * raw["volume"])
    dates = returns.index[returns.index >= panel["trade_date"].min()]
    frame = to_long({**features, "trailing_vol": trailing_volatility(returns, horizon),
                     "future_vol": future_volatility(returns, horizon),
                     "future_drawdown": future_drawdown(returns, horizon)}, dates)
    return frame.dropna(subset=["future_vol"]).reset_index(drop=True), list(features)


def evaluate(frame: pd.DataFrame, scores: dict[str, pd.Series], horizon: int = HORIZON) -> dict:
    keep = scores["risk_ranker"].notna()
    test = frame[keep].assign(relevance_grade=grade(frame)[keep], risk_adjusted_return=frame["future_vol"][keep])
    report = {"test_dates": int(test["trade_date"].nunique()), "first": f"{test['trade_date'].min():%Y-%m-%d}",
              "last": f"{test['trade_date'].max():%Y-%m-%d}", "random_ndcg_at_3": expected_random_ndcg(test),
              "all_companies_drawdown_rate": float((test["future_drawdown"] > DRAWDOWN).mean()), "scores": {}}
    for name, score in scores.items():
        daily = daily_metrics(test, score[keep])
        values = daily["ndcg_at_3"].to_numpy()
        top = test.assign(_s=score[keep]).sort_values(["trade_date", "_s"], ascending=[True, False]) \
            .groupby("trade_date").head(3)
        bottom = test.assign(_s=score[keep]).sort_values(["trade_date", "_s"]).groupby("trade_date").head(3)
        half = len(values) // 2
        report["scores"][name] = {
            "ndcg_at_3": float(values.mean()), "ci95": block_bootstrap_ci([values], horizon, 5000, 0),
            "halves": [float(values[:half].mean()), float(values[half:].mean())],
            "rank_ic": float(daily["rank_ic"].mean()),
            "flagged_in_actual_top3": float((top["relevance_grade"] == 4).mean()),
            "flagged_in_actual_top6": float((top["relevance_grade"] >= 3).mean()),
            "drawdown_rate_riskiest3": float((top["future_drawdown"] > DRAWDOWN).mean()),
            "drawdown_rate_safest3": float((bottom["future_drawdown"] > DRAWDOWN).mean()),
        }
    return report


def run(output_dir: Path) -> dict:
    if output_dir.exists():
        raise FileExistsError(f"{output_dir} already exists; choose a new --output-dir.")
    frame, features = build_frame()
    report = evaluate(frame, {
        "risk_ranker": walk_forward_ridge(frame, features),
        "baseline_vol_20": frame["vol_20"], "baseline_vol_all_history": frame["vol_all_history"],
    })
    output_dir.mkdir(parents=True)
    (output_dir / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    print(json.dumps(run(parser.parse_args().output_dir), indent=1))


if __name__ == "__main__":
    main()
