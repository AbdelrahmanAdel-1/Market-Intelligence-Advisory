from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "src"))

from egx_mi.nlp.laya.aggregation import aggregate_article, CLASSES


    BATCH_PATH = ROOT / "data/processed/nlp/laya/archived/validation/validation_batch_01.jsonl"
PREDICTIONS_PATH = (
    ROOT / "data/processed/nlp/laya/archived/financial_passage_v1/"
    "chunk_predictions.jsonl"
)
OUTPUT_DIR = (
    ROOT / "data/processed/nlp/laya/archived/financial_passage_v1"
)

# Fixed reference labels established in the previous validation exercise.
REFERENCE_LABELS = {
    "12645": "neutral",
    "12633": "negative",
    "22531": "negative",
    "11744": "negative",
    "21608": "neutral",
    "12941": "positive",
    "11572": "positive",
    "21710": "neutral",
    "11925": "negative",
    "21858": "neutral",
}


def read_jsonl(path):
    with path.open(encoding="utf-8-sig") as f:
        return [json.loads(line) for line in f if line.strip()]


def calculate_metrics(y_true, y_pred):
    confusion = {
        actual: {
            predicted: 0 for predicted in CLASSES
        }
        for actual in CLASSES
    }

    for actual, predicted in zip(y_true, y_pred):
        confusion[actual][predicted] += 1

    per_class = {}

    for label in CLASSES:
        tp = confusion[label][label]
        fp = sum(
            confusion[actual][label]
            for actual in CLASSES if actual != label
        )
        fn = sum(
            confusion[label][predicted]
            for predicted in CLASSES if predicted != label
        )

        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = (
            2 * precision * recall / (precision + recall)
            if precision + recall else 0.0
        )

        per_class[label] = {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "support": sum(confusion[label].values()),
        }

    accuracy = sum(
        confusion[label][label] for label in CLASSES
    ) / len(y_true)

    return {
        "accuracy": accuracy,
        "macro_precision": sum(
            x["precision"] for x in per_class.values()
        ) / len(CLASSES),
        "macro_recall": sum(
            x["recall"] for x in per_class.values()
        ) / len(CLASSES),
        "macro_f1": sum(
            x["f1"] for x in per_class.values()
        ) / len(CLASSES),
        "per_class": per_class,
        "confusion_matrix": confusion,
    }


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    articles = read_jsonl(BATCH_PATH)
    predictions = read_jsonl(PREDICTIONS_PATH)

    article_ids = {str(a["article_id"]) for a in articles}

    if article_ids != set(REFERENCE_LABELS):
        raise ValueError("Reference-label article IDs do not match batch")

    predictions_by_article = defaultdict(list)
    prediction_keys = set()

    for prediction in predictions:
        key = (
            str(prediction["article_id"]),
            prediction["chunk_index"],
        )

        if key in prediction_keys:
            raise ValueError(f"Duplicate prediction: {key}")

        prediction_keys.add(key)

        if prediction["processing_status"] != "success":
            raise ValueError(f"Unsuccessful prediction: {key}")

        if prediction["truncated"]:
            raise ValueError(f"Truncated prediction: {key}")

        predictions_by_article[key[0]].append(prediction)

    aggregated_records = []
    baseline_predictions = {
        method: [] for method in (
            "equal_weighted_mean",
            "token_count_weighted_mean",
            "majority_vote",
        )
    }

    passage_predictions = {
        method: [] for method in baseline_predictions
    }

    article_comparisons = []

    for article in articles:
        article_id = str(article["article_id"])
        chunks = article["chunks"]
        new_predictions = predictions_by_article[article_id]

        if len(chunks) != len(new_predictions):
            raise ValueError(
                f"Chunk/prediction count mismatch for {article_id}"
            )

        original_chunks = {
            chunk["chunk_index"]: chunk for chunk in chunks
        }

        new_by_index = {
            prediction["chunk_index"]: prediction
            for prediction in new_predictions
        }

        if set(original_chunks) != set(new_by_index):
            raise ValueError(
                f"Chunk index mismatch for article {article_id}"
            )

        # Combine original tokenizer counts with new model predictions.
        combined_chunks = []

        for index in sorted(original_chunks):
            combined_chunks.append({
                "article_id": article_id,
                "chunk_index": index,
                "token_count": original_chunks[index]["token_count"],
                **{
                    field: new_by_index[index][field]
                    for field in (
                        "sentiment_positive_probability",
                        "sentiment_negative_probability",
                        "sentiment_neutral_probability",
                        "predicted_sentiment",
                    )
                },
            })

        result = aggregate_article(combined_chunks)

        aggregated_records.append({
            "article_id": article_id,
            "reference_label": REFERENCE_LABELS[article_id],
            **result,
        })

        for method in baseline_predictions:
            baseline = article["aggregation_results"][method][
                "predicted_sentiment"
            ]
            passage = result["aggregation_results"][method][
                "predicted_sentiment"
            ]

            baseline_predictions[method].append(baseline)
            passage_predictions[method].append(passage)

            article_comparisons.append({
                "article_id": article_id,
                "method": method,
                "reference": REFERENCE_LABELS[article_id],
                "baseline_prediction": baseline,
                "financial_passage_v1_prediction": passage,
                "baseline_correct": (
                    baseline == REFERENCE_LABELS[article_id]
                ),
                "financial_passage_v1_correct": (
                    passage == REFERENCE_LABELS[article_id]
                ),
                "prediction_changed": baseline != passage,
            })

    if len(prediction_keys) != sum(
        len(article["chunks"]) for article in articles
    ):
        raise ValueError("Unexpected total prediction count")

    references = [
        REFERENCE_LABELS[str(article["article_id"])]
        for article in articles
    ]

    evaluation = {}

    for method in baseline_predictions:
        baseline_metrics = calculate_metrics(
            references, baseline_predictions[method]
        )

        passage_metrics = calculate_metrics(
            references, passage_predictions[method]
        )

        evaluation[method] = {
            "baseline": baseline_metrics,
            "financial_passage_v1": passage_metrics,
            "accuracy_change": (
                passage_metrics["accuracy"] - baseline_metrics["accuracy"]
            ),
            "macro_f1_change": (
                passage_metrics["macro_f1"] - baseline_metrics["macro_f1"]
            ),
            "predictions_changed": sum(
                a != b
                for a, b in zip(
                    baseline_predictions[method],
                    passage_predictions[method],
                )
            ),
        }

    # Prediction distributions.
    distributions = {}

    for method in baseline_predictions:
        distributions[method] = {
            "baseline": {
                label: baseline_predictions[method].count(label)
                for label in CLASSES
            },
            "financial_passage_v1": {
                label: passage_predictions[method].count(label)
                for label in CLASSES
            },
        }

    report = {
        "experiment": "financial_passage_v1",
        "article_count": len(articles),
        "chunk_count": len(predictions),
        "reference_label_source": (
            "Previously established assistant assessments; "
            "not independently human-verified ground truth."
        ),
        "reference_distribution": {
            label: references.count(label) for label in CLASSES
        },
        "evaluation": evaluation,
        "prediction_distributions": distributions,
        "article_comparisons": article_comparisons,
    }

    (OUTPUT_DIR / "article_aggregations.jsonl").write_text(
        "".join(
            json.dumps(row, ensure_ascii=False) + "\n"
            for row in aggregated_records
        ),
        encoding="utf-8",
    )

    (OUTPUT_DIR / "evaluation_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print("\nFINANCIAL PASSAGE V1 EVALUATION")
    print("=" * 65)

    for method, results in evaluation.items():
        print(f"\n{method}")
        print("-" * 50)

        for version in ("baseline", "financial_passage_v1"):
            metrics = results[version]
            print(
                f"{version:15} "
                f"Accuracy={metrics['accuracy']:.3f} "
                f"Macro-F1={metrics['macro_f1']:.3f}"
            )

        print(
            f"Accuracy change: {results['accuracy_change']:+.3f}"
        )
        print(
            f"Macro-F1 change: {results['macro_f1_change']:+.3f}"
        )
        print(
            f"Predictions changed: {results['predictions_changed']}"
        )

    print("\nFiles saved:")
    print(OUTPUT_DIR / "article_aggregations.jsonl")
    print(OUTPUT_DIR / "evaluation_report.json")


if __name__ == "__main__":
    main()
