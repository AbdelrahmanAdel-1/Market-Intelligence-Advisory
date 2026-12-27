"""Every ranking metric the dashboard offers, scored from predicted and actual ranks.

One day is a list of companies, each with the rank a model gave it (1 = riskiest expected) and its
actual rank once the outcome is known (1 = largest realised volatility). From those two columns
alone this module scores the day on every metric, so the comparison experiment and the daily
rankings are measured the same way:

    ndcg_3, ndcg_5, ndcg_10, ndcg_15  graded NDCG@k, the gain and grades of the experiments
    hits_3, hits_5                    share of the actual top k found in the model's top k
    rank_ic                           Spearman correlation of the two orders
    rank_error                        average places between the two ranks (lower is better)

Grades follow ``risk_ranker.grade``: 0-4, three companies each, 4 = most volatile, so the NDCG
values equal the experiments' for the same days.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from egx_mi.evaluation.ranking_metrics import ndcg_at_k

METRICS: tuple[str, ...] = ("ndcg_3", "ndcg_5", "ndcg_10", "ndcg_15", "hits_3", "hits_5", "rank_ic", "rank_error")
LOWER_IS_BETTER = frozenset({"rank_error"})
COMPANIES_PER_GRADE = 3


def grades(actual_rank: np.ndarray) -> np.ndarray:
    """0-4 from the actual rank (1 = most volatile), three companies a grade."""
    n = len(actual_rank)
    return (n - np.asarray(actual_rank, dtype=int)) // COMPANIES_PER_GRADE


def day_scores(predicted_rank, actual_rank) -> dict[str, float]:
    """All metrics for one day. Both inputs are ranks 1..n over the same companies."""
    pred, actual = np.asarray(predicted_rank, dtype=float), np.asarray(actual_rank, dtype=float)
    if len(pred) != len(actual) or len(pred) < 2:
        raise ValueError("Expected two rank vectors of equal length, at least 2 companies.")
    grade, score = grades(actual), -pred
    out = {f"ndcg_{k}": ndcg_at_k(grade, score, [len(pred)], k) for k in (3, 5, 10, 15)}
    for k in (3, 5):
        out[f"hits_{k}"] = float(((pred <= k) & (actual <= k)).sum() / k)
    out["rank_ic"] = float(np.corrcoef(pred, actual)[0, 1])  # ranks already, so Pearson = Spearman
    out["rank_error"] = float(np.abs(pred - actual).mean())
    return out


def random_scores(n: int) -> dict[str, float]:
    """What a random order scores on average, for n companies: the floor every model must beat."""
    gain = np.exp2(grades(np.arange(1, n + 1))) - 1
    out = {}
    for k in (3, 5, 10, 15):
        take = min(k, n)
        discount = 1 / np.log2(np.arange(2, take + 2))
        out[f"ndcg_{k}"] = float(gain.mean() * discount.sum() / (np.sort(gain)[::-1][:take] * discount).sum())
    for k in (3, 5):
        out[f"hits_{k}"] = k / n
    out["rank_ic"] = 0.0
    out["rank_error"] = (n * n - 1) / (3 * n)  # expected |i - j| for a random permutation
    return out


def daily_table(frame: pd.DataFrame, predicted: str, actual: str = "actual_rank",
                date: str = "trade_date") -> pd.DataFrame:
    """One row per day with every metric; a day is scored only once every outcome in it is known."""
    rows = {d: day_scores(g[predicted].to_numpy(), g[actual].to_numpy())
            for d, g in frame.groupby(date, sort=True) if len(g) >= 2 and g[actual].notna().all()}
    return pd.DataFrame.from_dict(rows, orient="index", columns=list(METRICS))


def better(metric: str, a: float, b: float, eps: float = 1e-12) -> int:
    """+1 if a beats b on this metric, -1 if b beats a, 0 if equal."""
    d = (a - b) if metric not in LOWER_IS_BETTER else (b - a)
    return 0 if abs(d) <= eps else (1 if d > 0 else -1)
