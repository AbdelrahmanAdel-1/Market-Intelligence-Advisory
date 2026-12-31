"""Shared, dependency-light helpers for the frozen Ridge risk-ranking workflow."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from egx_mi.config import ROOT
from egx_mi.evaluation.ranking_metrics import ndcg_at_k

FIRST_TEST_DATE = 60
STEP = 8
PURGE = 21
EXPERIMENT_CONFIG = ROOT / "config" / "volatility_experiment.yaml"
SPLIT_DIR = ROOT / "data" / "processed" / "ranking" / "splits"


def walk_forward_blocks(n_dates: int, first: int = FIRST_TEST_DATE, purge: int = PURGE,
                        step: int = STEP) -> list[tuple[slice, slice]]:
    """Return the existing purged, expanding walk-forward date blocks."""
    return [(slice(0, i - purge), slice(i, min(i + step, n_dates)))
            for i in range(first, n_dates, step)]


def development_panel(data: dict) -> pd.DataFrame:
    """Build the development panel without loading the LightGBM training module."""
    panel = pd.concat(data.values(), ignore_index=True)
    keys = ["trade_date", "instrument"]
    if panel.groupby(keys)["relevance_grade"].nunique().max() != 1:
        raise ValueError("A company-date has different labels in different rounds.")
    return panel.drop_duplicates(keys).sort_values(keys).reset_index(drop=True).copy()


def daily_metrics(frame: pd.DataFrame, score) -> pd.DataFrame:
    """NDCG@3 and RankIC per date, matching the existing implementation."""
    rows = []
    columns = ["trade_date", "relevance_grade", "risk_adjusted_return"]
    scored = frame[columns].assign(_score=np.asarray(score, dtype=float))
    for date, group in scored.groupby("trade_date", sort=True):
        constant = group["_score"].nunique() < 2
        rows.append({
            "trade_date": date,
            "ndcg_at_3": ndcg_at_k(group["relevance_grade"], group["_score"], [len(group)], 3),
            "rank_ic": np.nan if constant else
            group["_score"].rank().corr(group["risk_adjusted_return"].rank()),
        })
    return pd.DataFrame(rows)


def block_bootstrap_ci(by_round: list[np.ndarray], block: int, samples: int, seed: int) -> list[float]:
    """95% interval for a mean using the existing circular block bootstrap."""
    rng = np.random.default_rng(seed)
    totals, count = np.zeros(samples), 0
    for values in by_round:
        n = len(values)
        size = min(block, n)
        starts = rng.integers(0, n, size=(samples, -(-n // size)))
        index = (starts[:, :, None] + np.arange(size)).reshape(samples, -1)[:, :n] % n
        totals += values[index].sum(axis=1)
        count += n
    return [float(x) for x in np.percentile(totals / count, [2.5, 97.5])]


def expected_random_ndcg(frame: pd.DataFrame, k: int = 3) -> float:
    """Exact expected random-order NDCG, matching the existing implementation."""
    discount = 1 / np.log2(np.arange(2, k + 2))
    values = []
    for _, group in frame.groupby("trade_date"):
        gain = np.exp2(group["relevance_grade"].to_numpy()) - 1
        values.append(gain.mean() * discount.sum() / (np.sort(gain)[::-1][:k] * discount).sum())
    return float(np.mean(values))


def load_ridge_config(path: Path = EXPERIMENT_CONFIG) -> dict:
    """Load the existing volatility config with its development-round guard."""
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    rounds = cfg["development_rounds"]
    if not rounds or not set(rounds) <= {1, 2, 3, 4}:
        raise ValueError("This experiment may only use development rounds 1-4.")
    return cfg


def load_ridge_rounds(cfg: dict, split_dir: Path = SPLIT_DIR) -> tuple[dict, list[str], int]:
    """Load only the development CSVs needed to construct the official panel."""
    data = {}
    for number in cfg["development_rounds"]:
        for segment in ("train", "validation"):
            frame = pd.read_csv(split_dir / f"round_{number}" / f"{segment}.csv")
            frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="raise").dt.normalize()
            frame["instrument"] = frame["instrument"].astype(str)
            frame = frame.sort_values(["trade_date", "instrument"], kind="mergesort").reset_index(drop=True)
            data[number, segment] = frame
    return data, [], 0
