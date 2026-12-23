
import numpy as np
import pandas as pd
import pytest

from egx_mi.features.sentiment_features import (
    SENTIMENT_FEATURES,
    build_daily_sentiment_features,
    expand_article_companies,
)


def make_article(
    article_id,
    company_ids,
    trade_date,
    positive=0.6,
    negative=0.2,
    neutral=0.2,
):
    return {
        "article_id": article_id,
        "company_ids": company_ids,
        "effective_trade_date": trade_date,
        "sentiment_positive_probability": positive,
        "sentiment_negative_probability": negative,
        "sentiment_neutral_probability": neutral,
    }


def make_article_with_sentiment(article_id, company_id, date, sentiment):
    """Create probabilities whose positive-minus-negative equals sentiment."""
    positive = (1 + sentiment) / 2
    negative = (1 - sentiment) / 2

    return make_article(
        article_id,
        [company_id],
        date,
        positive=positive,
        negative=negative,
        neutral=0.0,
    )


def make_associations(articles):
    return expand_article_companies(pd.DataFrame(articles))


def test_expand_single_company_article():
    articles = pd.DataFrame([
        make_article(1, ["COMP_A"], "2022-01-03")
    ])

    result = expand_article_companies(articles)

    assert len(result) == 1
    assert result.iloc[0]["company_id"] == "COMP_A"
    assert result.iloc[0]["trade_date"] == pd.Timestamp("2022-01-03")
    assert result.iloc[0]["article_sentiment"] == pytest.approx(0.4)


def test_expand_multi_company_article():
    articles = pd.DataFrame([
        make_article(1, ["COMP_A", "COMP_B"], "2022-01-03")
    ])

    result = expand_article_companies(articles)

    assert len(result) == 2
    assert set(result["company_id"]) == {"COMP_A", "COMP_B"}
    assert result["article_id"].nunique() == 1


def test_reject_duplicate_article_ids():
    article = make_article(1, ["COMP_A"], "2022-01-03")
    articles = pd.DataFrame([article, article])

    with pytest.raises(ValueError, match="Duplicate article_id"):
        expand_article_companies(articles)


def test_reject_invalid_probability_sum():
    articles = pd.DataFrame([
        make_article(
            1,
            ["COMP_A"],
            "2022-01-03",
            positive=0.6,
            negative=0.3,
            neutral=0.2,
        )
    ])

    with pytest.raises(ValueError, match="do not sum to 1"):
        expand_article_companies(articles)


def test_daily_aggregation():
    articles = pd.DataFrame([
        make_article_with_sentiment(1, "COMP_A", "2022-01-03", 0.2),
        make_article_with_sentiment(2, "COMP_A", "2022-01-03", 0.6),
    ])

    associations = make_associations(articles)

    result = build_daily_sentiment_features(
        associations,
        ["COMP_A"],
        pd.DatetimeIndex(["2022-01-03"]),
    )

    row = result.iloc[0]

    assert row["net_sentiment"] == pytest.approx(0.4)
    assert row["negative_sentiment"] == pytest.approx(0.3)
    assert row["sentiment_dispersion"] == pytest.approx(
        np.std([0.2, 0.6], ddof=1)
    )
    assert row["news_intensity"] == pytest.approx(np.log1p(2))


def test_missing_news_date_has_zero_intensity_and_missing_sentiment():
    articles = pd.DataFrame([
        make_article(1, ["COMP_A"], "2022-01-03")
    ])

    associations = make_associations(articles)

    dates = pd.date_range("2022-01-03", periods=2, freq="B")

    result = build_daily_sentiment_features(
        associations,
        ["COMP_A"],
        dates,
    )

    missing_day = result.loc[
        result["trade_date"] == dates[1]
    ].iloc[0]

    assert missing_day["news_intensity"] == 0
    assert pd.isna(missing_day["net_sentiment"])
    assert pd.isna(missing_day["negative_sentiment"])
    assert pd.isna(missing_day["sentiment_dispersion"])


def test_trend_uses_previous_five_trading_sessions():
    dates = pd.bdate_range("2022-01-03", periods=7)

    articles = []

    # The first date must not enter the five-session historical window.
    articles.append(
        make_article_with_sentiment(1, "COMP_A", dates[0], -0.8)
    )

    # Previous five sessions all have sentiment 0.2.
    for i in range(1, 6):
        articles.append(
            make_article_with_sentiment(
                i + 1, "COMP_A", dates[i], 0.2
            )
        )

    # Current sentiment is 0.7.
    articles.append(
        make_article_with_sentiment(7, "COMP_A", dates[6], 0.7)
    )

    result = build_daily_sentiment_features(
        make_associations(pd.DataFrame(articles)),
        ["COMP_A"],
        dates,
    )

    current = result.iloc[-1]

    assert current["sentiment_trend"] == pytest.approx(0.7 - 0.2)


def test_shock_uses_previous_twenty_trading_sessions():
    dates = pd.bdate_range("2022-01-03", periods=22)

    historical_sentiments = [
        -0.5 + i * 0.04 for i in range(20)
    ]

    articles = [
        make_article_with_sentiment(
            i + 1, "COMP_A", dates[i], sentiment
        )
        for i, sentiment in enumerate(historical_sentiments)
    ]

    # The final historical date has a distinct value.
    articles.append(
        make_article_with_sentiment(21, "COMP_A", dates[20], 0.1)
    )

    # Current date: shock should compare against the previous 20 sessions.
    articles.append(
        make_article_with_sentiment(22, "COMP_A", dates[21], 0.9)
    )

    result = build_daily_sentiment_features(
        make_associations(pd.DataFrame(articles)),
        ["COMP_A"],
        dates,
    )

    current = result.iloc[-1]
    previous_20 = historical_sentiments[1:] + [0.1]

    expected_mean = np.mean(previous_20)
    expected_std = np.std(previous_20, ddof=1)
    expected_shock = (0.9 - expected_mean) / expected_std

    assert current["sentiment_shock"] == pytest.approx(expected_shock)


def test_output_preserves_complete_company_date_grid():
    dates = pd.bdate_range("2022-01-03", periods=10)

    articles = pd.DataFrame([
        make_article(1, ["COMP_A"], dates[0]),
        make_article(2, ["COMP_B"], dates[1]),
    ])

    result = build_daily_sentiment_features(
        make_associations(articles),
        ["COMP_A", "COMP_B", "COMP_C"],
        dates,
    )

    assert len(result) == 3 * 10
    assert result["company_id"].nunique() == 3
    assert result["trade_date"].nunique() == 10
    assert result.groupby("company_id").size().eq(10).all()
    assert list(result.columns) == [
        "company_id",
        "trade_date",
        *SENTIMENT_FEATURES,
    ]
