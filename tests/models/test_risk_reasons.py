import math

import pytest

from egx_mi.models import risk_reasons as rr

FEATURES = list(rr.FEATURE_LABELS)


def _notes(**groups):
    """groups: name -> (place of 15, total push). Everything else sits exactly in the middle."""
    places, pushes = dict.fromkeys(FEATURES, 8), dict.fromkeys(FEATURES, 0.0)
    for name, (place, push) in groups.items():
        features = rr.GROUPS[name][1]
        for f in features:
            places[f], pushes[f] = place, push / len(features)
    medians = {f: 2e6 if rr.unit(f) == "egp" else 0.02 for f in FEATURES}
    values = {f: medians[f] * (1 + (8 - places[f]) / 10) for f in FEATURES}
    return rr.group_notes(values, medians, places, pushes, 15)


def test_every_feature_has_one_group_and_a_label():
    assert sorted(f for g in rr.GROUPS.values() for f in g[1]) == sorted(FEATURES)
    assert set(rr.NEUTRAL) == set(rr.GROUPS)


def test_evidence_gives_value_peer_median_and_standing():
    assert rr.evidence("vol_60", 0.0437, 0.025, 1, 15) == (
        "Daily volatility of 4.4% over 60 sessions (about 68% annualised), against a peer median of 2.5%: highest of 15.")
    assert rr.evidence("traded_value_20", 204_000, 8_770_000, 14, 15) == (
        "Average trading value of EGP 204 thousand a day over 20 sessions, against a peer median of EGP 8.8 million: "
        "2nd lowest of 15.")


def test_standing_and_log_range_conversion():
    assert [rr.standing(p, 15) for p in (1, 3, 7, 8, 9, 15)] == [
        "highest of 15", "3rd highest of 15", "7th highest of 15", "the middle of 15", "7th lowest of 15", "lowest of 15"]
    assert rr.plain_value("range_60", math.log(1.05)) == pytest.approx(0.05)


def test_headlines_follow_the_data():
    notes = _notes(usual=(1, 0.3), month=(15, -0.1))
    assert notes["usual"]["headline"] == "High long-run volatility"
    assert notes["month"]["headline"] == "Low volatility over the past month"
    assert notes["recent"]["headline"] == "Volatility this past week in line with peers"


def test_main_note_is_the_strongest_push_and_never_contradicts_the_light():
    notes = _notes(usual=(2, 0.3), recent=(14, -0.2))
    assert rr.main_note(notes, "red")[0] == "High long-run volatility"
    assert rr.main_note(notes, "green")[0] == "Low volatility this past week"
    # A push towards low risk while volatility is high must not be given as the reason.
    assert rr.main_note(_notes(recent=(1, -0.4)), "green")[0] == "No single dominant factor"
    assert "+0.0 points" in rr.main_note(_notes(), "yellow")[1]


def test_mild_differences_get_mild_words():
    assert _notes(usual=(6, 0.1))["usual"]["headline"] == "Above-average long-run volatility"
    assert _notes(recent=(10, 0.1))["recent"]["headline"] == "Below-average volatility this past week"
    assert _notes(trading=(6, 0.1))["trading"]["headline"] == "Traded more than average compared with peers"
    assert _notes(usual=(4, 0.1))["usual"]["headline"] == "High long-run volatility"
