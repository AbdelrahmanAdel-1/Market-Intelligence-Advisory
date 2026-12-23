"""Daily ranked lists and ranking-quality metrics for LambdaMART predictions.

Pure pandas/NumPy so it runs without LightGBM. Each trade date is one ranking
group of the 15 selected companies; metrics are computed per date and then
summarized per walk-forward round.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from egx_mi.evaluation.ranking_metrics import ndcg_at_k

GROUP_SIZE = 15
TOP_N = 3
NDCG_CUTOFFS = (3, 5, 10)
SCORE_COLUMN = "predicted_score"
LABEL_COLUMN = "relevance_grade"
TARGET_COLUMN = "risk_adjusted_return"
RETURN_COLUMN = "forward_return_5d"
NDCG_TOLERANCE = 1e-12

# Daily metric columns summarized with mean/std/t-stat/positive share.
CORRELATION_COLUMNS = ("ic", "rank_ic", "ic_return", "rank_ic_return")
SPREAD_COLUMNS = ("spread_target", "spread_return", "spread_target_tie_aware", "spread_return_tie_aware")


def rank_daily(frame: pd.DataFrame, score_column: str = SCORE_COLUMN) -> pd.DataFrame:
    """Rank every complete daily group by predicted score (1 = strongest).

    Ties are broken by instrument ascending, which matches the stable ordering
    ``ndcg_at_k`` applies to rows sorted by (trade_date, instrument).
    """
    missing = {"trade_date", "instrument", score_column} - set(frame.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")
    if frame.empty:
        raise ValueError("No observations to rank.")
    ranked = frame.copy()
    ranked["trade_date"] = pd.to_datetime(ranked["trade_date"], errors="raise").dt.normalize()
    ranked["instrument"] = ranked["instrument"].astype(str)
    scores = pd.to_numeric(ranked[score_column], errors="raise").astype(float)
    if not np.isfinite(scores.to_numpy()).all():
        raise ValueError("Predicted scores must be finite.")
    ranked[score_column] = scores
    if ranked.duplicated(["trade_date", "instrument"]).any():
        raise ValueError("Duplicate company/date observations.")
    sizes = ranked.groupby("trade_date").size()
    incomplete = sizes[sizes != GROUP_SIZE]
    if len(incomplete):
        dates = ", ".join(str(date.date()) for date in incomplete.index[:5])
        raise ValueError(f"Every ranking date must contain exactly {GROUP_SIZE} companies; incomplete: {dates}")
    ranked = ranked.sort_values(["trade_date", score_column, "instrument"],
                                ascending=[True, False, True], kind="mergesort").reset_index(drop=True)
    ranked.insert(1, "rank", ranked.groupby("trade_date").cumcount() + 1)
    ranked["is_top3"] = ranked["rank"] <= TOP_N
    ranked["is_bottom3"] = ranked["rank"] > GROUP_SIZE - TOP_N
    # Companies on the same date sharing this exact score (1 = unique). Small
    # models give tied scores, so rank order inside a tie is only the tie-break.
    ranked["score_tie_size"] = ranked.groupby(["trade_date", score_column])[score_column].transform("size")
    return ranked


def _slot_membership(scores: np.ndarray, first: int, last: int) -> np.ndarray:
    """Expected share of each company in rank slots ``[first, last)`` if tied scores were ordered at random.

    ``scores`` must be in rank order (descending), so tied scores are contiguous.
    """
    weights = np.zeros(len(scores))
    start = 0
    while start < len(scores):
        end = start + 1
        while end < len(scores) and scores[end] == scores[start]:
            end += 1
        weights[start:end] = max(0, min(end, last) - max(start, first)) / (end - start)
        start = end
    return weights


def pearson(x: Any, y: Any) -> float:
    """Pearson correlation; NaN when either side is constant (undefined)."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if len(x) != len(y) or len(x) < 2:
        raise ValueError("Correlation needs two equal-length vectors with at least two values.")
    if np.ptp(x) == 0 or np.ptp(y) == 0:
        return math.nan
    xc = x - x.mean()
    yc = y - y.mean()
    return float(np.sum(xc * yc) / math.sqrt(np.sum(xc * xc) * np.sum(yc * yc)))


def spearman(x: Any, y: Any) -> float:
    """Spearman rank correlation: Pearson on average-tie ranks."""
    return pearson(pd.Series(np.asarray(x, dtype=float)).rank(method="average"),
                   pd.Series(np.asarray(y, dtype=float)).rank(method="average"))


