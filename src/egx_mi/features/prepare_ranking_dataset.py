
"""Prepare the POC ranking dataset for LambdaMART.

Inputs:
- data/processed/poc_features/poc_features_all.csv
- public.poc_target_calculations
- public.company_aliases

Outputs:
- data/processed/ranking/ranking_dataset.csv
- data/processed/ranking/ranking_features.txt
- data/processed/ranking/ranking_groups.txt
- data/processed/ranking/ranking_dataset_report.json
"""

import json

import pandas as pd

from egx_mi.config import ROOT
from egx_mi.db import read_sql


FEATURES_PATH = (
    ROOT / "data" / "processed" / "poc_features" / "poc_features_all.csv"
)
OUTPUT_DIR = ROOT / "data" / "processed" / "ranking"

START_DATE = "2021-08-01"
END_DATE = "2022-07-31"

EXPECTED_COMPANIES = 15
EXPECTED_FEATURES = 157
EXPECTED_ROWS = 3645
EXPECTED_VALID_ROWS = 3555
EXPECTED_GROUP_SIZE = 15

TARGET_COLUMNS = [
    "daily_adjusted_return",
    "volatility_20d",
    "volatility_floor_p20",
    "adjusted_volatility",
    "forward_return_5d",
    "risk_adjusted_return",
]

IDENTIFIER_COLUMNS = ["company_id", "instrument", "trade_date"]
EXCLUDED_FEATURE_COLUMNS = ["instrument", "date", "LABEL0"]


def load_features():
    if not FEATURES_PATH.exists():
        raise FileNotFoundError(
            f"Feature dataset not found: {FEATURES_PATH}"
        )

    features = pd.read_csv(FEATURES_PATH)

    required = {"instrument", "date", "LABEL0"}
    missing = required - set(features.columns)

    if missing:
        raise ValueError(
            f"Feature dataset is missing required columns: {sorted(missing)}"
        )

    features["instrument"] = (
        features["instrument"].astype(str).str.strip().str.upper()
    )
    features["date"] = pd.to_datetime(features["date"]).dt.normalize()

    feature_columns = [
        column
        for column in features.columns
        if column not in EXCLUDED_FEATURE_COLUMNS
    ]

    if len(feature_columns) != EXPECTED_FEATURES:
        raise ValueError(
            f"Expected {EXPECTED_FEATURES} features, "
            f"found {len(feature_columns)}."
        )

    if len(features) != EXPECTED_ROWS:
        raise ValueError(
            f"Expected {EXPECTED_ROWS} feature rows, found {len(features)}."
        )

    if features.duplicated(["instrument", "date"]).any():
        raise ValueError("Duplicate instrument-date rows in feature dataset.")

    return features, feature_columns


def load_targets(instruments):
    query = """
        SELECT
            UPPER(BTRIM(a.alias)) AS instrument,
            t.company_id,
            t.trade_date,
            t.daily_adjusted_return,
            t.volatility_20d,
            t.volatility_floor_p20,
            t.adjusted_volatility,
            t.forward_return_5d,
            t.risk_adjusted_return
        FROM company_aliases a
        JOIN poc_target_calculations t
            ON t.company_id = a.company_id
            AND (
                a.valid_from IS NULL
                OR a.valid_from <= t.trade_date
            )
            AND (
                a.valid_to IS NULL
                OR a.valid_to >= t.trade_date
            )
        WHERE LOWER(a.alias_type) = 'ticker'
            AND UPPER(BTRIM(a.alias)) = ANY(%s)
            AND t.trade_date BETWEEN %s AND %s
        ORDER BY t.trade_date, instrument
    """

    targets = read_sql(
        query,
        params=(instruments, START_DATE, END_DATE),
    )

    if targets.empty:
        raise ValueError("No US-01 target records were returned.")

    targets["instrument"] = (
        targets["instrument"].astype(str).str.strip().str.upper()
    )
    targets["trade_date"] = pd.to_datetime(
        targets["trade_date"]
    ).dt.normalize()

    if targets.duplicated(["instrument", "trade_date"]).any():
        duplicates = targets.loc[
            targets.duplicated(
                ["instrument", "trade_date"], keep=False
            )
        ]
        raise ValueError(
            "Duplicate ticker-date target mappings detected:\n"
            + duplicates.to_string(index=False)
        )

    return targets


