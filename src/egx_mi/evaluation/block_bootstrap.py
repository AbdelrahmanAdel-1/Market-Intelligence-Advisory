"""Block bootstrap intervals for a mean of daily values, with the block length and wrap-around as options.

The main method of the project is ``egx_mi.models.ridge_compat.block_bootstrap_ci``: blocks of 20
consecutive days (the target horizon), wrapping around the end of the series, 5,000 draws, seed 0,
the 2.5th and 97.5th percentiles of the resampled means. ``block_ci(values, 20)`` gives exactly the
same interval (tested), so the sensitivity versions below differ from it in one setting only:

* the block length (10, 20 or 30 days);
* ``wrap=False``: a moving block bootstrap whose blocks never run past the last day, so the last
  and first days are never treated as neighbours. Each draw still has as many days as the series.
"""
from __future__ import annotations

import numpy as np

SAMPLES = 5000
SEED = 0
MAIN_BLOCK = 20
SENSITIVITY = ({"key": "block_10", "label": "10-day blocks", "block": 10, "wrap": True},
               {"key": "block_20", "label": "20-day blocks (main)", "block": 20, "wrap": True},
               {"key": "block_30", "label": "30-day blocks", "block": 30, "wrap": True},
               {"key": "block_20_no_wrap", "label": "20-day blocks, no wrap-around", "block": 20, "wrap": False})


def block_index(n: int, block: int, samples: int = SAMPLES, seed: int = SEED, wrap: bool = True) -> np.ndarray:
    """(samples, n) positions of resampled days: blocks of ``block`` consecutive days, truncated to n."""
    if n < 1:
        raise ValueError("Need at least one value.")
    rng = np.random.default_rng(seed)
    size = min(block, n)
    blocks = -(-n // size)
    starts = rng.integers(0, n if wrap else n - size + 1, size=(samples, blocks))
    index = (starts[:, :, None] + np.arange(size)).reshape(samples, -1)[:, :n]
    return index % n if wrap else index


def block_ci(values: np.ndarray, block: int = MAIN_BLOCK, samples: int = SAMPLES, seed: int = SEED,
             wrap: bool = True) -> list[float]:
    """95% percentile interval for the mean of ``values`` (one value per consecutive day)."""
    values = np.asarray(values, dtype=float)
    means = values[block_index(len(values), block, samples, seed, wrap)].mean(axis=1)
    return [float(x) for x in np.percentile(means, [2.5, 97.5])]


def sensitivity(values: np.ndarray) -> dict:
    """The mean and every interval of ``SENSITIVITY``; all are reported, none is preferred."""
    values = np.asarray(values, dtype=float)
    out = {"days": len(values), "mean": float(values.mean())}
    for s in SENSITIVITY:
        out[s["key"]] = block_ci(values, s["block"], wrap=s["wrap"])
    return out
