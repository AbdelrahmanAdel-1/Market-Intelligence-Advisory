import json
from pathlib import Path
from collections import Counter
from itertools import combinations

from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)

ROOT = Path(__file__).resolve().parents[4]
BASE_DIR = ROOT / "data/processed/nlp/laya"
OUTPUT_DIR = BASE_DIR / "archived" / "historical_reports" / "aggregation_comparison_100"

INPUT_FILES = [
    BASE_DIR / "archived" / "validation" / "validation_batch_01.jsonl",
    BASE_DIR / "archived" / "validation" / "validation_batch_02.jsonl",
]

METHODS = [
    "equal_weighted_mean",
    "token_count_weighted_mean",
    "majority_vote",
]

CLASSES = ["positive", "negative", "neutral"]


def load_articles():
    articles = []

    for path in INPUT_FILES:
        if not path.exists():
            raise FileNotFoundError(f"Missing file: {path}")

        with path.open("r", encoding="utf-8-sig") as f:
            for line_number, line in enumerate(f, start=1):
                if not line.strip():
                    continue

                try:
                    articles.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"Invalid JSON: {path}, line {line_number}"
                    ) from exc

    return articles


def validate_articles(articles):
    if len(articles) != 100:
        raise ValueError(f"Expected 100 articles, found {len(articles)}")

    ids = [str(a["article_id"]) for a in articles]

    if len(set(ids)) != 100:
        raise ValueError("Duplicate article IDs detected.")

    for article in articles:
        article_id = str(article["article_id"])

        reference = (
            article.get("independent_assessment", {}).get("sentiment")
        )

        if reference not in CLASSES:
            raise ValueError(
                f"Invalid reference label for article {article_id}"
            )

        results = article.get("aggregation_results", {})

        for method in METHODS:
            if method not in results:
                raise ValueError(
                    f"Missing {method} for article {article_id}"
                )

            prediction = results[method].get("predicted_sentiment")

            if prediction not in CLASSES:
                raise ValueError(
                    f"Invalid prediction for article {article_id}, "
                    f"method {method}: {prediction}"
                )

    print("Validation passed: 100 unique articles, all labels valid.")


def evaluate_method(articles, method):
    y_true = [
        a["independent_assessment"]["sentiment"]
        for a in articles
    ]

    y_pred = [
        a["aggregation_results"][method]["predicted_sentiment"]
        for a in articles
    ]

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
        "predictions": y_pred,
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

    results = {}

    print("\nREFERENCE DISTRIBUTION")
    print(dict(Counter(y_true)))

    for method in METHODS:
        result = evaluate_method(articles, method)
        results[method] = result

        print("\n" + "=" * 65)
        print(f"METHOD: {method}")
        print("=" * 65)

        print(f"Accuracy: {result['accuracy']:.4f}")
        print(f"Macro-F1: {result['macro_f1']:.4f}")

        print("\nPer-class metrics:")

        for label in CLASSES:
            metrics = result["per_class"][label]

            print(
                f"{label:10} "
                f"Precision: {metrics['precision']:.3f} | "
                f"Recall: {metrics['recall']:.3f} | "
                f"F1: {metrics['f1-score']:.3f} | "
                f"Support: {metrics['support']}"
            )

        print("\nConfusion matrix (rows=actual, columns=predicted):")
        print(CLASSES)

        for row in result["confusion_matrix"]["matrix"]:
            print(row)

        print("\nPrediction distribution:")
        print(result["prediction_distribution"])

    print("\n" + "=" * 65)
    print("PAIRWISE AGGREGATION AGREEMENT")
    print("=" * 65)

    agreement_results = {}

    for method_a, method_b in combinations(METHODS, 2):
        predictions_a = results[method_a]["predictions"]
        predictions_b = results[method_b]["predictions"]

        disagreements = []

        for article, pred_a, pred_b in zip(
            articles, predictions_a, predictions_b
        ):
            if pred_a != pred_b:
                disagreements.append({
                    "article_id": str(article["article_id"]),
                    method_a: pred_a,
                    method_b: pred_b,
                })

        agreement = sum(
            a == b for a, b in zip(predictions_a, predictions_b)
        )

        key = f"{method_a}_vs_{method_b}"

        agreement_results[key] = {
            "agreement_count": agreement,
            "agreement_rate": agreement / len(articles),
            "disagreement_count": len(disagreements),
            "disagreements": disagreements,
        }

        print(f"\n{method_a} vs {method_b}")
        print(f"Agreement: {agreement}/100 ({agreement:.1f}%)")
        print(f"Disagreements: {len(disagreements)}")

    report = {
        "experiment": "Original aggregation comparison - 100 articles",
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
        "methods": {},
        "pairwise_agreement": agreement_results,
    }

    for method in METHODS:
        method_result = results[method].copy()
        method_result.pop("predictions")
        report["methods"][method] = method_result

    report_path = OUTPUT_DIR / "evaluation_report.json"

    with report_path.open("w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    article_results_path = OUTPUT_DIR / "article_results.jsonl"

    with article_results_path.open("w", encoding="utf-8") as f:
        for article in articles:
            record = {
                "article_id": str(article["article_id"]),
                "reference": article["independent_assessment"]["sentiment"],
                "predictions": {
                    method: article["aggregation_results"][method][
                        "predicted_sentiment"
                    ]
                    for method in METHODS
                },
            }

            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    print("\n" + "=" * 65)
    print("EVALUATION COMPLETED")
    print("=" * 65)
    print(f"Articles: {len(articles)}")
    print(f"Methods: {len(METHODS)}")
    print(f"Output directory: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
