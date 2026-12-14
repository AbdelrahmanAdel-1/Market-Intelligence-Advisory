
"""
Calculate US-01 volatility-adjusted forward return targets.

Source:
    poc_stock_prices_daily

Updated columns:
    daily_adjusted_return
    volatility_20d
    volatility_floor_p20
    adjusted_volatility
    forward_return_5d
    risk_adjusted_return

The script is idempotent: it recalculates values from adjusted_close
and updates existing rows using (company_id, trade_date).

Run:
    python -m egx_mi.evaluation.calculate_us01_targets
"""

from __future__ import annotations

from decimal import Decimal

import numpy as np
import pandas as pd

from egx_mi.db import connect, read_sql


# ---------------------------------------------------------
# Configuration
# ---------------------------------------------------------

TICKERS = [
    "ABUK", "ASCM", "COMI", "EAST", "EGAL",
    "ETEL", "GBCO", "HRHO", "ISPH", "MASR",
    "PHAR", "PHDC", "SKPC", "SUGR", "SWDY",
]

EVALUATION_START = pd.Timestamp("2021-08-01")
EVALUATION_END = pd.Timestamp("2022-07-31")

EXPECTED_ROWS_PER_COMPANY = 318
EXPECTED_WARMUP_ROWS = 75
EXPECTED_EVALUATION_ROWS = 243

VOLATILITY_WINDOW = 20
FORWARD_HORIZON = 5
CROSS_SECTIONAL_PERCENTILE = 0.20


# ---------------------------------------------------------
# Data loading and validation
# ---------------------------------------------------------

def load_poc_prices() -> pd.DataFrame:
    """Load adjusted closing prices for the agreed POC universe."""

    query = """
        SELECT
            company_id,
            ticker,
            trade_date,
            adjusted_close
        FROM poc_stock_prices_daily
        WHERE ticker = ANY(%s)
        ORDER BY ticker, trade_date;
    """

    df = read_sql(query, (TICKERS,))

    if df.empty:
        raise ValueError("No POC price records were found.")

    df["trade_date"] = pd.to_datetime(df["trade_date"])
    # PostgreSQL NUMERIC values are returned as Decimal objects.
    # Convert to float64 for Pandas/NumPy rolling calculations.
    df["adjusted_close"] = pd.to_numeric(
        df["adjusted_close"],
        errors="raise"
    ).astype("float64")
    actual_tickers = set(df["ticker"].unique())
    expected_tickers = set(TICKERS)

    if actual_tickers != expected_tickers:
        missing = expected_tickers - actual_tickers
        unexpected = actual_tickers - expected_tickers

        raise ValueError(
            f"Ticker mismatch. Missing: {missing}; unexpected: {unexpected}"
        )

    counts = df.groupby("ticker").size()

    if not (counts == EXPECTED_ROWS_PER_COMPANY).all():
        raise ValueError(
            "Unexpected row count per company:\n"
            f"{counts.to_string()}"
        )

    company_mapping = df.groupby("ticker")["company_id"].nunique()

    if not (company_mapping == 1).all():
        raise ValueError("A ticker maps to multiple company IDs.")

    if df.duplicated(["company_id", "trade_date"]).any():
        raise ValueError("Duplicate company/date records detected.")

    if df["adjusted_close"].isna().any():
        raise ValueError("Missing adjusted_close values detected.")

    if (df["adjusted_close"] <= 0).any():
        raise ValueError("Non-positive adjusted_close values detected.")

    # All companies must have the same trading-date observations.
    dates_by_ticker = {
        ticker: set(group["trade_date"])
        for ticker, group in df.groupby("ticker")
    }

    reference_dates = dates_by_ticker[TICKERS[0]]

    for ticker, dates in dates_by_ticker.items():
        if dates != reference_dates:
            raise ValueError(
                f"Trading-date mismatch for {ticker}."
            )

    evaluation_mask = (
        (df["trade_date"] >= EVALUATION_START)
        & (df["trade_date"] <= EVALUATION_END)
    )

    evaluation_counts = (
        df.loc[evaluation_mask]
        .groupby("ticker")
        .size()
    )

    if not (evaluation_counts == EXPECTED_EVALUATION_ROWS).all():
        raise ValueError(
            "Unexpected evaluation-period row counts:\n"
            f"{evaluation_counts.to_string()}"
        )

    warmup_counts = (
        df.loc[df["trade_date"] < EVALUATION_START]
        .groupby("ticker")
        .size()
    )

    if not (warmup_counts == EXPECTED_WARMUP_ROWS).all():
        raise ValueError(
            "Unexpected warm-up row counts:\n"
            f"{warmup_counts.to_string()}"
        )

    print("Input validation passed.")
    print(f"Companies: {len(actual_tickers)}")
    print(f"Total records: {len(df)}")
    print(f"Warm-up records: {EXPECTED_WARMUP_ROWS} per company")
    print(f"Evaluation records: {EXPECTED_EVALUATION_ROWS} per company")

    return df


