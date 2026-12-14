"""Ranking metrics for daily cross-sectional relevance grades."""
from __future__ import annotations

import numpy as np


def ndcg_at_k(y_true, y_score, groups, k: int = 3) -> float:
    """Mean NDCG@k across contiguous groups in input order (gain=2^grade-1)."""
    truth = np.asarray(y_true)
    scores = np.asarray(y_score)
    sizes = np.asarray(groups, dtype=int)
    if k <= 0 or truth.ndim != 1 or scores.ndim != 1 or len(truth) != len(scores):
        raise ValueError("Expected equal-length vectors and a positive k.")
    if (sizes <= 0).any() or sizes.sum() != len(truth):
        raise ValueError("Group sizes must be positive and cover every observation.")
    if not np.isfinite(scores).all() or not np.isfinite(truth).all():
        raise ValueError("Labels and scores must be finite.")
    values = []
    offset = 0
    for size in sizes:
        y = truth[offset:offset + size]
        pred = scores[offset:offset + size]
        take = min(k, size)
        discount = 1.0 / np.log2(np.arange(2, take + 2))
        gain = np.exp2(y) - 1.0
        dcg = np.sum(gain[np.argsort(-pred, kind="mergesort")[:take]] * discount)
        ideal = np.sum(np.sort(gain)[::-1][:take] * discount)
        values.append(float(dcg / ideal) if ideal > 0 else 0.0)
        offset += size
    return float(np.mean(values))
