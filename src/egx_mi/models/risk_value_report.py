"""What the frozen risk ranker is worth in practice: red/yellow/green groups and portfolios.

Descriptive only: nothing is tuned here. April-June 2022 was already used by the
one-time final test, so its figures are not a second unseen test.
Run: python -m egx_mi.models.risk_value_report --output-dir NEW_DIR
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from egx_mi.features.volatility_features import read_qlib_returns
from egx_mi.models import risk_ranker as rr
from egx_mi.models.business_criteria_experiment import development_panel
from egx_mi.models.train_ranker import ROOT
from egx_mi.models.volatility_experiment import load_experiment_config, load_rounds

LIGHTS = ("red", "yellow", "green")  # five companies each, red = highest predicted risk
LARGE_FALL = 0.15
SESSIONS_PER_YEAR = 245
PERIODS = {"development": (None, None), "april_june_2022": ("2022-07-31", "2022-04-17")}


def daily_returns(last_date: str | None) -> pd.DataFrame:
    """The same return table the risk ranker uses: split returns first, Qlib for other dates."""
    cfg = load_experiment_config()
    panel = development_panel(load_rounds(cfg)[0])
    keys = {"index": "trade_date", "columns": "instrument"}
    qlib = read_qlib_returns(ROOT / cfg["qlib_dir"], sorted(panel["instrument"].unique()),
                             last_date or cfg["last_price_date"]).pivot(**keys, values="qlib_return")
    return panel.pivot(**keys, values="daily_adjusted_return").combine_first(qlib).loc[qlib.index]


def lights(frame: pd.DataFrame, score: str = "score") -> pd.Series:
    position = frame.groupby("trade_date")[score].rank(ascending=False, method="first") - 1
    return (position // 5).astype(int).map(dict(enumerate(LIGHTS)))


def group_report(frame: pd.DataFrame) -> dict:
    """Large falls (peak to trough within the next 20 sessions) by colour."""
    fell = frame["future_drawdown"] > LARGE_FALL
    colour = lights(frame)
    return {"all_companies": float(fell.mean()),
            **{c: float(fell[colour == c].mean()) for c in LIGHTS},
            "share_of_large_falls_in_red": float(fell[colour == "red"].sum() / fell.sum())}


def overlapping_portfolio(returns: pd.DataFrame, chosen: pd.DataFrame, horizon: int = rr.HORIZON) -> pd.Series:
    """Daily return when an equal-weight basket is bought every date and held ``horizon`` sessions.

    ``chosen`` is a date x company boolean table. A basket chosen on t enters at the close of t+1.
    """
    total, baskets = np.zeros(len(returns)), np.zeros(len(returns))
    for date, row in chosen.iterrows():
        start = returns.index.get_loc(date) + 2
        window = returns.iloc[start:start + horizon].loc[:, row[row].index]
        total[start:start + horizon] += window.mean(axis=1).to_numpy()
        baskets[start:start + horizon] += 1
    held = baskets > 0
    return pd.Series(total[held] / baskets[held], index=returns.index[held])


def portfolio_stats(daily: pd.Series) -> dict:
    value = (1 + daily).cumprod()
    peak = np.maximum(value.cummax(), 1.0)
    return {"yearly_volatility": float(daily.std() * np.sqrt(SESSIONS_PER_YEAR)),
            "worst_fall": float((1 - value / peak).max()), "total_return": float(value.iloc[-1] - 1)}


def period_report(last_date: str | None, start: str | None) -> dict:
    frame, features = rr.build_frame(last_date=last_date)
    dates = np.sort(frame["trade_date"].unique())
    first = rr.FIRST_TEST_DATE if start is None else int(np.searchsorted(dates, np.datetime64(pd.Timestamp(start))))
    frame["score"] = rr.walk_forward_ridge(frame, features, first=first)
    frame = frame[frame["score"].notna()].copy()
    frame["light"] = lights(frame)
    returns = daily_returns(last_date)
    table = frame.pivot(index="trade_date", columns="instrument", values="light")
    baskets = {"all_15": table.notna(), "without_red": table != "red", **{c: table == c for c in LIGHTS}}
    return {"dates": len(table), "large_fall_rate": group_report(frame),
            "portfolios": {n: portfolio_stats(overlapping_portfolio(returns, c)) for n, c in baskets.items()}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    output_dir = parser.parse_args().output_dir
    if output_dir.exists():
        raise FileExistsError(f"{output_dir} already exists; choose a new --output-dir.")
    report = {name: period_report(*period) for name, period in PERIODS.items()}
    output_dir.mkdir(parents=True)
    (output_dir / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
