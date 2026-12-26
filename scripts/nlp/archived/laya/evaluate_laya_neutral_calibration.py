from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]

BATCH_PATH = (
    ROOT / "data/processed/nlp/laya/archived/validation/validation_batch_01.jsonl"
)

OUTPUT_DIR = (
    ROOT / "data/processed/nlp/laya/archived/neutral_calibration"
)

CLASSES = ("positive", "negative", "neutral")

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

METHODS = (
    "equal_weighted_mean",
    "token_count_weighted_mean",
)

NEUTRAL_WEIGHTS = (1.00, 1.10, 1.25, 1.50)


def read_jsonl(path):
    with path.open(encoding="utf-8-sig") as file:
        return [json.loads(line) for line in file if line.strip()]


def calculate_metrics(references, predictions):
    confusion = {
        actual: {predicted: 0 for predicted in CLASSES}
        for actual in CLASSES
    }

    for actual, predicted in zip(references, predictions):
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

    return {
        "accuracy": sum(
            confusion[label][label] for label in CLASSES
        ) / len(references),

        "macro_f1": sum(
            item["f1"] for item in per_class.values()
        ) / len(CLASSES),

        "per_class": per_class,
        "confusion_matrix": confusion,
    }


def calibrate_probabilities(probabilities, neutral_weight):
    weights = {
        "positive": 1.0,
        "negative": 1.0,
        "neutral": neutral_weight,
    }

    adjusted = {
        label: probabilities[label] * weights[label]
        for label in CLASSES
    }

    total = sum(adjusted.values())

    return {
        label: adjusted[label] / total
        for label in CLASSES
    }


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    articles = read_jsonl(BATCH_PATH)

    article_ids = {str(a["article_id"]) for a in articles}

    if article_ids != set(REFERENCE_LABELS):
        raise ValueError("Reference labels do not match validation batch")

    references = [
        REFERENCE_LABELS[str(article["article_id"])]
        for article in articles
    ]

    predictions = {}
    article_results = []

    for method in METHODS:

        predictions[method] = {}

        for weight in NEUTRAL_WEIGHTS:

            predictions[method][weight] = []

            for article in articles:
                article_id = str(article["article_id"])

                original = article["aggregation_results"][method]

                probabilities = {
                    label: float(
                        original[f"sentiment_{label}_probability"]
                    )
                    for label in CLASSES
                }

                adjusted = calibrate_probabilities(
                    probabilities,
                    weight,
                )

                prediction = max(
                    CLASSES,
                    key=lambda label: adjusted[label],
                )

                predictions[method][weight].append(prediction)

                article_results.append({
                    "article_id": article_id,
                    "method": method,
                    "reference": REFERENCE_LABELS[article_id],
                    "neutral_weight": weight,
                    "original_probabilities": probabilities,
                    "calibrated_probabilities": adjusted,
                    "original_prediction": original["predicted_sentiment"],
                    "calibrated_prediction": prediction,
                    "correct": prediction == REFERENCE_LABELS[article_id],
                })

    evaluation = {}

    for method in METHODS:
        evaluation[method] = {}

        for weight in NEUTRAL_WEIGHTS:
            method_predictions = predictions[method][weight]

            evaluation[method][str(weight)] = {
                **calculate_metrics(references, method_predictions),

                "prediction_distribution": {
                    label: method_predictions.count(label)
                    for label in CLASSES
                },

                "predictions_changed": sum(
                    original != calibrated
                    for original, calibrated in zip(
                        predictions[method][1.0],
                        method_predictions,
                    )
                ),
            }

    report = {
        "experiment": "neutral_probability_calibration",
        "article_count": len(articles),
        "reference_label_source": (
            "Assistant-generated assessments; "
            "not independently human-verified."
        ),
        "reference_distribution": {
            label: references.count(label)
            for label in CLASSES
        },
        "neutral_weights": list(NEUTRAL_WEIGHTS),
        "evaluation": evaluation,
    }

    (OUTPUT_DIR / "article_results.jsonl").write_text(
        "".join(
            json.dumps(row, ensure_ascii=False) + "\n"
            for row in article_results
        ),
        encoding="utf-8",
    )

    (OUTPUT_DIR / "evaluation_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print("\nNEUTRAL CALIBRATION EXPERIMENT")
    print("=" * 85)

    for method in METHODS:
        print(f"\n{method.upper()}")
        print("-" * 85)

        for weight in NEUTRAL_WEIGHTS:
            result = evaluation[method][str(weight)]

            print(
                f"Neutral weight={weight:.2f} | "
                f"Accuracy={result['accuracy']:.3f} | "
                f"Macro-F1={result['macro_f1']:.3f} | "
                f"Changed={result['predictions_changed']} | "
                f"Distribution={result['prediction_distribution']}"
            )

    print("\nFiles saved:")
    print(OUTPUT_DIR / "article_results.jsonl")
    print(OUTPUT_DIR / "evaluation_report.json")


if __name__ == "__main__":
    main()
