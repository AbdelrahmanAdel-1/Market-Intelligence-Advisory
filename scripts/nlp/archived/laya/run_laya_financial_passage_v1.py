"""Run isolated Laya financial passage sentiment v1 experiment."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "src"))

from egx_mi.nlp.laya.inference import (
    MODEL_ID,
    load_agent,
    load_prompt,
    run_inference,
)


BATCH_PATH = (
    ROOT / "data/processed/nlp/laya/archived/validation/validation_batch_01.jsonl"
)

PROMPT_PATH = (
    ROOT / "data/processed/nlp/laya/archived/historical_reports/prompts/sentiment_financial_passage_v1.txt"
)

OUTPUT_DIR = (
    ROOT / "data/processed/nlp/laya/archived/financial_passage_v1"
)

PROMPT_VERSION = "financial_passage_v1"


def main() -> None:
    print("=" * 65)
    print("LAYA FINANCIAL PASSAGE V1 EXPERIMENT")
    print("=" * 65)

    # 1. Validate input files.
    if not BATCH_PATH.exists():
        raise FileNotFoundError(BATCH_PATH)

    if not PROMPT_PATH.exists():
        raise FileNotFoundError(PROMPT_PATH)

    # 2. Load validation articles.
    records = []

    with BATCH_PATH.open(encoding="utf-8-sig") as file:
        for line in file:
            if line.strip():
                records.append(json.loads(line))

    article_ids = [str(record["article_id"]) for record in records]

    if len(article_ids) != 10 or len(set(article_ids)) != 10:
        raise ValueError(
            f"Expected 10 unique validation articles, got {len(article_ids)}"
        )

    # 3. Extract only fields required for inference.
    # Original predictions and reference assessments are excluded.
    chunks = []

    for record in records:
        article_id = str(record["article_id"])

        for chunk in record["chunks"]:
            chunks.append({
                "article_id": article_id,
                "chunk_index": int(chunk["chunk_index"]),
                "chunk_text": chunk["chunk_text"],
            })

    chunk_keys = [
        (chunk["article_id"], chunk["chunk_index"])
        for chunk in chunks
    ]

    if len(chunk_keys) != len(set(chunk_keys)):
        raise ValueError("Duplicate article/chunk combinations detected")

    if len(chunks) != sum(record["chunk_count"] for record in records):
        raise ValueError("Chunk count validation failed")

    print(f"Articles: {len(records)}")
    print(f"Chunks: {len(chunks)}")
    print(f"Prompt: {PROMPT_PATH.name}")
    print(f"Output: {OUTPUT_DIR}")

    # 4. Load experimental prompt.
    prompt = load_prompt(PROMPT_PATH)

    # 5. Prepare isolated experiment directory.
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    metadata_path = OUTPUT_DIR / "experiment_metadata.json"

    metadata = {
        "experiment": "Laya financial passage sentiment v1",
        "prompt_version": PROMPT_VERSION,
        "prompt_file": str(PROMPT_PATH.relative_to(ROOT)),
        "input_file": str(BATCH_PATH.relative_to(ROOT)),
        "article_count": len(records),
        "chunk_count": len(chunks),
        "article_ids": article_ids,
        "model_id": MODEL_ID,
        "device": "cuda",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "reference_labels_excluded_from_inference": True,
        "original_chunk_predictions_excluded": True,
    }

    metadata_path.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    # 6. Load Laya once.
    print("\nLoading Laya model on CUDA...")

    agent, model_version = load_agent(device="cuda")

    print(f"Model loaded: {MODEL_ID}")
    print(f"Laya version: {model_version}")

    # 7. Run isolated, resumable inference.
    print("\nStarting inference...")

    report = run_inference(
        chunks,
        agent=agent,
        output_dir=OUTPUT_DIR,
        prompt=prompt,
        prompt_version=PROMPT_VERSION,
        model_version=model_version,
        checkpoint_enabled=True,
        resume=True,
        fail_on_truncation=True,
        device="cuda",
        model_id=MODEL_ID,
        report_context={
            "experiment": "financial_passage_v1",
            "article_count": len(records),
            "input_file": str(BATCH_PATH),
        },
    )

    print("\n" + "=" * 65)
    print("EXPERIMENT INFERENCE COMPLETE")
    print("=" * 65)

    print(json.dumps(report, ensure_ascii=False, indent=2))

    print("\nOutput files:")
    print(f"Predictions: {OUTPUT_DIR / 'chunk_predictions.jsonl'}")
    print(f"Failures:    {OUTPUT_DIR / 'failed_chunks.jsonl'}")
    print(f"Report:      {OUTPUT_DIR / 'inference_report.json'}")


if __name__ == "__main__":
    main()
