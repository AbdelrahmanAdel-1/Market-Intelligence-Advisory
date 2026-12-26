
"""Validate and persist Laya sentiment features against the Ridge dataset."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from egx_mi.features.sentiment_features import (
    SENTIMENT_FEATURES,
    build_daily_sentiment_features,
    expand_article_companies,
)
from egx_mi.models.risk_daily import build_daily_frame
from egx_mi.models.risk_ranker_final_test import FINAL_LAST_PRICE


SENTIMENT_PATH = Path(
    "data/processed/nlp/laya/final_article_sentiment.jsonl"
)

FEATURE_OUTPUT_PATH = Path(
    "data/processed/features/laya_sentiment_features.parquet"
)


def main() -> None:
    print("=" * 65)
    print("LAYA SENTIMENT FEATURE VALIDATION")
    print("=" * 65)

    # 1. Load final article-level sentiment.
    articles = pd.read_json(
        SENTIMENT_PATH,
        lines=True,
    )

    print(f"\nArticles loaded: {len(articles):,}")

    # 2. Expand article-company associations.
    associations = expand_article_companies(articles)

    print(
        f"Article-company associations: {len(associations):,}"
    )
    print(
        "Unique companies in sentiment:",
        associations["company_id"].nunique(),
    )

    # 3. Build the actual Ridge daily frame.
    ridge_frame, ridge_features, company_ids = build_daily_frame(
        FINAL_LAST_PRICE
    )

    trading_dates = pd.DatetimeIndex(
        ridge_frame["trade_date"].drop_duplicates()
    ).sort_values()

    companies = sorted(set(company_ids.values()))

    print(f"\nRidge companies: {len(companies)}")
    print(f"Ridge trading dates: {len(trading_dates)}")
    print(f"Ridge rows: {len(ridge_frame):,}")
    print(
        f"Ridge quantitative features: {len(ridge_features)}"
    )

    # 4. Build daily sentiment features with diagnostics.
    daily = build_daily_sentiment_features(
        associations=associations,
        company_ids=companies,
        trading_dates=trading_dates,
        include_diagnostics=True,
    )

    # 5. Structural validation.
    expected_rows = len(companies) * len(trading_dates)

    assert len(daily) == expected_rows

    assert not daily.duplicated(
        ["company_id", "trade_date"]
    ).any()

    assert daily["company_id"].nunique() == len(companies)
    assert daily["trade_date"].nunique() == len(trading_dates)

    assert daily.groupby("company_id").size().eq(
        len(trading_dates)
    ).all()

    assert set(daily["company_id"]) == set(companies)
    assert set(daily["trade_date"]) == set(trading_dates)

    assert all(
        feature in daily.columns
        for feature in SENTIMENT_FEATURES
    )

    # 6. Validate news intensity.
    assert daily["news_intensity"].notna().all()
    assert (daily["news_intensity"] >= 0).all()

    print("\n" + "=" * 65)
    print("STRUCTURAL VALIDATION")
    print("=" * 65)

    print(f"Expected rows: {expected_rows:,}")
    print(f"Actual rows:   {len(daily):,}")

    print(
        "Unique company-date pairs:",
        daily[["company_id", "trade_date"]]
        .drop_duplicates()
        .shape[0],
    )

    print("All structural checks passed.")

    # 7. Persist only identifiers and the six model features.
    print("\n" + "=" * 65)
    print("PERSISTING SENTIMENT FEATURES")
    print("=" * 65)

    feature_columns = [
        "company_id",
        "trade_date",
        *SENTIMENT_FEATURES,
    ]

    feature_output = daily[feature_columns].copy()

    FEATURE_OUTPUT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    feature_output.to_parquet(
        FEATURE_OUTPUT_PATH,
        index=False,
    )

    print(f"Saved to: {FEATURE_OUTPUT_PATH}")
    print(f"Rows saved: {len(feature_output):,}")
    print(f"Columns saved: {len(feature_output.columns)}")

    # 8. Read back and verify the saved artifact.
    reloaded = pd.read_parquet(FEATURE_OUTPUT_PATH)

    assert len(reloaded) == expected_rows
    assert list(reloaded.columns) == feature_columns

    pd.testing.assert_frame_equal(
        feature_output,
        reloaded,
        check_dtype=True,
        check_exact=False,
        rtol=1e-12,
        atol=1e-12,
    )

    print("Parquet round-trip validation passed.")

    # 9. Feature statistics.
    print("\n" + "=" * 65)
    print("FEATURE SUMMARY")
    print("=" * 65)

    print(
        daily[SENTIMENT_FEATURES]
        .describe()
        .round(4)
        .to_string()
    )

    print("\nMissing values per feature:")

    print(
        daily[SENTIMENT_FEATURES]
        .isna()
        .sum()
        .to_string()
    )

    print(
        "\nCompany-date rows with news:",
        int((daily["news_intensity"] > 0).sum()),
    )

    print(
        "Company-date rows without news:",
        int((daily["news_intensity"] == 0).sum()),
    )

    # 10. Sentiment shock outlier diagnostics.
    print("\n" + "=" * 65)
    print("SENTIMENT SHOCK OUTLIERS")
    print("=" * 65)

    shock_outliers = (
        daily.loc[
            daily["sentiment_shock"].notna(),
            [
                "company_id",
                "trade_date",
                "net_sentiment",
                "sentiment_shock",
                "shock_history_count",
                "shock_history_std",
            ],
        ]
        .assign(
            absolute_shock=lambda df: (
                df["sentiment_shock"].abs()
            )
        )
        .nlargest(15, "absolute_shock")
    )

    if shock_outliers.empty:
        print("No valid sentiment shock observations.")
    else:
        print(shock_outliers.to_string(index=False))

    print("\nAbsolute shock quantiles:")

    print(
        daily["sentiment_shock"]
        .abs()
        .quantile([0.50, 0.75, 0.90, 0.95, 0.99, 1.00])
        .round(4)
        .to_string()
    )

    # 11. Historical observation count distribution.
    print("\n" + "=" * 65)
    print("SHOCK HISTORICAL OBSERVATION COUNTS")
    print("=" * 65)

    print(
        daily["shock_history_count"]
        .describe(
            percentiles=[
                0.25,
                0.50,
                0.75,
                0.90,
                0.95,
                0.99,
            ]
        )
        .round(2)
        .to_string()
    )

    # 12. Historical standard deviation distribution.
    print("\n" + "=" * 65)
    print("SHOCK HISTORICAL STANDARD DEVIATION")
    print("=" * 65)

    valid_std = daily.loc[
        daily["sentiment_shock"].notna(),
        "shock_history_std",
    ]

    print(
        valid_std.describe(
            percentiles=[
                0.01,
                0.05,
                0.10,
                0.25,
                0.50,
                0.75,
            ]
        )
        .round(6)
        .to_string()
    )

    # 13. Sample persisted feature rows.
    print("\n" + "=" * 65)
    print("SAMPLE FEATURE ROWS")
    print("=" * 65)

    print(
        reloaded.head(10).to_string(index=False)
    )

    print("\n" + "=" * 65)
    print("VALIDATION AND PERSISTENCE COMPLETED")
    print("=" * 65)


if __name__ == "__main__":
    main()
