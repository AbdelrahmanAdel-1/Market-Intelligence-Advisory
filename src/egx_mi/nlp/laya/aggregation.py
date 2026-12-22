"""Article-level aggregation of Laya chunk sentiment predictions."""

from __future__ import annotations

import math
from collections import Counter
from typing import Any

CLASSES = ("positive", "negative", "neutral")

PROBABILITY_FIELDS = {
    name: f"sentiment_{name}_probability"
    for name in CLASSES
}

DEFAULT_TIE_BREAK = (
    "neutral",
    "negative",
    "positive",
)


def _validate_probabilities(record: dict[str, Any]) -> dict[str, float]:
    probabilities = {
        name: float(record[PROBABILITY_FIELDS[name]])
        for name in CLASSES
    }

    if not all(
        math.isfinite(value) and 0 <= value <= 1
        for value in probabilities.values()
    ):
        raise ValueError("Invalid sentiment probabilities")

    total = sum(probabilities.values())

    if not math.isclose(total, 1.0, abs_tol=1e-3):
        raise ValueError(
            f"Probabilities must sum to approximately 1. Got {total}"
        )

    total = sum(probabilities.values())

    return {
        name: value / total
        for name, value in probabilities.items()
    }


def _predicted_class(probabilities: dict[str, float]) -> str:
    return max(CLASSES, key=lambda name: probabilities[name])


def _build_result(
    probabilities: dict[str, float],
    method: str,
) -> dict[str, Any]:

    total = sum(probabilities.values())

    normalized = {
        name: probabilities[name] / total
        for name in CLASSES
    }

    return {
        **{
            PROBABILITY_FIELDS[name]: normalized[name]
            for name in CLASSES
        },
        "predicted_sentiment": _predicted_class(normalized),
        "aggregation_method": method,
    }


def equal_weighted_mean(
    chunks: list[dict[str, Any]],
) -> dict[str, Any]:

    if not chunks:
        raise ValueError("Cannot aggregate an empty chunk list")

    probabilities = [
        _validate_probabilities(chunk)
        for chunk in chunks
    ]

    result = {
        name: sum(p[name] for p in probabilities) / len(chunks)
        for name in CLASSES
    }

    return _build_result(result, "equal_weighted_mean")


def token_count_weighted_mean(
    chunks: list[dict[str, Any]],
) -> dict[str, Any]:

    if not chunks:
        raise ValueError("Cannot aggregate an empty chunk list")

    probabilities = [
        _validate_probabilities(chunk)
        for chunk in chunks
    ]

    weights = []

    for chunk in chunks:
        weight = chunk.get("token_count")

        if (
            isinstance(weight, bool)
            or not isinstance(weight, int)
            or weight <= 0
        ):
            raise ValueError(
                f"Invalid token_count for chunk "
                f"{chunk.get('chunk_index')}: {weight!r}"
            )

        weights.append(weight)

    total_weight = sum(weights)

    result = {
        name: sum(
            probability[name] * weight
            for probability, weight in zip(probabilities, weights)
        ) / total_weight
        for name in CLASSES
    }

    return _build_result(result, "token_count_weighted_mean")


def majority_vote(
    chunks: list[dict[str, Any]],
    tie_break: tuple[str, ...] = DEFAULT_TIE_BREAK,
) -> dict[str, Any]:

    if not chunks:
        raise ValueError("Cannot aggregate an empty chunk list")

    if set(tie_break) != set(CLASSES) or len(tie_break) != len(CLASSES):
        raise ValueError("Invalid majority-vote tie-breaking configuration")

    votes = Counter()

    for chunk in chunks:
        prediction = chunk.get("predicted_sentiment")

        if prediction not in CLASSES:
            raise ValueError(
                f"Invalid predicted sentiment: {prediction!r}"
            )

        votes[prediction] += 1

    maximum_votes = max(votes.values())

    tied_classes = {
        name
        for name in CLASSES
        if votes[name] == maximum_votes
    }

    winner = next(
        name for name in tie_break
        if name in tied_classes
    )

    # Vote proportions provide the probability distribution
    # associated with the majority-voting method.
    probabilities = {
        name: votes[name] / len(chunks)
        for name in CLASSES
    }

    result = _build_result(
        probabilities,
        "majority_vote",
    )

    # Preserve the configured tie-breaking decision.
    result["predicted_sentiment"] = winner

    result["vote_counts"] = {
        name: votes[name]
        for name in CLASSES
    }

    return result


def aggregate_article(
    chunks: list[dict[str, Any]],
    tie_break: tuple[str, ...] = DEFAULT_TIE_BREAK,
) -> dict[str, Any]:

    if not chunks:
        raise ValueError("Cannot aggregate an empty article")

    ordered = sorted(
        chunks,
        key=lambda chunk: chunk["chunk_index"],
    )

    indices = [chunk["chunk_index"] for chunk in ordered]

    if len(indices) != len(set(indices)):
        raise ValueError("Duplicate chunk indices detected")

    methods = {
        "equal_weighted_mean": equal_weighted_mean(ordered),
        "token_count_weighted_mean": token_count_weighted_mean(ordered),
        "majority_vote": majority_vote(ordered, tie_break),
    }

    return {
        "article_id": ordered[0]["article_id"],
        "chunk_count": len(ordered),
        "aggregation_results": methods,
        "methods_agree": len({
            result["predicted_sentiment"]
            for result in methods.values()
        }) == 1,
    }