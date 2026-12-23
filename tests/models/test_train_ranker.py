import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from egx_mi.models import train_ranker


def _fixture(tmp_path):
    features = [f"f{i}" for i in range(157)]
    feature_path = tmp_path / "features.txt"
    feature_path.write_text("\n".join(features) + "\n", encoding="utf-8")
    rows = []
    for day in ["2022-01-02", "2022-01-01"]:
        for i in range(15):
            row = {"trade_date": day, "instrument": f"T{i:02d}", "company_id": f"C{i:02d}",
                   "relevance_grade": i % 5, "not_a_feature": i}
            row.update({name: np.nan if i == 0 and name == "f0" else float(i) for name in features})
            rows.append(row)
    csv_path = tmp_path / "segment.csv"
    pd.DataFrame(rows).to_csv(csv_path, index=False)
    cfg = {"feature_file": str(feature_path), "label_column": "relevance_grade", "label_min": 0,
           "label_max": 4, "expected_group_size": 15}
    return csv_path, feature_path, cfg


def test_whitelist_groups_missing_values_and_chronological_order(tmp_path):
    path, feature_path, cfg = _fixture(tmp_path)
    data = train_ranker.load_ranking_data(path, feature_path, cfg)
    assert data.features == [f"f{i}" for i in range(157)]
    assert data.groups.tolist() == [15, 15]
    assert data.frame.trade_date.is_monotonic_increasing
    assert pd.isna(data.X.iloc[0, 0])
    assert "not_a_feature" not in data.X.columns


@pytest.mark.parametrize("mutation, message", [
    ("label", "Missing relevance labels"), ("duplicate", "Duplicate company/date"),
    ("company_duplicate", "Duplicate company/date"),
    ("group", "exactly 15 observations"),
])
def test_reject_invalid_segment(tmp_path, mutation, message):
    path, feature_path, cfg = _fixture(tmp_path)
    frame = pd.read_csv(path)
    if mutation == "label":
        frame.loc[0, "relevance_grade"] = np.nan
    elif mutation == "duplicate":
        frame.loc[1, "instrument"] = frame.loc[0, "instrument"]
        frame.loc[1, "trade_date"] = frame.loc[0, "trade_date"]
    elif mutation == "company_duplicate":
        frame.loc[1, "company_id"] = frame.loc[0, "company_id"]
    else:
        frame = frame.iloc[:-1]
    frame.to_csv(path, index=False)
    with pytest.raises(ValueError, match=message):
        train_ranker.load_ranking_data(path, feature_path, cfg)


def test_reject_whitelist_not_exactly_157(tmp_path):
    path, feature_path, cfg = _fixture(tmp_path)
    feature_path.write_text("f0\n", encoding="utf-8")
    with pytest.raises(ValueError, match="157"):
        train_ranker.load_ranking_data(path, feature_path, cfg)


