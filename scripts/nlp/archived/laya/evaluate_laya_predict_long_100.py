import json
from pathlib import Path

from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)

ROOT = Path(__file__).resolve().parents[4]

CLASSES = ["positive", "negative", "neutral"]

SAMPLE_PATH = Path(
    ROOT / "data/processed/nlp/laya/archived/validation/validation_sample_100.jsonl"
)

PREDICTIONS_PATH = Path(
    ROOT / "data/processed/nlp/laya/archived/predict_long_100/"
    "article_predictions.jsonl"
)

OUTPUT_DIR = Path(
    ROOT / "data/processed/nlp/laya/archived/predict_long_100"
)

REPORT_PATH = OUTPUT_DIR / "evaluation_report.json"


def read_jsonl(path):
    with path.open("r", encoding="utf-8") as f:
        return [
            json.loads(line)
            for line in f
            if line.strip()
        ]


def main():

    sample = read_jsonl(SAMPLE_PATH)
    predictions = read_jsonl(PREDICTIONS_PATH)

    references = {}

    for row in sample:

        article_id = str(row["article_id"])

        label = (
            row.get("independent_assessment") or {}
        ).get("sentiment")

        if label not in CLASSES:
            raise ValueError(
                f"Invalid reference label for {article_id}: {label}"
            )

        references[article_id] = label

    prediction_map = {}

    for row in predictions:

        article_id = str(row["article_id"])

        if row.get("processing_status") != "success":
            raise ValueError(
                f"Unsuccessful prediction: {article_id}"
            )

        prediction_map[article_id] = row["predicted_sentiment"]

    if len(references) != 100:
        raise ValueError(
            f"Expected 100 references, found {len(references)}"
        )

    if len(prediction_map) != 100:
        raise ValueError(
            f"Expected 100 predictions, found {len(prediction_map)}"
        )

    if set(references) != set(prediction_map):
        raise ValueError("Reference and prediction IDs do not match")

    article_results = []

    y_true = []
    y_pred = []

    for article_id in references:

        actual = references[article_id]
        predicted = prediction_map[article_id]

        if predicted not in CLASSES:
            raise ValueError(
                f"Invalid prediction for {article_id}: {predicted}"
            )

        y_true.append(actual)
        y_pred.append(predicted)

        article_results.append({
            "article_id": article_id,
            "reference_sentiment": actual,
            "predicted_sentiment": predicted,
            "correct": actual == predicted,
        })

    accuracy = accuracy_score(y_true, y_pred)

    macro_f1 = f1_score(
        y_true,
        y_pred,
        labels=CLASSES,
        average="macro",
        zero_division=0,
    )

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

    results = {
        "experiment": "laya_predict_long_100",
        "sample_size": len(y_true),
        "accuracy": accuracy,
        "macro_f1": macro_f1,
        "class_order": CLASSES,
        "classification_report": report,
        "confusion_matrix": matrix.tolist(),
        "confusion_matrix_rows": "actual",
        "confusion_matrix_columns": "predicted",
        "correct_predictions": sum(
            result["correct"] for result in article_results
        ),
        "incorrect_predictions": sum(
            not result["correct"] for result in article_results
        ),
        "prediction_distribution": {
            label: y_pred.count(label)
            for label in CLASSES
        },
        "article_results": article_results,
        "reference_label_caveat": (
            "Reference labels are assistant-generated assessments, "
            "not independent human ground truth."
        ),
    }

    REPORT_PATH.write_text(
        json.dumps(
            results,
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    print("\nPREDICT_LONG EVALUATION")
    print("=" * 55)

    print(f"Articles: {len(y_true)}")
    print(f"Accuracy: {accuracy:.4f}")
    print(f"Macro-F1: {macro_f1:.4f}")

    print("\nCLASSIFICATION REPORT")

    print(
        classification_report(
            y_true,
            y_pred,
            labels=CLASSES,
            zero_division=0,
        )
    )

    print("CONFUSION MATRIX")
    print("Rows = Actual | Columns = Predicted")
    print("Class order:", CLASSES)
    print(matrix)

    print("\nPREDICTION DISTRIBUTION")

    for label in CLASSES:
        print(f"{label}: {y_pred.count(label)}")

    print("\nCorrect:", results["correct_predictions"])
    print("Incorrect:", results["incorrect_predictions"])

    print("\nReport saved to:", REPORT_PATH)


if __name__ == "__main__":
    main()
