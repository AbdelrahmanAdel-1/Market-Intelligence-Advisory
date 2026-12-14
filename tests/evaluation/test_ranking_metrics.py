import pytest

from egx_mi.evaluation.ranking_metrics import ndcg_at_k


def test_ndcg_at_three_perfect_and_reversed_rankings():
    labels = [4, 3, 2, 1, 0, 0]
    assert ndcg_at_k(labels, [6, 5, 4, 3, 2, 1], [3, 3], 3) == pytest.approx(1.0)
    assert ndcg_at_k(labels, [1, 2, 3, 4, 5, 6], [3, 3], 3) < 1.0


def test_ndcg_rejects_invalid_group_partition():
    with pytest.raises(ValueError):
        ndcg_at_k([1, 0], [0.5, 0.1], [1], 3)


def test_ndcg_matches_hand_calculated_mean_across_daily_groups():
    # Group 1 is perfectly ordered (NDCG=1). Group 2 has DCG=
    # 1/log2(3) + 3/log2(4), ideal DCG=3 + 1/log2(3).
    score = ndcg_at_k([3, 2, 0, 0, 1, 2], [3, 2, 1, 3, 2, 1], [3, 3], k=3)
    assert score == pytest.approx(0.79344133571786)


def test_ndcg_is_zero_for_all_zero_relevance_group():
    assert ndcg_at_k([0, 0, 0], [3, 2, 1], [3], k=3) == 0.0
