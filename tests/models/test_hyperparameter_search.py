import itertools

from egx_mi.models.hyperparameter_search import GRID, build_candidates, summarize_configurations


def _base_config():
    return {
        "hyperparameters": {
            "learning_rate": 0.03,
            "num_leaves": 7,
            "min_child_samples": 50,
            "colsample_bytree": 0.8,
            "subsample": 0.8,
            "subsample_freq": 1,
            "reg_lambda": 1.0,
            "n_estimators": 500,
            "random_state": 42,
            "num_leaves_selection": "metadata, not an LGBM parameter",
        }
    }


def test_grid_contains_exactly_the_16_requested_combinations_and_preserves_fixed_parameters():
    candidates = build_candidates(_base_config())
    assert len(candidates) == 16
    observed = {
        (candidate["hyperparameters"]["num_leaves"],
         candidate["hyperparameters"]["learning_rate"],
         candidate["hyperparameters"]["min_child_samples"],
         candidate["hyperparameters"]["reg_lambda"])
        for candidate in candidates
    }
    expected = set(itertools.product(GRID["num_leaves"], GRID["learning_rate"],
                                     GRID["min_child_samples"], GRID["reg_lambda"]))
    assert observed == expected
    for candidate in candidates:
        params = candidate["hyperparameters"]
        assert params["colsample_bytree"] == 0.8
        assert params["subsample"] == 0.8
        assert params["subsample_freq"] == 1
        assert params["n_estimators"] == 500
        assert params["random_state"] == 42
        assert "num_leaves_selection" not in params


def test_summary_selects_mean_then_population_variation_and_reports_half_up_median():
    candidates = build_candidates(_base_config())[:2]
    first, second = candidates
    run_results = []
    # First candidate has lower mean but zero variation; mean remains primary.
    for candidate, scores, iterations in (
        (first, [0.60, 0.60, 0.60, 0.60], [10, 11, 12, 13]),
        (second, [0.61, 0.61, 0.61, 0.61], [10, 11, 12, 13]),
    ):
        for round_number, (score, iteration) in enumerate(zip(scores, iterations), start=1):
            run_results.append({"config_id": candidate["config_id"], "round": round_number,
                                "status": "success", "best_iteration": iteration,
                                "best_validation_ndcg_at_3": score})
    summaries = summarize_configurations(candidates, run_results)
    assert summaries[0]["config_id"] == second["config_id"]
    assert summaries[0]["rank"] == 1
    assert summaries[0]["median_best_iteration"] == 11.5
    assert summaries[0]["proposed_fixed_iteration_count"] == 12
    assert summaries[0]["std_validation_ndcg_at_3_population"] == 0.0


def test_failed_round_is_explicit_and_configuration_is_not_ranked():
    candidate = build_candidates(_base_config())[0]
    results = [
        {"config_id": candidate["config_id"], "round": round_number,
         "status": "failed" if round_number == 3 else "success",
         "best_iteration": 2 if round_number != 3 else None,
         "best_validation_ndcg_at_3": 0.5 if round_number != 3 else None,
         "error": "synthetic failure" if round_number == 3 else None}
        for round_number in range(1, 5)
    ]
    summary = summarize_configurations([candidate], results)[0]
    assert summary["status"] == "incomplete"
    assert summary["rank"] is None
    assert summary["failed_rounds"] == [3]
    assert summary["round_results"][2]["error"] == "synthetic failure"