def _approved_freeze(tmp_path, monkeypatch):
    monkeypatch.setattr(train_ranker, "ROOT", tmp_path)
    feature = tmp_path / "features.txt"
    feature.write_text("\n".join(f"f{i}" for i in range(157)) + "\n", encoding="utf-8")
    cfg = {"training_procedure_version": "test-v1", "objective": "lambdarank", "metric": "ndcg",
           "eval_at": [3], "feature_file": "features.txt", "label_column": "relevance_grade",
           "group_column": "trade_date", "expected_group_size": 15,
           "label_min": 0, "label_max": 4, "development_rounds": [1, 2, 3, 4],
           "lockbox_rounds": [5, 6], "early_stopping_rounds": 50,
           "output_dir": "artifacts",
           "hyperparameters": {"num_leaves_selection": "fixed rationale"}}
    config = tmp_path / "config.yaml"
    config.write_text(yaml.safe_dump(cfg, sort_keys=True), encoding="utf-8")
    (tmp_path / "config").mkdir()
    split_config = tmp_path / "config" / "walk_forward_splits.json"
    split_config.write_text('{"rounds": [1, 2, 3, 4, 5, 6]}', encoding="utf-8")
    evidence = {"plan_sha256": "a" * 64, "summary_sha256": "b" * 64,
                "pre_experiment_artifact_snapshot_sha256": "c" * 64,
                "rounds": {str(i): {"winning_trial_number": i,
                    "winning_inner_mean_ndcg_at_3": 0.5, "selected_hyperparameters": {"num_leaves": 7},
                    "inner_fold_results": [], "winning_fold_best_iterations": [2, 3, 4],
                    "selected_iteration_count": 3, "protocol_sha256": "d" * 64,
                    "artifact_sha256": {}} for i in range(1, 5)}}
    summary = {"warning": "R1-R4 outer validation was previously examined."}
    monkeypatch.setattr(train_ranker, "_validated_nested_development_evidence",
                        lambda *args, **kwargs: (evidence, summary))
    monkeypatch.setattr(train_ranker, "_nested_implementation_hashes",
                        lambda: {"train_ranker": "e" * 64, "nested_validation": "f" * 64,
                                 "ranking_metrics": "1" * 64, "walk_forward_splits": "2" * 64})
    manifest_path = tmp_path / "manifest.json"
    manifest = train_ranker.build_nested_proposed_manifest(cfg, config, feature, split_config)
    assert manifest["approved"] is False
    manifest["approved"] = True
    manifest["status"] = "approved"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return cfg, config, feature, manifest_path, manifest["freeze_decision_sha256"]


def test_canonical_hash_and_explicit_approval_gate(tmp_path, monkeypatch):
    cfg, config, feature, manifest, trusted_hash = _approved_freeze(tmp_path, monkeypatch)
    assert len(train_ranker.sha256_file(config)) == 64
    assert train_ranker.canonical_sha256({"a": 1, "b": 2}) == train_ranker.canonical_sha256({"b": 2, "a": 1})
    approved_cfg, approved = train_ranker.validate_freeze(config, manifest, trusted_hash)
    assert approved_cfg["objective"] == "lambdarank"
    assert approved["approved"] is True


@pytest.mark.parametrize("mutation", [
    "config", "feature_list", "split_config", "selected_iteration", "objective", "relevance_labels",
    "procedure_version", "model_selection", "decision_hash",
])
def test_any_protected_freeze_change_fails_before_csv_access(tmp_path, monkeypatch, mutation):
    _, config, feature, manifest_path, trusted_hash = _approved_freeze(tmp_path, monkeypatch)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if mutation == "config":
        config.write_text(config.read_text(encoding="utf-8") + "# changed\n", encoding="utf-8")
    elif mutation == "feature_list":
        feature.write_text(feature.read_text(encoding="utf-8") + "changed\n", encoding="utf-8")
    elif mutation == "split_config":
        (tmp_path / "config" / "walk_forward_splits.json").write_text('{"changed": true}', encoding="utf-8")
    elif mutation == "selected_iteration":
        manifest["freeze_decision"]["development_round_decisions"]["1"]["selected_iteration_count"] = 6
    elif mutation == "objective":
        manifest["freeze_decision"]["model"]["objective"] = "regression"
    elif mutation == "relevance_labels":
        manifest["freeze_decision"]["model"]["label"]["maximum"] = 3
    elif mutation == "procedure_version":
        manifest["freeze_decision"]["methodology"]["version"] = "changed-v2"
    elif mutation == "model_selection":
        manifest["freeze_decision"]["methodology"]["objective"] = "mean ndcg@10"
    elif mutation == "decision_hash":
        manifest["freeze_decision_sha256"] = "0" * 64
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    monkeypatch.setattr(pd, "read_csv", lambda *a, **k: pytest.fail("CSV must not be read before freeze validation"))
    with pytest.raises(RuntimeError):
        train_ranker.run_lockbox(config, split_dir=tmp_path / "splits", manifest_path=manifest_path,
                                 approved_freeze_decision_sha256=trusted_hash)