def daily_metrics(ranked: pd.DataFrame, score_column: str = SCORE_COLUMN) -> pd.DataFrame:
    """One row per ranking date: NDCG@k, IC/RankIC, and top-3 minus bottom-3 spreads."""
    required = {"trade_date", "rank", LABEL_COLUMN, TARGET_COLUMN, RETURN_COLUMN, score_column}
    missing = required - set(ranked.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")
    for column in (LABEL_COLUMN, TARGET_COLUMN, RETURN_COLUMN):
        if not np.isfinite(pd.to_numeric(ranked[column], errors="raise").to_numpy(dtype=float)).all():
            raise ValueError(f"Actual outcome column {column!r} must be finite for every observation.")
    rows = []
    for trade_date, group in ranked.groupby("trade_date", sort=True):
        group = group.sort_values("rank", kind="mergesort")
        if group["rank"].tolist() != list(range(1, GROUP_SIZE + 1)):
            raise ValueError(f"Ranks on {trade_date.date()} are not exactly 1..{GROUP_SIZE}.")
        scores = group[score_column].to_numpy(dtype=float)
        grades = group[LABEL_COLUMN].to_numpy(dtype=float)
        target = group[TARGET_COLUMN].to_numpy(dtype=float)
        returns = group[RETURN_COLUMN].to_numpy(dtype=float)
        row: dict[str, Any] = {"trade_date": trade_date}
        for k in NDCG_CUTOFFS:
            row[f"ndcg_at_{k}"] = ndcg_at_k(grades, scores, [GROUP_SIZE], k=k)
        row["ic"] = pearson(scores, target)
        row["rank_ic"] = spearman(scores, target)
        row["ic_return"] = pearson(scores, returns)
        row["rank_ic_return"] = spearman(scores, returns)
        row["n_distinct_scores"] = int(len(np.unique(scores)))
        row["top3_boundary_tie"] = bool(scores[TOP_N - 1] == scores[TOP_N])
        row["bottom3_boundary_tie"] = bool(scores[GROUP_SIZE - TOP_N - 1] == scores[GROUP_SIZE - TOP_N])
        top_weights = _slot_membership(scores, 0, TOP_N)
        bottom_weights = _slot_membership(scores, GROUP_SIZE - TOP_N, GROUP_SIZE)
        for name, values in (("target", target), ("return", returns)):
            top = float(values[:TOP_N].mean())
            bottom = float(values[-TOP_N:].mean())
            row[f"top3_mean_{name}"] = top
            row[f"bottom3_mean_{name}"] = bottom
            row[f"spread_{name}"] = top - bottom
            row[f"spread_{name}_tie_aware"] = float((top_weights - bottom_weights) @ values / TOP_N)
        rows.append(row)
    return pd.DataFrame(rows)


def _stats(values: pd.Series) -> dict[str, float | int | None]:
    defined = values.dropna().astype(float)
    n = len(defined)
    mean = float(defined.mean()) if n else math.nan
    std = float(defined.std(ddof=1)) if n > 1 else math.nan
    t_stat = mean / (std / math.sqrt(n)) if n > 1 and std > 0 else math.nan
    return {
        "mean": mean,
        "std": std,
        "t_stat": t_stat,
        "positive_share": float((defined > 0).mean()) if n else math.nan,
        "defined_dates": n,
        "undefined_dates": int(len(values) - n),
    }


def summarize(daily: pd.DataFrame) -> dict[str, Any]:
    """Round-level summary of daily metrics (equal weight per ranking date)."""
    if daily.empty:
        raise ValueError("No daily metrics to summarize.")
    summary: dict[str, Any] = {"n_dates": int(len(daily))}
    for k in NDCG_CUTOFFS:
        summary[f"ndcg_at_{k}"] = float(daily[f"ndcg_at_{k}"].mean())
    for column in (*CORRELATION_COLUMNS, *SPREAD_COLUMNS):
        stats = _stats(daily[column])
        for key, value in stats.items():
            summary[f"{column}_{key}"] = value
        if column in CORRELATION_COLUMNS:
            std = stats["std"]
            summary[f"{column}_ir"] = stats["mean"] / std if isinstance(std, float) and std > 0 else math.nan
    for name in ("target", "return"):
        summary[f"top3_mean_{name}"] = float(daily[f"top3_mean_{name}"].mean())
        summary[f"bottom3_mean_{name}"] = float(daily[f"bottom3_mean_{name}"].mean())
    summary["min_distinct_scores"] = int(daily["n_distinct_scores"].min())
    summary["top3_boundary_tie_dates"] = int(daily["top3_boundary_tie"].sum())
    summary["bottom3_boundary_tie_dates"] = int(daily["bottom3_boundary_tie"].sum())
    return summary


def evaluate_round(frame: pd.DataFrame, score_column: str = SCORE_COLUMN) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Rank, score daily, and summarize one round; cross-check NDCG against ``ndcg_at_k``."""
    ranked = rank_daily(frame, score_column)
    daily = daily_metrics(ranked, score_column)
    summary = summarize(daily)
    ordered = ranked.sort_values(["trade_date", "instrument"], kind="mergesort")
    groups = ordered.groupby("trade_date", sort=True).size().to_numpy(dtype=int)
    for k in NDCG_CUTOFFS:
        whole = ndcg_at_k(ordered[LABEL_COLUMN].to_numpy(dtype=float), ordered[score_column].to_numpy(dtype=float),
                          groups, k=k)
        if abs(whole - summary[f"ndcg_at_{k}"]) > NDCG_TOLERANCE:
            raise RuntimeError(f"Daily NDCG@{k} does not reconcile with the shared grouped metric.")
    summary["n_observations"] = int(len(ranked))
    return ranked, daily, summary
