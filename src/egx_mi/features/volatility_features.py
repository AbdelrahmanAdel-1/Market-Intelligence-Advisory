"""Past-only realized-volatility features for the volatility experiment.

Every value on date t uses daily returns up to and including t. The US-01 target
enters at t+1, so none of these features contain future information.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

VOLATILITY_FEATURES = ["volatility_20d", "rv5", "rv10", "rv5_lag5", "rv5_to_20", "volatility_20d_rank"]
_KEYS = ["instrument", "trade_date"]


def read_qlib_returns(qlib_dir: Path, instruments: list[str], last_date: str) -> pd.DataFrame:
    """Daily close-to-close returns from the local Qlib snapshot, up to ``last_date``."""
    calendar = pd.to_datetime((qlib_dir / "calendars" / "day.txt").read_text(encoding="utf-8").split())
    frames = []
    for name in instruments:
        raw = np.fromfile(qlib_dir / "features" / name.lower() / "close.day.bin", dtype="<f4")
        start = int(raw[0])
        close = pd.Series(raw[1:].astype(float), index=calendar[start:start + len(raw) - 1])
        close = close[close.index <= pd.Timestamp(last_date)]
        frames.append(pd.DataFrame({
            "instrument": name, "trade_date": close.index,
            "qlib_return": close.pct_change(fill_method=None).to_numpy(),
        }))
    return pd.concat(frames, ignore_index=True)


def build_return_history(observed: pd.DataFrame, qlib_returns: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Continuous daily returns; Qlib only fills sessions that no split contains.

    Returns the history and the number of filled rows.
    """
    if observed.duplicated(_KEYS).any():
        raise ValueError("Observed returns must be unique per company and date.")
    start, end = observed["trade_date"].min(), observed["trade_date"].max()
    sessions = qlib_returns[qlib_returns["trade_date"].between(start, end)]
    history = sessions.merge(observed[[*_KEYS, "daily_adjusted_return"]], on=_KEYS, how="outer")
    missing = history["daily_adjusted_return"].isna()
    history["daily_return"] = history["daily_adjusted_return"].fillna(history["qlib_return"])
    if history["daily_return"].isna().any():
        raise ValueError("Some sessions have no return in the splits or in Qlib.")
    history = history.sort_values(_KEYS).reset_index(drop=True)
    return history[[*_KEYS, "daily_return"]], int(missing.sum())


def add_volatility_features(frame: pd.DataFrame, history: pd.DataFrame) -> pd.DataFrame:
    """Add the volatility features to ``frame``; row order and existing columns are kept."""
    past = history.sort_values(_KEYS).copy()
    returns = past.groupby("instrument")["daily_return"]
    past["rv5"] = returns.transform(lambda s: s.rolling(5).std())
    past["rv10"] = returns.transform(lambda s: s.rolling(10).std())
    past["rv5_lag5"] = past.groupby("instrument")["rv5"].shift(5)
    out = frame.merge(past.drop(columns="daily_return"), on=_KEYS, how="left", validate="one_to_one").copy()
    out["rv5_to_20"] = out["rv5"] / out["volatility_20d"].where(out["volatility_20d"] > 0)
    out["volatility_20d_rank"] = out.groupby("trade_date")["volatility_20d"].rank(pct=True)
    return out
