import json
import math
from pathlib import Path
from collections import Counter

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)

ROOT = Path(__file__).resolve().parents[4]
BASE_DIR = ROOT / "data/processed/nlp/laya"
OUTPUT_DIR = BASE_DIR / "archived" / "neutral_calibration_100"

INPUT_FILES = [
    BASE_DIR / "archived" / "validation" / "validation_batch_01.jsonl",
    BASE_DIR / "archived" / "validation" / "validation_batch_02.jsonl",
]

METHODS = [
    "equal_weighted_mean",
    "token_count_weighted_mean",
]

NEUTRAL_WEIGHTS = [1.00, 1.10, 1.25, 1.50]

CLASSES = ["positive", "negative", "neutral"]

PROBABILITY_KEYS = {
    "positive": "sentiment_positive_probability",
    "negative": "sentiment_negative_probability",
    "neutral": "sentiment_neutral_probability",
}


def load_articles():
    articles = []

    for path in INPUT_FILES:
        if not path.exists():
            raise FileNotFoundError(f"Missing input file: {path}")

        with path.open("r", encoding="utf-8-sig") as f:
            for line_number, line in enumerate(f, start=1):
                if not line.strip():
                    continue

                try:
                    articles.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"Invalid JSON in {path}, line {line_number}"
                    ) from exc

    return articles


def validate_articles(articles):
    if len(articles) != 100:
        raise ValueError(f"Expected 100 articles, found {len(articles)}")

    ids = [str(a["article_id"]) for a in articles]

    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate article IDs detected.")

    for article in articles:
        article_id = str(article["article_id"])

        reference = (
            article.get("independent_assessment", {}).get("sentiment")
        )

        if reference not in CLASSES:
            raise ValueError(
                f"Invalid reference label for article {article_id}: "
                f"{reference}"
            )

        results = article.get("aggregation_results", {})

        for method in METHODS:
            if method not in results:
                raise ValueError(
                    f"Missing {method} for article {article_id}"
                )

            probabilities = results[method]

            values = [
                float(probabilities[PROBABILITY_KEYS[c]])
                for c in CLASSES
            ]

            if not all(math.isfinite(x) and x >= 0 for x in values):
                raise ValueError(
                    f"Invalid probabilities for article {article_id}, "
                    f"method {method}"
                )

            if not math.isclose(sum(values), 1.0, abs_tol=1e-5):
                raise ValueError(
                    f"Probabilities do not sum to 1 for article "
                    f"{article_id}, method {method}: {sum(values)}"
                )

    print("Input validation passed.")


def apply_neutral_weight(probabilities, neutral_weight):
    adjusted = {
        "positive": probabilities["positive"],
        "negative": probabilities["negative"],
        "neutral": probabilities["neutral"] * neutral_weight,
    }

    total = sum(adjusted.values())

    if total <= 0:
        raise ValueError("Adjusted probability sum is zero.")

    return {
        label: value / total
        for label, value in adjusted.items()
    }


def evaluate_predictions(y_true, y_pred):
    report = classification_report(
        y_true,
        y_pred,
        labels=CLASSES,
        output_dict=True,
        zero_division=0,
    )

    matrix = confusion_matrix(
        y_true,
        y_pred,
        labels=CLASSES,
    )

    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "macro_f1": float(
            f1_score(
                y_true,
                y_pred,
                labels=CLASSES,
                average="macro",
                zero_division=0,
            )
        ),
        "per_class": report,
        "confusion_matrix": {
            "labels": CLASSES,
            "matrix": matrix.tolist(),
        },
        "prediction_distribution": dict(Counter(y_pred)),
    }


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("Loading validation batches...")
    articles = load_articles()

    validate_articles(articles)

    y_true = [
        a["independent_assessment"]["sentiment"]
        for a in articles
    ]

    print("\nREFERENCE LABEL DISTRIBUTION")
    print(dict(Counter(y_true)))

    report = {
        "experiment": "Laya neutral calibration - 100 articles",
        "sample_size": len(articles),
        "reference_label_distribution": dict(Counter(y_true)),
        "reference_label_source": (
            "Assistant-generated assessments; not independent "
            "human ground truth."
        ),
        "sample_note": (
            "Stratified diagnostic sample based on aggregation "
            "agreement and article length; not a random representative "
            "sample of the full dataset."
        ),
        "neutral_weights": NEUTRAL_WEIGHTS,
        "methods": {},
    }

    article_results = []

    for method in METHODS:
        print(f"\n{'=' * 60}")
        print(f"METHOD: {method}")
        print("=" * 60)

        baseline_predictions = []
        method_results = {}

        for weight in NEUTRAL_WEIGHTS:
            predictions = []
            changed_ids = []

            for article, reference in zip(articles, y_true):
                article_id = str(article["article_id"])

                raw = article["aggregation_results"][method]

                probabilities = {
                    label: float(raw[PROBABILITY_KEYS[label]])
                    for label in CLASSES
                }

                adjusted = apply_neutral_weight(
                    probabilities,
                    weight,
                )

                prediction = max(
                    CLASSES,
                    key=lambda label: adjusted[label],
                )

                predictions.append(prediction)

                if weight == NEUTRAL_WEIGHTS[0]:
                    baseline_predictions.append(prediction)

                result = {
                    "article_id": article_id,
                    "method": method,
                    "neutral_weight": weight,
                    "reference": reference,
                    "original_probabilities": probabilities,
                    "adjusted_probabilities": adjusted,
                    "prediction": prediction,
                }

                article_results.append(result)

            if weight == NEUTRAL_WEIGHTS[0]:
                baseline_predictions = predictions.copy()

            for article_id, baseline, current in zip(
                [str(a["article_id"]) for a in articles],
                baseline_predictions,
                predictions,
            ):
                if baseline != current:
                    changed_ids.append({
                        "article_id": article_id,
                        "baseline_prediction": baseline,
                        "adjusted_prediction": current,
                    })

            metrics = evaluate_predictions(y_true, predictions)

            method_results[str(weight)] = {
                **metrics,
                "changed_predictions_vs_baseline": len(changed_ids),
                "changed_articles": changed_ids,
            }

            print(
                f"Neutral weight {weight:.2f} | "
                f"Accuracy: {metrics['accuracy']:.4f} | "
                f"Macro-F1: {metrics['macro_f1']:.4f} | "
                f"Changed: {len(changed_ids)}"
            )

        report["methods"][method] = method_results

    report_path = OUTPUT_DIR / "evaluation_report.json"

    with report_path.open("w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    results_path = OUTPUT_DIR / "article_results.jsonl"

    with results_path.open("w", encoding="utf-8") as f:
        for result in article_results:
            f.write(json.dumps(result, ensure_ascii=False) + "\n")

    print("\n" + "=" * 60)
    print("EVALUATION COMPLETED")
    print("=" * 60)

    print(f"Articles evaluated: {len(articles)}")
    print(f"Methods evaluated: {len(METHODS)}")
    print(f"Weights tested: {NEUTRAL_WEIGHTS}")
    print(f"Total evaluations: {len(article_results)}")

    print("\nOutput files:")
    print(report_path)
    print(results_path)


if __name__ == "__main__":
    main()
