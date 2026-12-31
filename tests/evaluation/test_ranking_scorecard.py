import numpy as np
import pytest

from egx_mi.evaluation import ranking_scorecard as sc


def test_perfect_and_reversed_orders():
    ranks = np.arange(1, 16)
    best = sc.day_scores(ranks, ranks)
    assert best["ndcg_3"] == pytest.approx(1.0) and best["ndcg_15"] == pytest.approx(1.0)
    assert best["hits_3"] == 1.0 and best["rank_ic"] == pytest.approx(1.0) and best["rank_error"] == 0.0
    worst = sc.day_scores(ranks[::-1], ranks)
    assert worst["hits_3"] == 0.0 and worst["rank_ic"] == pytest.approx(-1.0)


def test_random_baseline_matches_shuffles():
    rng = np.random.default_rng(0)
    actual = np.arange(1, 16)
    draws = [sc.day_scores(rng.permutation(actual), actual) for _ in range(20000)]
    expected = sc.random_scores(15)
    for m in ("ndcg_3", "ndcg_10", "hits_3", "rank_error"):
        assert np.mean([d[m] for d in draws]) == pytest.approx(expected[m], rel=0.02)


def test_better_respects_direction():
    assert sc.better("ndcg_3", 0.8, 0.7) == 1
    assert sc.better("rank_error", 2.0, 3.0) == 1
    assert sc.better("rank_error", 3.0, 3.0) == 0
