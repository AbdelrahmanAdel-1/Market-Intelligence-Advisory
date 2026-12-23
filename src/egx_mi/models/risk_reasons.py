"""Turn the risk model's numbers into financial English, always with the figures behind it.

Each note has a headline ("High long-run volatility") and evidence ("Daily volatility of
4.4% over 60 sessions ..."). Headlines describe the data compared with the other companies
that day; they never claim to know why the market moved.
"""
from __future__ import annotations

import math

SESSIONS_PER_YEAR = 245
# How far from the middle (0) a group's average standing must be, on a scale of -0.5 to +0.5.
CLEAR = 0.1    # above or below average
STRONG = 0.25  # high or low: on average among the top or bottom 4 or 5 of 15
MILD = {"High ": "Above-average ", "Low ": "Below-average ", "Heavily traded ": "Traded more than average ",
        "Thinly traded ": "Traded less than average "}

# id -> (label, features with the most typical one first, headline if high, headline if low)
GROUPS = {
    "usual": ("Long-run volatility", ["range_60", "vol_60", "vol_all_history"],
              "High long-run volatility", "Low long-run volatility"),
    "recent": ("Short-term volatility (1 week)", ["vol_5", "range_5"],
               "High volatility this past week", "Low volatility this past week"),
    "month": ("Medium-term volatility (1 month)",
              ["vol_20", "vol_10", "range_20", "downside_20", "largest_move_20"],
              "High volatility over the past month", "Low volatility over the past month"),
    "trading": ("Trading activity", ["traded_value_20"],
                "Heavily traded compared with peers", "Thinly traded compared with peers"),
}
NEUTRAL = {"usual": "Long-run volatility in line with peers", "recent": "Volatility this past week in line with peers",
           "month": "Volatility over the past month in line with peers", "trading": "Trading activity in line with peers"}
FEATURE_LABELS = {
    "vol_5": "Daily volatility, 5 sessions", "vol_10": "Daily volatility, 10 sessions",
    "vol_20": "Daily volatility, 20 sessions", "vol_60": "Daily volatility, 60 sessions",
    "vol_all_history": "Daily volatility, full history",
    "range_5": "Daily high-low range, 5 sessions", "range_20": "Daily high-low range, 20 sessions",
    "range_60": "Daily high-low range, 60 sessions",
    "downside_20": "Downside volatility, 20 sessions", "largest_move_20": "Largest one-day move, 20 sessions",
    "traded_value_20": "Average daily trading value, 20 sessions",
}


def unit(feature: str) -> str:
    return "egp" if feature == "traded_value_20" else "pct"


def show(feature: str, value: float) -> str:
    """4.4% or EGP 5.5 million. Ranges are stored as logs, so they are converted first."""
    if unit(feature) == "egp":
        return f"EGP {value / 1e6:.1f} million" if value >= 1e6 else f"EGP {value / 1e3:,.0f} thousand"
    return f"{plain_value(feature, value) * 100:.1f}%"


def plain_value(feature: str, value: float) -> float:
    return math.expm1(value) if feature.startswith("range_") else value


def standing(place: int, total: int) -> str:
    """3, 15 -> "3rd highest of 15"; 14, 15 -> "2nd lowest of 15"."""
    if 2 * place == total + 1:
        return f"the middle of {total}"
    from_top = place <= total / 2
    position = place if from_top else total + 1 - place
    ordinal = {1: "", 2: "2nd ", 3: "3rd "}.get(position, f"{position}th ")
    return f"{ordinal}{'highest' if from_top else 'lowest'} of {total}"


def evidence(feature: str, value: float, median: float, place: int, total: int) -> str:
    shown, peer = show(feature, value), show(feature, median)
    window = feature.rsplit("_", 1)[-1]
    if feature.startswith("vol_"):
        over = "since April 2021" if feature == "vol_all_history" else f"over {window} sessions"
        yearly = f"{value * math.sqrt(SESSIONS_PER_YEAR) * 100:.0f}% annualised"
        text = f"Daily volatility of {shown} {over} (about {yearly})"
    elif feature.startswith("range_"):
        text = f"Average gap of {shown} between the day's high and low over {window} sessions"
    elif feature == "downside_20":
        text = f"Downside volatility (falls only) of {shown} a day over {window} sessions"
    elif feature == "largest_move_20":
        text = f"Largest one-day move of {shown} in {window} sessions"
    else:
        text = f"Average trading value of {shown} a day over {window} sessions"
    return f"{text}, against a peer median of {peer}: {standing(place, total)}."


def group_notes(values: dict, medians: dict, places: dict, pushes: dict, total: int) -> dict[str, dict]:
    """One note per feature group, for one company on one day."""
    notes = {}
    for group, (_, features, high, low) in GROUPS.items():
        # +0.5 = highest of all companies, -0.5 = lowest
        level = sum(0.5 - (places[f] - 1) / (total - 1) for f in features) / len(features)
        side = 1 if level >= CLEAR else -1 if level <= -CLEAR else 0
        agrees = [f for f in features if side * (values[f] - medians[f]) > 0]
        best = max(agrees, key=lambda f: abs(pushes[f])) if agrees else features[0]
        if not agrees:
            side = 0
        headline = {1: high, -1: low, 0: NEUTRAL[group]}[side]
        if side and abs(level) < STRONG:
            headline = next(mild + headline[len(strong):] for strong, mild in MILD.items()
                            if headline.startswith(strong))
        notes[group] = {
            "headline": headline, "side": side,
            "evidence": evidence(best, values[best], medians[best], places[best], total),
            "push": sum(pushes[f] for f in features),
        }
    return notes


def main_note(notes: dict[str, dict], light: str) -> tuple[str, str]:
    """Headline and evidence of the group that pushed the company most towards its light."""
    direction = {"red": 1, "green": -1}.get(light, 0)
    best, best_push = None, 0.0
    for group, note in notes.items():
        if note["side"] == 0 or (group != "trading" and note["side"] * direction < 0):
            continue  # high volatility never explains a low risk rank, nor the reverse
        towards = note["push"] * direction if direction else abs(note["push"])
        if towards > best_push:
            best, best_push = note, towards
    if best:
        return best["headline"], best["evidence"]
    total = sum(n["push"] for n in notes.values()) * 100
    return "No single dominant factor", f"The factors add up to {total:+.1f} points compared with the average company."
