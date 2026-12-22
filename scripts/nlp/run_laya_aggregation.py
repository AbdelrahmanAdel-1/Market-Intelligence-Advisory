#!/usr/bin/env python3
"""Run Stage 3: aggregate Laya chunk predictions into article-level sentiment."""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from egx_mi.nlp.laya.aggregation import (
    CLASSES,
    PROBABILITY_FIELDS,
    aggregate_article,
)

DEFAULT_PRIMARY_METHOD = "token_count_weighted_mean"

SUPPORTED_METHODS = {
    "equal_weighted_mean",
    "token_count_weighted_mean",
    "majority_vote",
}


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)

    p.add_argument(
        "--input-dir",
        type=Path,
        help="Directory containing Stage 1 and Stage 2 outputs",
    )

    p.add_argument(
        "--output-dir",
        type=Path,
        help="Directory for Stage 3 outputs",
    )

    p.add_argument(
        "--primary-method",
        choices=sorted(SUPPORTED_METHODS),
        default=DEFAULT_PRIMARY_METHOD,
        help="Aggregation method used in the primary article-level output",
    )

    return p


def load_config() -> dict[str, Any]:
    try:
        import yaml
    except ImportError as exc:
        raise RuntimeError(
            "PyYAML is required to read config/nlp/laya.yaml"
        ) from exc

    path = ROOT / "config/nlp/laya.yaml"

    if not path.is_file():
        raise FileNotFoundError(f"Configuration not found: {path}")

    config = yaml.safe_load(path.read_text(encoding="utf-8"))

    if not isinstance(config, dict):
        raise ValueError("Invalid Laya configuration")

    return config


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(f"Required input file not found: {path}")

    rows = []

    with path.open(encoding="utf-8-sig") as f:
        for line_number, line in enumerate(f, 1):
            if not line.strip():
                continue

            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Malformed JSONL in {path.name}, line {line_number}: {exc}"
                ) from exc

            if not isinstance(record, dict):
                raise ValueError(
                    f"Expected JSON object in {path.name}, line {line_number}"
                )

            rows.append(record)

    return rows


def read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"Required report not found: {path}")

    data = json.loads(path.read_text(encoding="utf-8"))

    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path.name}")

    return data


def normalize_id(value: Any) -> str:
    if value is None:
        raise ValueError("Article ID cannot be null")

    result = str(value).strip()

    if not result:
        raise ValueError("Article ID cannot be empty")

    return result


def validate_probability_record(
    prediction: dict[str, Any],
) -> dict[str, float]:

    probabilities = {}

    for name in CLASSES:
        field = PROBABILITY_FIELDS[name]

        try:
            value = float(prediction[field])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(
                f"Missing or invalid probability field: {field}"
            ) from exc

        if not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError(
                f"Invalid probability {field}: {value}"
            )

        probabilities[name] = value

    total = sum(probabilities.values())

    if not math.isclose(total, 1.0, abs_tol=1e-3):
        raise ValueError(
            f"Probabilities do not sum to 1: {total}"
        )

    return probabilities


