from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / "data/processed/nlp/laya/archived/validation"

SAMPLE_PATH = BASE / "validation_sample_100.jsonl"

BATCH_PATHS = [
    BASE / "validation_batch_01.jsonl",
    BASE / "validation_batch_02.jsonl",
]


def read_jsonl(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig") as f:
        return [json.loads(line) for line in f if line.strip()]


def main():
    sample = read_jsonl(SAMPLE_PATH)

    # Collect reference assessments from both batches.
    reference_labels = {}

    for batch_path in BATCH_PATHS:
        for row in read_jsonl(batch_path):
            article_id = str(row["article_id"])
            assessment = row.get("independent_assessment", {})
            sentiment = assessment.get("sentiment")

            if sentiment not in {"positive", "negative", "neutral"}:
                raise ValueError(
                    f"Invalid reference label in {batch_path.name}: "
                    f"{article_id} -> {sentiment}"
                )

            if article_id in reference_labels:
                raise ValueError(
                    f"Duplicate reference label: {article_id}"
                )

            reference_labels[article_id] = assessment

    # Validate sample IDs.
    sample_ids = [str(row["article_id"]) for row in sample]

    if len(sample_ids) != len(set(sample_ids)):
        raise ValueError("Duplicate article IDs in validation sample.")

    if set(sample_ids) != set(reference_labels):
        missing = set(sample_ids) - set(reference_labels)
        extra = set(reference_labels) - set(sample_ids)

        raise ValueError(
            f"ID mismatch. Missing labels: {missing}; "
            f"Extra labels: {extra}"
        )

    # Restore labels without changing other sample fields.
    for row in sample:
        article_id = str(row["article_id"])
        row["independent_assessment"] = reference_labels[article_id]

    # Verify all assessments.
    for row in sample:
        assessment = row["independent_assessment"]

        assert assessment["sentiment"] in {
            "positive", "negative", "neutral"
        }

    # Create backup before replacing the original.
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = SAMPLE_PATH.with_name(
        f"validation_sample_100.backup_{timestamp}.jsonl"
    )

    shutil.copy2(SAMPLE_PATH, backup_path)

    # Write to temporary file, then replace original atomically.
    temp_path = SAMPLE_PATH.with_suffix(".tmp")

    with temp_path.open("w", encoding="utf-8") as f:
        for row in sample:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    temp_path.replace(SAMPLE_PATH)

    # Final verification.
    restored = read_jsonl(SAMPLE_PATH)

    distribution = {
        label: sum(
            r["independent_assessment"]["sentiment"] == label
            for r in restored
        )
        for label in ("positive", "negative", "neutral")
    }

    print("=" * 55)
    print("REFERENCE LABEL RESTORATION: SUCCESS")
    print("=" * 55)
    print("Articles restored:", len(restored))
    print("Unique IDs:", len({str(r["article_id"]) for r in restored}))
    print("Label distribution:", distribution)
    print("Missing labels:", sum(
        not r["independent_assessment"]["sentiment"]
        for r in restored
    ))
    print("Backup:", backup_path)


if __name__ == "__main__":
    main()