# ---------------------------------------------------------
# Calculations
# ---------------------------------------------------------

def calculate_targets(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate all six US-01 terms."""

    df = df.copy()

    df = df.sort_values(
        ["ticker", "trade_date"]
    ).reset_index(drop=True)

    # Initialize all calculated columns.
    calculated_columns = [
        "daily_adjusted_return",
        "volatility_20d",
        "volatility_floor_p20",
        "adjusted_volatility",
        "forward_return_5d",
        "risk_adjusted_return",
    ]

    for column in calculated_columns:
        df[column] = np.nan

    # Calculate daily returns and rolling volatility per company.
    for _, indices in df.groupby("ticker").groups.items():

        prices = df.loc[indices, "adjusted_close"]

        daily_returns = prices.pct_change(fill_method=None)

        volatility = daily_returns.rolling(
            window=VOLATILITY_WINDOW,
            min_periods=VOLATILITY_WINDOW,
        ).std(ddof=1)

        df.loc[indices, "daily_adjusted_return"] = (
            daily_returns.to_numpy()
        )

        df.loc[indices, "volatility_20d"] = (
            volatility.to_numpy()
        )

        # Documented forward-return alignment:
        # AdjClose[t+6] / AdjClose[t+1] - 1
        future_close = prices.shift(-6)
        first_future_close = prices.shift(-1)

        forward_return = (
            future_close / first_future_close
        ) - 1

        df.loc[indices, "forward_return_5d"] = (
            forward_return.to_numpy()
        )

    # Restrict target-related calculations to evaluation dates.
    evaluation_mask = (
        (df["trade_date"] >= EVALUATION_START)
        & (df["trade_date"] <= EVALUATION_END)
    )

    evaluation = df.loc[evaluation_mask].copy()

    # Daily cross-sectional 20th percentile.
    daily_floor = (
        evaluation
        .groupby("trade_date")["volatility_20d"]
        .transform(
            lambda values: values.quantile(
                CROSS_SECTIONAL_PERCENTILE,
                interpolation="linear",
            )
        )
    )

    df.loc[evaluation.index, "volatility_floor_p20"] = (
        daily_floor.to_numpy()
    )

    # Adjusted volatility = max(individual volatility, daily floor).
    adjusted_volatility = np.maximum(
        evaluation["volatility_20d"].to_numpy(),
        daily_floor.to_numpy(),
    )

    df.loc[evaluation.index, "adjusted_volatility"] = (
        adjusted_volatility
    )

    # Final volatility-adjusted forward return.
    valid_target = (
        evaluation["forward_return_5d"].notna()
        & pd.Series(adjusted_volatility, index=evaluation.index).gt(0)
    )

    target_values = pd.Series(
        np.nan,
        index=evaluation.index,
        dtype="float64",
    )

    target_values.loc[valid_target] = (
        evaluation.loc[valid_target, "forward_return_5d"]
        / (
            pd.Series(
                adjusted_volatility,
                index=evaluation.index,
            ).loc[valid_target]
            * np.sqrt(FORWARD_HORIZON)
        )
    )

    df.loc[evaluation.index, "risk_adjusted_return"] = (
        target_values
    )

    # Keep forward-return and final-target values outside
    # the evaluation period NULL.
    outside_evaluation = ~evaluation_mask

    df.loc[outside_evaluation, "forward_return_5d"] = np.nan
    df.loc[outside_evaluation, "risk_adjusted_return"] = np.nan

    return df


# ---------------------------------------------------------
# Database update
# ---------------------------------------------------------

def to_db_numeric(value):
    """Convert calculated values to Decimal for PostgreSQL NUMERIC."""

    if pd.isna(value):
        return None

    return Decimal(str(float(value)))


def update_database(df: pd.DataFrame) -> int:
    """Update existing POC rows without inserting new records."""

    update_query = """
        UPDATE poc_stock_prices_daily
        SET
            daily_adjusted_return = %s,
            volatility_20d = %s,
            volatility_floor_p20 = %s,
            adjusted_volatility = %s,
            forward_return_5d = %s,
            risk_adjusted_return = %s
        WHERE company_id = %s
          AND trade_date = %s;
    """

    columns = [
        "daily_adjusted_return",
        "volatility_20d",
        "volatility_floor_p20",
        "adjusted_volatility",
        "forward_return_5d",
        "risk_adjusted_return",
    ]

    records = []

    for row in df.itertuples(index=False):
        values = [
            to_db_numeric(getattr(row, column))
            for column in columns
        ]

        records.append(
            (
                *values,
                row.company_id,
                row.trade_date.date(),
            )
        )

    with connect() as conn:
        with conn.cursor() as cur:
            cur.executemany(update_query, records)

            updated_rows = cur.rowcount

            if updated_rows != len(df):
                raise RuntimeError(
                    f"Expected {len(df)} updated rows, "
                    f"but PostgreSQL reported {updated_rows}."
                )

    return updated_rows


# ---------------------------------------------------------
# Result validation
# ---------------------------------------------------------

def validate_results():
    """Validate stored US-01 calculations."""

    query = """
        SELECT
            ticker,
            COUNT(*) FILTER (
                WHERE trade_date BETWEEN %s AND %s
            ) AS evaluation_rows,

            COUNT(*) FILTER (
                WHERE trade_date BETWEEN %s AND %s
                  AND daily_adjusted_return IS NOT NULL
            ) AS valid_daily_returns,

            COUNT(*) FILTER (
                WHERE trade_date BETWEEN %s AND %s
                  AND volatility_20d IS NOT NULL
            ) AS valid_volatility,

            COUNT(*) FILTER (
                WHERE trade_date BETWEEN %s AND %s
                  AND volatility_floor_p20 IS NOT NULL
            ) AS valid_volatility_floors,

            COUNT(*) FILTER (
                WHERE trade_date BETWEEN %s AND %s
                  AND adjusted_volatility IS NOT NULL
            ) AS valid_adjusted_volatility,

            COUNT(*) FILTER (
                WHERE trade_date BETWEEN %s AND %s
                  AND forward_return_5d IS NOT NULL
            ) AS valid_forward_returns,

            COUNT(*) FILTER (
                WHERE trade_date BETWEEN %s AND %s
                  AND risk_adjusted_return IS NOT NULL
            ) AS valid_targets

        FROM poc_stock_prices_daily
        WHERE ticker = ANY(%s)
        GROUP BY ticker
        ORDER BY ticker;
    """

    params = (
        EVALUATION_START.date(), EVALUATION_END.date(),
        EVALUATION_START.date(), EVALUATION_END.date(),
        EVALUATION_START.date(), EVALUATION_END.date(),
        EVALUATION_START.date(), EVALUATION_END.date(),
        EVALUATION_START.date(), EVALUATION_END.date(),
        EVALUATION_START.date(), EVALUATION_END.date(),
        EVALUATION_START.date(), EVALUATION_END.date(),
        TICKERS,
    )

    results = read_sql(query, params)

    print("\nUS-01 validation results:")
    print(results.to_string(index=False))

    expected_valid_targets = 237
    expected_valid_targets_total = 3555

    if not (results["evaluation_rows"] == 243).all():
        raise RuntimeError("Evaluation row count validation failed.")

    if not (results["valid_forward_returns"] == expected_valid_targets).all():
        raise RuntimeError("Forward-return validation failed.")

    if not (results["valid_targets"] == expected_valid_targets).all():
        raise RuntimeError("Risk-adjusted target validation failed.")

    if results["valid_targets"].sum() != expected_valid_targets_total:
        raise RuntimeError("Total target count validation failed.")

    print("\nAll US-01 validation checks passed.")


# ---------------------------------------------------------
# Main
# ---------------------------------------------------------

def main():
    print("Starting US-01 target calculation...")

    df = load_poc_prices()

    calculated = calculate_targets(df)

    updated_rows = update_database(calculated)

    print(f"\nSuccessfully updated {updated_rows} existing POC rows.")

    validate_results()

    print("\nUS-01 calculation completed successfully.")


if __name__ == "__main__":
    main()
