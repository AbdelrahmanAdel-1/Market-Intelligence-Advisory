import pytest

from egx_mi.nlp.laya.aggregation import (
    aggregate_article,
    equal_weighted_mean,
    token_count_weighted_mean,
    majority_vote,
)


def make_chunk(index, positive, negative, neutral, tokens, prediction):
    return {
        "article_id": 100,
        "chunk_index": index,
        "sentiment_positive_probability": positive,
        "sentiment_negative_probability": negative,
        "sentiment_neutral_probability": neutral,
        "predicted_sentiment": prediction,
        "token_count": tokens,
    }


@pytest.fixture
def chunks():
    return [
        make_chunk(0, 0.8, 0.1, 0.1, 100, "positive"),
        make_chunk(1, 0.2, 0.7, 0.1, 300, "negative"),
    ]


def test_equal_weighted_mean(chunks):
    result = equal_weighted_mean(chunks)

    assert result["sentiment_positive_probability"] == pytest.approx(0.5)
    assert result["sentiment_negative_probability"] == pytest.approx(0.4)
    assert result["sentiment_neutral_probability"] == pytest.approx(0.1)
    assert result["predicted_sentiment"] == "positive"


def test_token_weighted_mean(chunks):
    result = token_count_weighted_mean(chunks)

    assert result["sentiment_positive_probability"] == pytest.approx(0.35)
    assert result["sentiment_negative_probability"] == pytest.approx(0.55)
    assert result["sentiment_neutral_probability"] == pytest.approx(0.1)
    assert result["predicted_sentiment"] == "negative"


def test_majority_vote(chunks):
    result = majority_vote(chunks)

    assert result["predicted_sentiment"] == "negative"
    assert result["vote_counts"] == {
        "positive": 1,
        "negative": 1,
        "neutral": 0,
    }


def test_majority_vote_tie_break(chunks):
    result = majority_vote(
        chunks,
        tie_break=("neutral", "negative", "positive"),
    )

    assert result["predicted_sentiment"] == "negative"


def test_aggregate_article(chunks):
    result = aggregate_article(chunks)

    assert result["article_id"] == 100
    assert result["chunk_count"] == 2
    assert set(result["aggregation_results"]) == {
        "equal_weighted_mean",
        "token_count_weighted_mean",
        "majority_vote",
    }
    assert result["methods_agree"] is False


def test_empty_chunks_rejected():
    with pytest.raises(ValueError):
        aggregate_article([])


def test_duplicate_chunk_indices_rejected(chunks):
    chunks[1]["chunk_index"] = 0

    with pytest.raises(ValueError):
        aggregate_article(chunks)


def test_invalid_probability_rejected(chunks):
    chunks[0]["sentiment_positive_probability"] = 1.5

    with pytest.raises(ValueError):
        equal_weighted_mean(chunks)


def test_invalid_token_count_rejected(chunks):
    chunks[0]["token_count"] = 0

    with pytest.raises(ValueError):
        token_count_weighted_mean(chunks)