def test_unapproved_or_missing_manifest_fails_before_csv_access(tmp_path, monkeypatch):
    _, config, _, manifest_path, _ = _approved_freeze(tmp_path, monkeypatch)
    manifest_path.unlink()
    monkeypatch.setattr(pd, "read_csv", lambda *a, **k: pytest.fail("CSV must not be read before approval"))
    with pytest.raises(RuntimeError, match="missing"):
        train_ranker.run_lockbox(config, split_dir=tmp_path / "splits", manifest_path=manifest_path)
    manifest_path.write_text(json.dumps({"approved": False, "status": "proposed_pending_human_approval"}), encoding="utf-8")
    with pytest.raises(RuntimeError, match="not explicitly approved"):
        train_ranker.run_lockbox(config, split_dir=tmp_path / "splits", manifest_path=manifest_path)


def test_missing_or_invalid_trusted_approval_fails_before_csv_access(tmp_path, monkeypatch):
    _, config, _, manifest_path, _ = _approved_freeze(tmp_path, monkeypatch)
    monkeypatch.setattr(pd, "read_csv", lambda *a, **k: pytest.fail("CSV read before trusted approval"))
    for approval_hash in (None, "not-a-sha256", "0" * 64):
        with pytest.raises(RuntimeError, match="Trusted approval"):
            train_ranker.run_lockbox(config, split_dir=tmp_path / "splits", manifest_path=manifest_path,
                                     approved_freeze_decision_sha256=approval_hash)


def test_recalculated_manifest_digest_cannot_replace_trusted_approval(tmp_path, monkeypatch):
    _, config, _, manifest_path, trusted_hash = _approved_freeze(tmp_path, monkeypatch)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    decision = manifest["freeze_decision"]
    decision["development_round_decisions"]["1"]["selected_hyperparameters"]["num_leaves"] = 15
    manifest["freeze_decision_sha256"] = train_ranker.canonical_sha256(decision)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    monkeypatch.setattr(pd, "read_csv", lambda *a, **k: pytest.fail("CSV read before trusted hash check"))
    with pytest.raises(RuntimeError, match="Trusted approval hash does not match"):
        train_ranker.run_lockbox(config, split_dir=tmp_path / "splits", manifest_path=manifest_path,
                                 approved_freeze_decision_sha256=trusted_hash)


@pytest.mark.parametrize("round_number", [5, 6])
def test_direct_loader_requires_approval_for_lockbox_test_paths(tmp_path, monkeypatch, round_number):
    cfg, config, feature, manifest_path, _ = _approved_freeze(tmp_path, monkeypatch)
    monkeypatch.setattr(pd, "read_csv", lambda *a, **k: pytest.fail("CSV read before generic-loader gate"))
    test_path = tmp_path / "splits" / f"round_{round_number}" / "test.csv"
    with pytest.raises(RuntimeError, match="Trusted approval"):
        train_ranker.load_ranking_data(test_path, feature, cfg, config_path=config, manifest_path=manifest_path)


def test_direct_loader_cannot_read_lockbox_even_with_valid_approval(tmp_path, monkeypatch):
    cfg, config, feature, manifest_path, trusted_hash = _approved_freeze(tmp_path, monkeypatch)
    test_path = tmp_path / "splits" / "round_5" / "test.csv"
    test_path.parent.mkdir(parents=True)
    test_path.write_text("synthetic only; must not be opened", encoding="utf-8")
    monkeypatch.setattr(pd, "read_csv", lambda *a, **k: pytest.fail("CSV read outside guarded lockbox workflow"))
    with pytest.raises(RuntimeError, match="guarded nested workflow"):
        train_ranker.load_ranking_data(test_path, feature, cfg, config_path=config, manifest_path=manifest_path,
                                       approved_freeze_decision_sha256=trusted_hash)


