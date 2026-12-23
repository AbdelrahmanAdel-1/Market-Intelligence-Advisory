from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]

BATCH_PATH = (
    ROOT / "data/processed/nlp/laya/archived/validation/validation_batch_01.jsonl"
)

OUTPUT_DIR = (
    ROOT / "data/processed/nlp/laya/archived/hybrid_aggregation"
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

ALPHAS = (0.25, 0.50, 0.75)


def read_jsonl(path):
    with path.open(encoding="utf-8-sig") as file:
        return [json.loads(line) for line in file if line.strip()]


def extract_probabilities(result):
    return {
        label: float(result[f"sentiment_{label}_probability"])
        for label in CLASSES
    }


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

    methods = {
        "equal_weighted_mean": [],
        "token_count_weighted_mean": [],
    }

    hybrid_predictions = {
        alpha: [] for alpha in ALPHAS
    }

    article_results = []

    for article in articles:
        article_id = str(article["article_id"])
        aggregation = article["aggregation_results"]

        equal = extract_probabilities(
            aggregation["equal_weighted_mean"]
        )

        weighted = extract_probabilities(
            aggregation["token_count_weighted_mean"]
        )

        for method in methods:
            methods[method].append(
                aggregation[method]["predicted_sentiment"]
            )

        for alpha in ALPHAS:
            probabilities = {
                label: (
                    alpha * equal[label]
                    + (1 - alpha) * weighted[label]
                )
                for label in CLASSES
            }

            total = sum(probabilities.values())

            probabilities = {
                label: value / total
                for label, value in probabilities.items()
            }

            prediction = max(
                CLASSES,
                key=lambda label: probabilities[label],
            )

            hybrid_predictions[alpha].append(prediction)

            article_results.append({
                "article_id": article_id,
                "reference": REFERENCE_LABELS[article_id],
                "alpha": alpha,
                "probabilities": probabilities,
                "predicted_sentiment": prediction,
                "correct": prediction == REFERENCE_LABELS[article_id],
            })

    all_predictions = {
        **methods,
        **{
            f"hybrid_alpha_{alpha:.2f}": predictions
            for alpha, predictions in hybrid_predictions.items()
        },
    }

    evaluation = {}

    for method, predictions in all_predictions.items():
        evaluation[method] = calculate_metrics(
            references,
            predictions,
        )

    report = {
        "experiment": "hybrid_aggregation",
        "article_count": len(articles),
        "reference_label_source": (
            "Assistant-generated assessments; "
            "not independently human-verified."
        ),
        "reference_distribution": {
            label: references.count(label)
            for label in CLASSES
        },
        "evaluation": evaluation,
        "prediction_distributions": {
            method: {
                label: predictions.count(label)
                for label in CLASSES
            }
            for method, predictions in all_predictions.items()
        },
        "alpha_values": list(ALPHAS),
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

    print("\nHYBRID AGGREGATION EVALUATION")
    print("=" * 70)

    for method, metrics in evaluation.items():
        print(
            f"{method:30} "
            f"Accuracy={metrics['accuracy']:.3f} "
            f"Macro-F1={metrics['macro_f1']:.3f}"
        )

    print("\nPREDICTION DISTRIBUTIONS")

    for method, distribution in report["prediction_distributions"].items():
        print(f"{method:30} {distribution}")

    print("\nFiles saved:")
    print(OUTPUT_DIR / "article_results.jsonl")
    print(OUTPUT_DIR / "evaluation_report.json")


if __name__ == "__main__":
    main()
