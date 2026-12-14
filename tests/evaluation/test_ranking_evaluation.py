import math

import numpy as np
import pandas as pd
import pytest

from egx_mi.evaluation import ranking_evaluation as rev
from egx_mi.evaluation.ranking_metrics import ndcg_at_k


def _frame(scores_by_date: dict[str, list[float]], seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for day, scores in scores_by_date.items():
        target = rng.normal(size=15)
        order = np.argsort(-target, kind="mergesort")
        grades = np.empty(15, dtype=int)
        grades[order] = np.repeat([4, 3, 2, 1, 0], 3)
        for i in range(15):
            rows.append({"trade_date": day, "instrument": f"T{i:02d}", "company_id": f"C{i:02d}",
                         "relevance_grade": int(grades[i]), "risk_adjusted_return": float(target[i]),
                         "forward_return_5d": float(target[i] / 10), "predicted_score": float(scores[i])})
    return pd.DataFrame(rows)


def test_rank_daily_orders_by_score_with_instrument_tie_break():
    scores = [0.5] * 15
    scores[7] = 2.0
    scores[3] = 1.0
    ranked = rev.rank_daily(_frame({"2022-01-03": scores}))
    assert ranked["rank"].tolist() == list(range(1, 16))
    assert ranked["instrument"].tolist()[:4] == ["T07", "T03", "T00", "T01"]
    assert ranked["predicted_score"].is_monotonic_decreasing
    assert ranked["is_top3"].sum() == 3 and ranked["is_bottom3"].sum() == 3
    assert ranked.loc[ranked["is_bottom3"], "rank"].tolist() == [13, 14, 15]
    assert ranked["company_id"].tolist()[:2] == ["C07", "C03"]


@pytest.mark.parametrize("mutation, message", [
    ("short", "exactly 15 companies"),
    ("duplicate", "Duplicate company/date"),
    ("nan_score", "finite"),
])
def test_rank_daily_rejects_incomplete_or_invalid_groups(mutation, message):
    frame = _frame({"2022-01-03": list(range(15))})
    if mutation == "short":
        frame = frame.iloc[:-1]
    elif mutation == "duplicate":
        frame.loc[1, "instrument"] = frame.loc[0, "instrument"]
    else:
        frame.loc[0, "predicted_score"] = np.nan
    with pytest.raises(ValueError, match=message):
        rev.rank_daily(frame)


def test_correlations_match_numpy_and_rank_definitions():
    rng = np.random.default_rng(3)
    x, y = rng.normal(size=15), rng.normal(size=15)
    assert rev.pearson(x, y) == pytest.approx(np.corrcoef(x, y)[0, 1], abs=1e-12)
    rx = pd.Series(x).rank().to_numpy()
    ry = pd.Series(y).rank().to_numpy()
    assert rev.spearman(x, y) == pytest.approx(np.corrcoef(rx, ry)[0, 1], abs=1e-12)
    assert math.isnan(rev.pearson(np.full(15, 0.1), y))


def test_perfect_and_inverted_predictions():
    base = _frame({"2022-01-03": [0.0] * 15})
    target = base["risk_adjusted_return"].to_numpy()
    for sign in (1, -1):
        frame = base.copy()
        frame["predicted_score"] = sign * target
        _, daily, summary = rev.evaluate_round(frame)
        assert summary["rank_ic_mean"] == pytest.approx(sign)
        assert summary["ic_mean"] == pytest.approx(sign)
        assert np.sign(summary["spread_target_mean"]) == sign
        assert np.sign(summary["spread_return_mean"]) == sign
        if sign == 1:
            assert summary["ndcg_at_3"] == pytest.approx(1.0)


def test_spread_is_top3_minus_bottom3_actual_outcome():
    frame = _frame({"2022-01-03": list(range(15))})
    _, daily, _ = rev.evaluate_round(frame)
    by_score = frame.sort_values("predicted_score", ascending=False)
    top = by_score["risk_adjusted_return"].iloc[:3].mean()
    bottom = by_score["risk_adjusted_return"].iloc[-3:].mean()
    assert daily.loc[0, "spread_target"] == pytest.approx(top - bottom)
    assert daily.loc[0, "top3_mean_return"] == pytest.approx(by_score["forward_return_5d"].iloc[:3].mean())


def test_daily_ndcg_matches_shared_grouped_metric():
    rng = np.random.default_rng(11)
    frame = _frame({day: rng.normal(size=15).tolist() for day in ["2022-01-04", "2022-01-03", "2022-01-05"]})
    _, daily, summary = rev.evaluate_round(frame)
    ordered = frame.sort_values(["trade_date", "instrument"])
    for k in (3, 5, 10):
        expected = ndcg_at_k(ordered["relevance_grade"], ordered["predicted_score"], [15, 15, 15], k=k)
        assert summary[f"ndcg_at_{k}"] == pytest.approx(expected, abs=1e-12)
    assert daily["trade_date"].is_monotonic_increasing
    assert summary["n_dates"] == 3 and summary["n_observations"] == 45


def test_constant_scores_give_counted_undefined_ic():
    rng = np.random.default_rng(5)
    frame = _frame({"2022-01-03": [1.0] * 15, "2022-01-04": rng.normal(size=15).tolist()})
    _, daily, summary = rev.evaluate_round(frame)
    assert math.isnan(daily.loc[0, "ic"])
    assert summary["ic_undefined_dates"] == 1
    assert summary["ic_defined_dates"] == 1
    assert summary["ic_mean"] == pytest.approx(daily.loc[1, "ic"])
    # All 15 tied: the ordinary spread only reflects ticker order; the tie-aware spread is zero.
    assert daily.loc[0, "n_distinct_scores"] == 1
    assert daily.loc[0, "top3_boundary_tie"] and daily.loc[0, "bottom3_boundary_tie"]
    assert daily.loc[0, "spread_target_tie_aware"] == pytest.approx(0.0, abs=1e-12)
    assert summary["top3_boundary_tie_dates"] == 1 and summary["min_distinct_scores"] == 1


def test_tie_aware_spread_equals_spread_without_boundary_ties():
    rng = np.random.default_rng(7)
    frame = _frame({day: rng.normal(size=15).tolist() for day in ["2022-01-03", "2022-01-04"]})
    ranked, daily, summary = rev.evaluate_round(frame)
    assert (ranked["score_tie_size"] == 1).all()
    assert daily["spread_target_tie_aware"].tolist() == pytest.approx(daily["spread_target"].tolist(), abs=1e-12)
    assert daily["spread_return_tie_aware"].tolist() == pytest.approx(daily["spread_return"].tolist(), abs=1e-12)
    assert not daily["top3_boundary_tie"].any() and not daily["bottom3_boundary_tie"].any()
    assert summary["top3_boundary_tie_dates"] == 0 and summary["min_distinct_scores"] == 15


def test_tie_across_top3_boundary_shares_the_last_slot():
    scores = [10.0, 9.0, 8.0, 8.0] + [float(s) for s in range(7, -4, -1)]
    frame = _frame({"2022-01-03": scores})
    ranked, daily, _ = rev.evaluate_round(frame)
    target = frame.set_index("instrument")["risk_adjusted_return"]
    top = (target["T00"] + target["T01"] + 0.5 * target["T02"] + 0.5 * target["T03"]) / 3
    bottom = target[["T12", "T13", "T14"]].mean()
    assert daily.loc[0, "spread_target_tie_aware"] == pytest.approx(top - bottom, abs=1e-12)
    assert daily.loc[0, "spread_target"] == pytest.approx(target[["T00", "T01", "T02"]].mean() - bottom, abs=1e-12)
    assert daily.loc[0, "top3_boundary_tie"] and not daily.loc[0, "bottom3_boundary_tie"]
    assert daily.loc[0, "n_distinct_scores"] == 14
    assert ranked.set_index("instrument").loc[["T02", "T03"], "score_tie_size"].tolist() == [2, 2]


def test_missing_actual_outcomes_are_rejected():
    frame = _frame({"2022-01-03": list(range(15))})
    frame.loc[2, "risk_adjusted_return"] = np.nan
    with pytest.raises(ValueError, match="risk_adjusted_return"):
        rev.evaluate_round(frame)