@pytest.mark.parametrize("path_kind", ["relative", "absolute", "alternate_separators", "case_variant"])
def test_canonical_lockbox_paths_are_gated_before_csv_read(tmp_path, monkeypatch, path_kind):
    cfg, config, feature, manifest_path, _ = _approved_freeze(tmp_path, monkeypatch)
    test_path = tmp_path / "splits" / "round_5" / "test.csv"
    test_path.parent.mkdir(parents=True)
    test_path.write_text("synthetic only; loader must gate before reading", encoding="utf-8")
    if path_kind == "relative":
        monkeypatch.chdir(tmp_path)
        path = Path(os.path.relpath(test_path, tmp_path))
    elif path_kind == "alternate_separators":
        path = str(test_path).replace("\\", "/")
    elif path_kind == "case_variant":
        path = str(test_path).replace("round_5", "ROUND_5").replace("test.csv", "TEST.CSV")
    else:
        path = test_path.resolve()

    monkeypatch.setattr(pd, "read_csv", lambda *a, **k: pytest.fail("CSV read before canonical-path approval gate"))
    with pytest.raises(RuntimeError, match="Trusted approval"):
        train_ranker.load_ranking_data(path, feature, cfg, config_path=config, manifest_path=manifest_path)


def test_symlink_alias_to_lockbox_test_is_gated_before_csv_read(tmp_path, monkeypatch):
    cfg, config, feature, manifest_path, _ = _approved_freeze(tmp_path, monkeypatch)
    target = tmp_path / "splits" / "round_6" / "test.csv"
    target.parent.mkdir(parents=True)
    target.write_text("synthetic only; do not read", encoding="utf-8")
    alias = tmp_path / "ordinary-looking-alias.csv"
    try:
        alias.symlink_to(target)
    except (NotImplementedError, OSError) as exc:
        pytest.skip(f"Symlink creation is unavailable in this environment: {exc}")

    monkeypatch.setattr(pd, "read_csv", lambda *a, **k: pytest.fail("Symlink target read before approval gate"))
    with pytest.raises(RuntimeError, match="Trusted approval"):
        train_ranker.load_ranking_data(alias, feature, cfg, config_path=config, manifest_path=manifest_path)


def test_path_canonicalization_failure_fails_closed(monkeypatch):
    def fail_resolve(self, *args, **kwargs):
        raise OSError("synthetic canonicalization failure")

    monkeypatch.setattr(Path, "resolve", fail_resolve)
    with pytest.raises(RuntimeError, match="canonicalize"):
        train_ranker._is_lockbox_test_path(Path("development.csv"))


def test_run_lockbox_validates_before_test_data_access(tmp_path, monkeypatch):
    cfg, config, _, manifest_path, trusted_hash = _approved_freeze(tmp_path, monkeypatch)
    events = []
    def tracked_validate(*args, **kwargs):
        events.append("validate")
        return cfg, {"approved": True}

    frame = pd.DataFrame({"trade_date": [pd.Timestamp("2022-01-01")] * 15,
                          "instrument": [f"S{i:02d}" for i in range(15)],
                          "relevance_grade": np.arange(15) % 5,
                          **{f"f{i}": np.arange(15, dtype=float) for i in range(157)}})
    data = train_ranker.RankingData(frame, [f"f{i}" for i in range(157)], frame[[f"f{i}" for i in range(157)]],
                                   frame.relevance_grade.to_numpy(), np.array([15]))

    def tracked_loader(path, *args, **kwargs):
        if path.name == "test.csv":
            assert "refit-5" in events and "refit-6" in events
            events.append(f"test-{path.parent.name}")
        else:
            events.append(f"train-{path.parent.name}")
        return data

    class FakeBooster:
        def __init__(self, iterations):
            self.iterations = iterations
        def current_iteration(self):
            return self.iterations
        def num_trees(self):
            return self.iterations
        def save_model(self, path, num_iteration):
            Path(path).write_text(str(num_iteration), encoding="utf-8")
        def feature_importance(self, importance_type, iteration):
            return np.zeros(157)

    class FakeModel:
        def __init__(self, iterations):
            self.iterations = iterations
            self.booster_ = FakeBooster(iterations)
        def fit(self, X, y, group):
            events.append(f"refit-{self.iterations}")
        def predict(self, X, num_iteration):
            return np.arange(len(X), dtype=float)

    from egx_mi.models import nested_validation
    monkeypatch.setattr(nested_validation, "build_inner_folds", lambda train: [object(), object(), object()])
    monkeypatch.setattr(nested_validation, "_run_study", lambda round_number, cfg, folds, round_dir: (
        None, [], {"selected_iteration_count_half_up": round_number,
                 "complete_trials": 30, "failed_trials": 0,
                 "selected_hyperparameters": {"num_leaves": 7}, "winning_trial_number": 0,
                 "winning_inner_mean_ndcg_at_3": 0.5, "winning_fold_best_iterations": [1, 2, 3],
                 "winning_inner_fold_results": []}))
    monkeypatch.setattr(nested_validation, "_ranker_for_params", lambda cfg, params, count: FakeModel(count))

    monkeypatch.setattr(train_ranker, "validate_freeze", tracked_validate)
    monkeypatch.setattr(train_ranker, "load_ranking_data", tracked_loader)
    results = train_ranker.run_lockbox(config, split_dir=tmp_path / "splits", output_dir=tmp_path / "run",
                                       manifest_path=manifest_path,
                                       approved_freeze_decision_sha256=trusted_hash)
    assert len(results) == 2
    assert events == ["validate", "train-round_5", "refit-5", "train-round_6", "refit-6",
                      "test-round_5", "test-round_6"]