def build_ranking_dataset():
    print("Loading Alpha158EGX features...")
    features, feature_columns = load_features()

    instruments = sorted(features["instrument"].unique().tolist())

    if len(instruments) != EXPECTED_COMPANIES:
        raise ValueError(
            f"Expected {EXPECTED_COMPANIES} companies, "
            f"found {len(instruments)}."
        )

    print("Loading US-01 targets from PostgreSQL...")
    targets = load_targets(instruments)

    if len(targets) != EXPECTED_ROWS:
        raise ValueError(
            f"Expected {EXPECTED_ROWS} target rows, found {len(targets)}."
        )

    print("Joining features and targets...")
    merged = features.merge(
        targets,
        left_on=["instrument", "date"],
        right_on=["instrument", "trade_date"],
        how="outer",
        validate="one_to_one",
        indicator=True,
    )

    unmatched = merged["_merge"].value_counts().to_dict()

    if not (merged["_merge"] == "both").all():
        raise ValueError(
            f"Feature-target join is incomplete: {unmatched}"
        )

    merged = merged.drop(columns=["_merge"])

    if merged["company_id"].isna().any():
        raise ValueError("Some joined rows have no company_id.")

    # Keep only rows with a valid US-01 ranking target.
    valid = merged.loc[
        merged["risk_adjusted_return"].notna()
    ].copy()

    if len(valid) != EXPECTED_VALID_ROWS:
        raise ValueError(
            f"Expected {EXPECTED_VALID_ROWS} valid rows, "
            f"found {len(valid)}."
        )

    # Every valid ranking date must contain all 15 companies.
    daily_counts = valid.groupby("trade_date").size()

    if not (daily_counts == EXPECTED_GROUP_SIZE).all():
        raise ValueError(
            "Incomplete ranking groups detected:\n"
            + daily_counts[daily_counts != EXPECTED_GROUP_SIZE].to_string()
        )

    # Rank targets descending; resolve ties by ticker ascending.
    valid = valid.sort_values(
        ["trade_date", "risk_adjusted_return", "instrument"],
        ascending=[True, False, True],
        kind="mergesort",
    ).reset_index(drop=True)

    valid["_daily_rank"] = (
        valid.groupby("trade_date").cumcount()
    )

    valid["relevance_grade"] = (
        4 - (valid["_daily_rank"] // 3)
    ).astype("int8")

    # Remove temporary rank column.
    valid = valid.drop(columns=["_daily_rank"])

    # Explicit output column order.
    output_columns = (
        IDENTIFIER_COLUMNS
        + TARGET_COLUMNS
        + ["relevance_grade"]
        + feature_columns
    )

    ranking = valid[output_columns].copy()

    # LightGBM groups correspond to contiguous dates.
    groups = (
        ranking.groupby("trade_date", sort=True)
        .size()
        .astype(int)
        .tolist()
    )

    if len(groups) != 237:
        raise ValueError(
            f"Expected 237 ranking groups, found {len(groups)}."
        )

    if sum(groups) != len(ranking):
        raise ValueError("Group sizes do not sum to dataset row count.")

    if any(size != EXPECTED_GROUP_SIZE for size in groups):
        raise ValueError("Unexpected LightGBM group size.")

    # Verify every date has exactly three observations per grade.
    grade_counts = (
        ranking.groupby(["trade_date", "relevance_grade"])
        .size()
    )

    if not (grade_counts == 3).all():
        raise ValueError(
            "Each date must have exactly three companies per grade."
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    dataset_path = OUTPUT_DIR / "ranking_dataset.csv"
    features_path = OUTPUT_DIR / "ranking_features.txt"
    groups_path = OUTPUT_DIR / "ranking_groups.txt"
    report_path = OUTPUT_DIR / "ranking_dataset_report.json"

    ranking.to_csv(
        dataset_path,
        index=False,
        float_format="%.10g",
    )

    features_path.write_text(
        "\n".join(feature_columns) + "\n",
        encoding="utf-8",
    )

    groups_path.write_text(
        "\n".join(map(str, groups)) + "\n",
        encoding="utf-8",
    )

    missing_feature_values = (
        ranking[feature_columns].isna().sum()
    )
    missing_feature_values = {
        column: int(count)
        for column, count in missing_feature_values.items()
        if count > 0
    }

    report = {
        "source_features": str(FEATURES_PATH.relative_to(ROOT)),
        "source_target_table": "public.poc_target_calculations",
        "evaluation_start": START_DATE,
        "evaluation_end": END_DATE,
        "companies": len(instruments),
        "feature_count": len(feature_columns),
        "original_feature_rows": len(features),
        "original_target_rows": len(targets),
        "valid_ranking_rows": len(ranking),
        "excluded_missing_targets": len(merged) - len(ranking),
        "ranking_dates": len(groups),
        "group_sizes": sorted(set(groups)),
        "relevance_grades": {
            str(grade): int(count)
            for grade, count in ranking["relevance_grade"]
            .value_counts()
            .sort_index()
            .items()
        },
        "label_gain": [0, 1, 3, 7, 15],
        "missing_feature_values": missing_feature_values,
        "model_input_columns": feature_columns,
        "target_column": "risk_adjusted_return",
        "relevance_column": "relevance_grade",
        "excluded_feature_label": "LABEL0",
    }

    report_path.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    print("\nRanking dataset successfully created.")
    print(f"Dataset: {dataset_path}")
    print(f"Feature list: {features_path}")
    print(f"Group sizes: {groups_path}")
    print(f"Validation report: {report_path}")

    print("\nSummary")
    print(f"Companies: {len(instruments)}")
    print(f"Features: {len(feature_columns)}")
    print(f"Rows: {len(ranking)}")
    print(f"Ranking dates: {len(groups)}")
    print(f"Group sizes: {sorted(set(groups))}")
    print(f"Excluded missing targets: {len(merged) - len(ranking)}")
    print(f"Missing feature values: {int(ranking[feature_columns].isna().sum().sum())}")


if __name__ == "__main__":
    build_ranking_dataset()