def validate_inputs(
    chunks: list[dict[str, Any]],
    predictions: list[dict[str, Any]],
    articles: list[dict[str, Any]],
    stage1_report: dict[str, Any],
    stage2_report: dict[str, Any],
) -> dict[str, Any]:

    if stage1_report.get("total_chunks") != len(chunks):
        raise ValueError(
            "Stage 1 report chunk count does not match laya_chunks.jsonl"
        )

    if not stage1_report.get("token_counts_are_actual_laya_tokens"):
        raise ValueError(
            "Stage 1 does not confirm actual Laya tokenizer counts"
        )

    if stage2_report.get("failed_chunks", 0) != 0:
        raise ValueError("Stage 2 report contains failed chunks")

    if stage2_report.get("truncated_chunks", 0) != 0:
        raise ValueError("Stage 2 report contains truncated chunks")

    if stage2_report.get("total_input_chunks") != len(chunks):
        raise ValueError(
            "Stage 2 input chunk count does not match Stage 1"
        )

    if stage2_report.get("successfully_processed_chunks", 0) + (
        stage2_report.get("skipped_previously_completed_chunks", 0)
    ) != len(chunks):
        raise ValueError(
            "Stage 2 processing totals do not account for all input chunks"
        )

    # ---------------------------------------------------------
    # Validate Stage 1 chunks
    # ---------------------------------------------------------

    chunks_by_article = defaultdict(list)
    chunk_keys = set()

    for chunk in chunks:
        article_id = normalize_id(chunk.get("article_id"))
        chunk_index = chunk.get("chunk_index")
        token_count = chunk.get("token_count")

        if (
            isinstance(chunk_index, bool)
            or not isinstance(chunk_index, int)
            or chunk_index < 0
        ):
            raise ValueError(
                f"Invalid chunk index for article {article_id}"
            )

        if (
            isinstance(token_count, bool)
            or not isinstance(token_count, int)
            or token_count <= 0
        ):
            raise ValueError(
                f"Invalid token count for article {article_id}, "
                f"chunk {chunk_index}"
            )

        key = (article_id, chunk_index)

        if key in chunk_keys:
            raise ValueError(f"Duplicate Stage 1 chunk: {key}")

        chunk_keys.add(key)
        chunks_by_article[article_id].append(chunk)

    # ---------------------------------------------------------
    # Validate Stage 2 predictions
    # ---------------------------------------------------------

    predictions_by_article = defaultdict(list)
    prediction_keys = set()

    for prediction in predictions:
        article_id = normalize_id(prediction.get("article_id"))
        chunk_index = prediction.get("chunk_index")

        if (
            isinstance(chunk_index, bool)
            or not isinstance(chunk_index, int)
            or chunk_index < 0
        ):
            raise ValueError(
                f"Invalid prediction chunk index for article {article_id}"
            )

        key = (article_id, chunk_index)

        if key in prediction_keys:
            raise ValueError(f"Duplicate Stage 2 prediction: {key}")

        prediction_keys.add(key)

        if prediction.get("processing_status") != "success":
            raise ValueError(
                f"Non-successful prediction: {key}"
            )

        if prediction.get("truncated") is not False:
            raise ValueError(
                f"Truncated prediction: {key}"
            )

        validate_probability_record(prediction)

        predicted_sentiment = prediction.get("predicted_sentiment")

        if predicted_sentiment not in CLASSES:
            raise ValueError(
                f"Invalid predicted sentiment for {key}"
            )

        predictions_by_article[article_id].append(prediction)

    # Every Stage 1 chunk must have exactly one prediction.
    missing_predictions = chunk_keys - prediction_keys
    unexpected_predictions = prediction_keys - chunk_keys

    if missing_predictions:
        raise ValueError(
            f"Missing predictions for {len(missing_predictions)} chunks. "
            f"Examples: {list(missing_predictions)[:5]}"
        )

    if unexpected_predictions:
        raise ValueError(
            f"Found {len(unexpected_predictions)} predictions "
            "without corresponding Stage 1 chunks"
        )

    # ---------------------------------------------------------
    # Validate article metadata
    # ---------------------------------------------------------

    metadata_by_article = {}

    for article in articles:
        article_id = normalize_id(article.get("article_id"))
        metadata = article.get("metadata")

        if not isinstance(metadata, dict):
            raise ValueError(
                f"Missing metadata object for article {article_id}"
            )

        nested_id = normalize_id(metadata.get("article_id"))

        if nested_id != article_id:
            raise ValueError(
                f"Article ID mismatch in metadata: {article_id}"
            )

        if article.get("validation_status") != "valid":
            raise ValueError(
                f"Article {article_id} has invalid Stage 1 status"
            )

        if not metadata.get("published_at"):
            raise ValueError(
                f"Missing published_at for article {article_id}"
            )

        if not metadata.get("effective_trade_date"):
            raise ValueError(
                f"Missing effective_trade_date for article {article_id}"
            )

        if article_id in metadata_by_article:
            raise ValueError(
                f"Duplicate article metadata: {article_id}"
            )

        metadata_by_article[article_id] = metadata

    chunk_article_ids = set(chunks_by_article)
    metadata_article_ids = set(metadata_by_article)
    prediction_article_ids = set(predictions_by_article)

    if chunk_article_ids != metadata_article_ids:
        raise ValueError(
            "Article metadata does not match Stage 1 chunk articles"
        )

    if chunk_article_ids != prediction_article_ids:
        raise ValueError(
            "Prediction article IDs do not match Stage 1"
        )

    # ---------------------------------------------------------
    # Validate chunk sequence and provenance
    # ---------------------------------------------------------

    for article_id, article_chunks in chunks_by_article.items():
        indices = sorted(
            chunk["chunk_index"] for chunk in article_chunks
        )

        expected_indices = list(range(len(article_chunks)))

        if indices != expected_indices:
            raise ValueError(
                f"Non-contiguous chunk indices for article {article_id}: "
                f"{indices}"
            )

    for article_id, article_predictions in predictions_by_article.items():
        article_predictions.sort(
            key=lambda prediction: prediction["chunk_index"]
        )

    model_ids = {
        prediction.get("model_id")
        for prediction in predictions
    }

    model_versions = {
        prediction.get("model_version")
        for prediction in predictions
    }

    prompt_versions = {
        prediction.get("prompt_version")
        for prediction in predictions
    }

    if len(model_ids) != 1 or None in model_ids:
        raise ValueError("Inconsistent or missing model identifiers")

    if len(model_versions) != 1 or None in model_versions:
        raise ValueError("Inconsistent or missing model versions")

    if len(prompt_versions) != 1 or None in prompt_versions:
        raise ValueError("Inconsistent or missing prompt versions")

    return {
        "total_articles": len(metadata_by_article),
        "total_chunks": len(chunks),
        "total_predictions": len(predictions),
        "unique_chunk_keys": len(chunk_keys),
        "unique_prediction_keys": len(prediction_keys),
        "model_id": next(iter(model_ids)),
        "model_version": next(iter(model_versions)),
        "prompt_version": next(iter(prompt_versions)),
    }