def test_development_uses_early_stopping_and_ranker_accepts_fixed_refit_iterations(monkeypatch):
    cfg = train_ranker.load_config()
    model = train_ranker._ranker(cfg)
    params = model.get_params()
    assert params["objective"] == "lambdarank"
    assert params["metric"] == "ndcg"
    assert params["learning_rate"] == 0.03
    assert params["num_leaves"] == 7
    assert params["min_child_samples"] == 50
    assert params["colsample_bytree"] == 0.8
    assert params["subsample"] == 0.8
    assert params["subsample_freq"] == 1
    assert params["reg_lambda"] == 1.0
    assert params["n_estimators"] == 500
    assert params["random_state"] == 42
    assert train_ranker._ranker(cfg, n_estimators=5).get_params()["n_estimators"] == 5

    captured = {}
    class FakeModel:
        def fit(self, *args, **kwargs):
            captured.update(kwargs)
    monkeypatch.setattr(train_ranker.lgb, "early_stopping", lambda rounds, **kw: ("early_stopping", rounds))
    train = type("Data", (), {"X": "train-x", "y": "train-y", "groups": [15]})()
    valid = type("Data", (), {"X": pd.DataFrame([[1]]), "y": [1], "groups": [15]})()
    train_ranker._fit_development_model(FakeModel(), train, valid, cfg)
    assert captured["callbacks"] == [("early_stopping", 50)]
    assert captured["eval_X"].tolist() == [[1]]
    assert captured["eval_y"] == [1]
    assert captured["eval_at"] == [3]
    assert captured["group"] == [15]
    assert captured["eval_group"] == [[15]]


def test_development_history_contains_each_boosting_iteration():
    model = type("HistoryModel", (), {"evals_result_": {"valid_0": {"ndcg@3": [0.2, 0.5, 0.4]}},
                                       "best_iteration_": 2})()
    rows = train_ranker._development_validation_history(model, 3)
    assert [r["training_iteration"] for r in rows] == [1, 2, 3]
    assert [r["validation_ndcg_at_3"] for r in rows] == [0.2, 0.5, 0.4]
    assert all(r["best_iteration"] == 2 and r["best_validation_score"] == 0.5 for r in rows)


def test_feature_importance_uses_saved_best_iteration():
    calls = []
    class FakeBooster:
        def feature_importance(self, importance_type, iteration):
            calls.append((importance_type, iteration))
            return [1.0]
    result = train_ranker._feature_importance(FakeBooster(), ["f0"], best_iteration=5)
    assert result.feature.tolist() == ["f0"]
    assert calls == [("gain", 5), ("split", 5)]
