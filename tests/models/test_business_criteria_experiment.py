import numpy as np
import pandas as pd
import pytest

from egx_mi.models import business_criteria_experiment as bc


def _panel(days=40, seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    for date in pd.bdate_range("2021-08-02", periods=days):
        vol = rng.permutation(np.arange(1, 16)) / 100
        rows += [{"trade_date": date, "instrument": f"S{i:02d}", "volatility_20d": v,
                  "forward_return_5d": -0.2 if v > 0.10 else 0.01} for i, v in enumerate(vol)]
    return pd.DataFrame(rows)


def test_targets_mature_before_each_test_block():
    blocks = bc.walk_forward_blocks(176)
    assert all(test.start - (train.stop - 1) > 6 for train, test in blocks)
    covered = [i for _, test in blocks for i in range(test.start, test.stop)]
    assert covered == list(range(bc.FIRST_TEST_DATE, 176))


def test_tiers_are_equal_sized_ordered_and_keep_row_alignment():
    panel = _panel().sample(frac=1, random_state=3)
    tier = bc.risk_tier(panel)
    assert tier.index.equals(panel.index)
    assert (panel.assign(t=tier).groupby(["trade_date", "t"]).size() == 5).all()
    assert (tier[panel["volatility_20d"] > 0.10] == "high").all()
    assert (tier[panel["volatility_20d"] <= 0.05] == "low").all()


def test_tiers_reject_missing_volatility():
    panel = _panel(2)
    panel.loc[0, "volatility_20d"] = np.nan
    with pytest.raises(ValueError, match="missing"):
        bc.risk_tier(panel)


def test_risk_report_finds_known_losses():
    report = bc.risk_report(_panel())
    assert report["loss_rate"] == {"low": 0.0, "medium": 0.0, "high": 1.0}
    assert report["high_minus_low"]["mean"] == 1.0
    assert report["overall_loss_rate"] == pytest.approx(1 / 3)


def test_existing_output_is_not_overwritten(tmp_path, monkeypatch):
    monkeypatch.setattr(bc, "load_rounds", lambda cfg: pytest.fail("data was read"))
    with pytest.raises(FileExistsError):
        bc.run(tmp_path)


def test_v2_score_never_rises_with_volatility():
    rng = np.random.default_rng(0)
    panel = _panel(90)
    panel["noise"] = rng.random(len(panel))
    # Labels favour HIGH volatility, so an unconstrained model would learn the opposite.
    panel["relevance_grade"] = (panel["volatility_20d"] * 100 - 1).astype(int) // 3
    features = ["noise", "volatility_20d"]
    assert bc.volatility_constraints(features) == [0, -1]
    params = {"num_leaves": 7, "min_child_samples": 20, "learning_rate": 0.1}
    free = bc.predict(panel, features, params)
    fixed = bc.predict(panel, features, {**params, "monotone_constraints": bc.volatility_constraints(features)})
    used = free.notna()
    assert free[used].corr(panel["volatility_20d"][used]) > 0.5
    assert fixed[used].corr(panel["volatility_20d"][used]) < 0.1