def write_jsonl_atomic(
    path: Path,
    rows: list[dict[str, Any]],
    temporary_directory: Path,
) -> Path:

    temporary_path = temporary_directory / path.name

    with temporary_path.open(
        "w",
        encoding="utf-8",
        newline="\n",
    ) as f:
        for row in rows:
            f.write(
                json.dumps(
                    row,
                    ensure_ascii=False,
                    allow_nan=False,
                ) + "\n"
            )

    return temporary_path


def run(args: argparse.Namespace) -> int:
    try:
        config = load_config()

        input_dir = (
            args.input_dir
            or ROOT / config["output"]["directory"]
        )

        output_dir = (
            args.output_dir
            or ROOT / config["output"]["directory"]
        )

        if not input_dir.is_absolute():
            input_dir = ROOT / input_dir

        if not output_dir.is_absolute():
            output_dir = ROOT / output_dir

        input_paths = {
            "chunks": input_dir / "laya_chunks.jsonl",
            "predictions": input_dir / "chunk_predictions.jsonl",
            "articles": input_dir / "laya_processed_articles.jsonl",
            "stage1_report": input_dir / "laya_processing_report.json",
            "stage2_report": input_dir / "inference_report.json",
        }

        print("Loading Stage 1 and Stage 2 outputs...")

        chunks = read_jsonl(input_paths["chunks"])
        predictions = read_jsonl(input_paths["predictions"])
        articles = read_jsonl(input_paths["articles"])

        stage1_report = read_json(input_paths["stage1_report"])
        stage2_report = read_json(input_paths["stage2_report"])

        print("Validating inputs...")

        validation = validate_inputs(
            chunks,
            predictions,
            articles,
            stage1_report,
            stage2_report,
        )

        # -----------------------------------------------------
        # Validate configured aggregation methods
        # -----------------------------------------------------

        configured_methods = config["aggregation"]["methods"]

        if set(configured_methods) != SUPPORTED_METHODS:
            raise ValueError(
                "Configured aggregation methods do not match "
                f"the implemented methods: {configured_methods}"
            )

        if len(configured_methods) != len(SUPPORTED_METHODS):
            raise ValueError("Duplicate aggregation methods in configuration")

        tie_break_config = config["aggregation"]["majority_vote_tie_break"]

        tie_break = tuple(tie_break_config.split("_then_"))

        if set(tie_break) != set(CLASSES) or len(tie_break) != len(CLASSES):
            raise ValueError(
                f"Invalid majority-vote tie-breaking configuration: {tie_break_config}"
            )

        if set(tie_break) != set(CLASSES) or len(tie_break) != len(CLASSES):
            raise ValueError("Invalid majority-vote tie-breaking configuration")

        # -----------------------------------------------------
        # Build article-level outputs
        # -----------------------------------------------------

        chunks_by_article = defaultdict(list)

        for chunk in chunks:
            article_id = normalize_id(chunk["article_id"])
            chunks_by_article[article_id].append(chunk)

        predictions_by_article = defaultdict(list)

        for prediction in predictions:
            article_id = normalize_id(prediction["article_id"])
            predictions_by_article[article_id].append(prediction)

        metadata_by_article = {
            normalize_id(article["article_id"]): article["metadata"]
            for article in articles
        }

        final_records = []
        comparison_records = []

        article_ids = sorted(metadata_by_article)

        print(f"Aggregating {len(article_ids)} articles...")

        for article_id in article_ids:
            article_chunks = chunks_by_article[article_id]
            article_predictions = predictions_by_article[article_id]

            chunk_lookup = {
                chunk["chunk_index"]: chunk
                for chunk in article_chunks
            }

            # Attach exact Stage 1 token counts to the matching
            # Stage 2 predictions.
            enriched_predictions = []

            for prediction in article_predictions:
                chunk_index = prediction["chunk_index"]

                enriched_predictions.append({
                    **prediction,
                    "token_count": chunk_lookup[chunk_index]["token_count"],
                })

            aggregated = aggregate_article(
                enriched_predictions,
                tie_break=tie_break,
            )

            results = aggregated["aggregation_results"]

            primary = results[args.primary_method]

            model_id = validation["model_id"]
            model_version = validation["model_version"]
            prompt_version = validation["prompt_version"]

            metadata = metadata_by_article[article_id]

            final_record = {
                "article_id": metadata["article_id"],
                "company_ids": metadata["company_ids"],
                "source": metadata["source"],
                "url": metadata["url"],
                "published_at": metadata["published_at"],
                "effective_trade_date": metadata["effective_trade_date"],

                "sentiment_positive_probability":
                    primary["sentiment_positive_probability"],

                "sentiment_negative_probability":
                    primary["sentiment_negative_probability"],

                "sentiment_neutral_probability":
                    primary["sentiment_neutral_probability"],

                "predicted_sentiment": primary["predicted_sentiment"],

                "aggregation_method": args.primary_method,
                "aggregation_results": results,
                "methods_agree": aggregated["methods_agree"],
                "chunk_count": aggregated["chunk_count"],

                "model_id": model_id,
                "model_version": model_version,
                "prompt_version": prompt_version,

                "processing_status": "success",
            }

            final_records.append(final_record)

            comparison_records.append({
                "article_id": metadata["article_id"],
                "chunk_count": aggregated["chunk_count"],
                "aggregation_results": results,
                "methods_agree": aggregated["methods_agree"],
            })

        # -----------------------------------------------------
        # Validate generated records before writing anything
        # -----------------------------------------------------

        if len(final_records) != validation["total_articles"]:
            raise ValueError(
                "Final article count does not match validated input count"
            )

        if len({
            normalize_id(record["article_id"])
            for record in final_records
        }) != len(final_records):
            raise ValueError("Duplicate final article records detected")

        if any(
            not math.isclose(
                sum(
                    record[PROBABILITY_FIELDS[name]]
                    for name in CLASSES
                ),
                1.0,
                abs_tol=1e-9,
            )
            for record in final_records
        ):
            raise ValueError(
                "Final article probabilities failed validation"
            )

        # -----------------------------------------------------
        # Build aggregation report
        # -----------------------------------------------------

        method_disagreements = sum(
            not record["methods_agree"]
            for record in comparison_records
        )

        class_distributions = {}

        for method in sorted(SUPPORTED_METHODS):
            class_distributions[method] = {
                sentiment: sum(
                    record["aggregation_results"][method][
                        "predicted_sentiment"
                    ] == sentiment
                    for record in comparison_records
                )
                for sentiment in CLASSES
            }

        report = {
            "stage": "stage_3_article_level_aggregation",
            "generated_at": datetime.now(
                timezone.utc
            ).isoformat(),

            "primary_aggregation_method": args.primary_method,

            "input_validation": validation,

            "aggregation": {
                "methods": sorted(SUPPORTED_METHODS),
                "majority_vote_tie_break": list(tie_break),
                "token_weighting_source": "Stage 1 actual Laya token_count",
            },

            "results": {
                "articles_aggregated": len(final_records),
                "chunks_aggregated": len(chunks),
                "articles_with_method_agreement":
                    len(comparison_records) - method_disagreements,
                "articles_with_method_disagreement":
                    method_disagreements,
                "class_distributions": class_distributions,
            },

            "outputs": {
                "final_article_sentiment":
                    "final_article_sentiment.jsonl",
                "aggregation_comparison":
                    "aggregation_comparison.jsonl",
                "aggregation_report":
                    "aggregation_report.json",
            },

            "processing_status": "success",
        }

        # -----------------------------------------------------
        # Write outputs only after all validation succeeds
        # -----------------------------------------------------

        output_dir.mkdir(parents=True, exist_ok=True)

        output_paths = {
            "final": output_dir / "final_article_sentiment.jsonl",
            "comparison": output_dir / "aggregation_comparison.jsonl",
            "report": output_dir / "aggregation_report.json",
        }

        with tempfile.TemporaryDirectory(
            prefix="laya_aggregation_",
            dir=output_dir,
        ) as temporary_directory:

            temp_dir = Path(temporary_directory)

            temporary_files = {
                "final": write_jsonl_atomic(
                    output_paths["final"],
                    final_records,
                    temp_dir,
                ),
                "comparison": write_jsonl_atomic(
                    output_paths["comparison"],
                    comparison_records,
                    temp_dir,
                ),
            }

            report_temp = temp_dir / "aggregation_report.json"

            report_temp.write_text(
                json.dumps(
                    report,
                    ensure_ascii=False,
                    indent=2,
                    allow_nan=False,
                ) + "\n",
                encoding="utf-8",
            )

            temporary_files["report"] = report_temp

            # Replace final files only after all temporary files
            # have been successfully generated.
            for name in ("final", "comparison", "report"):
                temporary_files[name].replace(output_paths[name])

        print("\nSTAGE 3 COMPLETED SUCCESSFULLY")
        print(
            json.dumps(
                {
                    "articles_aggregated": len(final_records),
                    "chunks_aggregated": len(chunks),
                    "primary_method": args.primary_method,
                    "method_disagreements": method_disagreements,
                    "output_directory": str(output_dir),
                    "processing_status": "success",
                },
                ensure_ascii=False,
                indent=2,
            )
        )

        return 0

    except Exception as exc:
        print(
            f"ERROR: Stage 3 aggregation failed: {exc}",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(run(parser().parse_args()))