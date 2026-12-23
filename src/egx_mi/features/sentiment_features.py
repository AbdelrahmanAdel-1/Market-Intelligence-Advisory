
"""Feature engineering for article-level Laya sentiment.

Converts article sentiment into company-date features for the Ridge
volatility-ranking ablation experiments.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


PROBABILITY_COLUMNS = [
    "sentiment_positive_probability",
    "sentiment_negative_probability",
    "sentiment_neutral_probability",
]

SENTIMENT_FEATURES = [
    "net_sentiment",
    "negative_sentiment",
    "news_intensity",
    "sentiment_dispersion",
    "sentiment_trend",
    "sentiment_shock",
]

SHOCK_DIAGNOSTIC_COLUMNS = [
    "shock_history_count",
    "shock_history_std",
]


def expand_article_companies(articles: pd.DataFrame) -> pd.DataFrame:
    """Expand each article into one row per associated company."""

    required = [
        "article_id",
        "company_ids",
        "effective_trade_date",
        *PROBABILITY_COLUMNS,
    ]

    missing = set(required) - set(articles.columns)

    if missing:
        raise ValueError(
            f"Missing required columns: {sorted(missing)}"
        )

    data = articles[required].copy()

    if data["article_id"].duplicated().any():
        raise ValueError("Duplicate article_id values found.")

    if data["company_ids"].isna().any():
        raise ValueError("Missing company_ids found.")

    valid_company_arrays = data["company_ids"].map(
        lambda value: isinstance(
            value, (list, tuple, np.ndarray)
        )
        and len(value) > 0
    )

    if not valid_company_arrays.all():
        raise ValueError(
            "Every article must have a non-empty company_ids array."
        )

    data["effective_trade_date"] = pd.to_datetime(
        data["effective_trade_date"],
        errors="raise",
    ).dt.normalize()

    for column in PROBABILITY_COLUMNS:
        data[column] = pd.to_numeric(
            data[column],
            errors="raise",
        )

        if not np.isfinite(data[column]).all():
            raise ValueError(
                f"Non-finite values in {column}."
            )

        if not data[column].between(0, 1).all():
            raise ValueError(
                f"Probabilities outside [0, 1] in {column}."
            )

    probability_sum = data[PROBABILITY_COLUMNS].sum(axis=1)

    if not np.allclose(
        probability_sum,
        1.0,
        atol=0.001,
    ):
        raise ValueError(
            "Sentiment probabilities do not sum to 1."
        )

    data = data.explode("company_ids").rename(
        columns={
            "company_ids": "company_id",
            "effective_trade_date": "trade_date",
        }
    )

    if data["company_id"].isna().any():
        raise ValueError("Empty company association found.")

    if data.duplicated(
        ["article_id", "company_id"]
    ).any():
        raise ValueError(
            "Duplicate article-company association found."
        )

    data["article_sentiment"] = (
        data["sentiment_positive_probability"]
        - data["sentiment_negative_probability"]
    )

    return data.sort_values(
        ["trade_date", "company_id", "article_id"]
    ).reset_index(drop=True)


def build_daily_sentiment_features(
    associations: pd.DataFrame,
    company_ids: list[str],
    trading_dates: pd.DatetimeIndex,
    include_diagnostics: bool = False,
) -> pd.DataFrame:
    """Build six sentiment features on the complete Ridge calendar.

    Historical trend and shock calculations use previous Ridge trading
    sessions only. Missing-news dates remain missing for sentiment
    statistics. Diagnostic columns are optional and excluded by default.
    """

    companies = sorted(set(company_ids))

    dates = pd.DatetimeIndex(
        pd.to_datetime(trading_dates)
    ).normalize().sort_values().unique()

    if not companies or len(dates) == 0:
        raise ValueError(
            "Company universe and trading calendar cannot be empty."
        )

    if associations.duplicated(
        ["article_id", "company_id"]
    ).any():
        raise ValueError(
            "Duplicate article-company associations found."
        )

    unknown = set(associations["company_id"]) - set(companies)

    if unknown:
        raise ValueError(
            f"Unknown company IDs: {sorted(unknown)}"
        )

    association_dates = pd.DatetimeIndex(
        pd.to_datetime(associations["trade_date"])
    ).normalize()

    outside_dates = set(association_dates) - set(dates)

    if outside_dates:
        raise ValueError(
            "Sentiment dates outside Ridge calendar: "
            f"{sorted(outside_dates)}"
        )

    # Aggregate article-level sentiment by company and trading date.
    grouped = associations.groupby(
        ["company_id", "trade_date"],
        sort=False,
    )

    daily = grouped.agg(
        net_sentiment=("article_sentiment", "mean"),
        negative_sentiment=(
            "sentiment_negative_probability",
            "mean",
        ),
        sentiment_dispersion=(
            "article_sentiment",
            "std",
        ),
        article_count=("article_id", "nunique"),
    )

    # Construct the complete company-date grid.
    index = pd.MultiIndex.from_product(
        [companies, dates],
        names=["company_id", "trade_date"],
    )

    result = daily.reindex(index).reset_index()

    # No news means zero intensity.
    # Other sentiment features remain NaN.
    result["article_count"] = (
        result["article_count"]
        .fillna(0)
        .astype(int)
    )

    result["news_intensity"] = np.log1p(
        result["article_count"]
    )

    result = result.sort_values(
        ["company_id", "trade_date"]
    ).reset_index(drop=True)

    # Shift before rolling so the current date is excluded.
    grouped_result = result.groupby(
        "company_id",
        sort=False,
    )

    previous = grouped_result["net_sentiment"].shift(1)

    # Feature 5: Sentiment trend.
    # Current sentiment minus the mean of previous five sessions.
    previous_mean_5 = (
        previous.groupby(result["company_id"])
        .transform(
            lambda values: values.rolling(
                window=5,
                min_periods=1,
            ).mean()
        )
    )

    result["sentiment_trend"] = (
        result["net_sentiment"] - previous_mean_5
    )

    # Feature 6: Sentiment shock.
    # Standardize current sentiment against previous 20 sessions.
    previous_mean_20 = (
        previous.groupby(result["company_id"])
        .transform(
            lambda values: values.rolling(
                window=20,
                min_periods=2,
            ).mean()
        )
    )

    previous_std_20 = (
        previous.groupby(result["company_id"])
        .transform(
            lambda values: values.rolling(
                window=20,
                min_periods=2,
            ).std(ddof=1)
        )
    )

    # Diagnostic: number of available historical sentiment observations.
    previous_count_20 = (
        previous.groupby(result["company_id"])
        .transform(
            lambda values: values.rolling(
                window=20,
                min_periods=1,
            ).count()
        )
    )

    result["shock_history_count"] = previous_count_20
    result["shock_history_std"] = previous_std_20

    result["sentiment_shock"] = (
        (
            result["net_sentiment"] - previous_mean_20
        )
        / previous_std_20.replace(0, np.nan)
    )

    # The default output contains exactly the six model features.
    output_columns = [
        "company_id",
        "trade_date",
        *SENTIMENT_FEATURES,
    ]

    # Diagnostics are included only when explicitly requested.
    if include_diagnostics:
        output_columns.extend(SHOCK_DIAGNOSTIC_COLUMNS)

    return result[output_columns].sort_values(
        ["trade_date", "company_id"]
    ).reset_index(drop=True)
