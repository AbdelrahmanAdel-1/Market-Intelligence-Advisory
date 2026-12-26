#!/usr/bin/env python3
"""Run the complete Laya sentiment pipeline."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from argparse import Namespace

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts" / "nlp"))

import run_laya_preprocessing as stage1
import run_laya_inference as stage2
import run_laya_aggregation as stage3


OUTPUT_DIR = ROOT / "data" / "processed" / "nlp" / "laya"
INPUT_FILE = ROOT / "data" / "exports" / "direct_poc_news_complete.json"
CONFIG_FILE = ROOT / "config" / "nlp" / "laya.yaml"

MANIFEST_PATH = OUTPUT_DIR / "laya_run_manifest.json"

STAGE1_FILES = [
    "laya_chunks.jsonl",
    "laya_processed_articles.jsonl",
    "laya_processing_report.json",
]

INFERENCE_FILES = [
    "chunk_predictions.jsonl",
    "failed_chunks.jsonl",
    "inference_report.json",
]

AGGREGATION_FILES = [
    "final_article_sentiment.jsonl",
    "aggregation_comparison.jsonl",
    "aggregation_report.json",
]


def sha256_file(path: Path) -> str:
    """Calculate a file's SHA-256 hash."""

    digest = hashlib.sha256()

    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)

    return digest.hexdigest()


def count_jsonl(path: Path) -> int:
    """Count non-empty JSONL records."""

    with path.open(encoding="utf-8-sig") as file:
        return sum(1 for line in file if line.strip())


def validate_stage1_outputs() -> tuple[bool, str]:
    """Validate existing preprocessing artifacts before reuse."""

    required = [
        OUTPUT_DIR / name
        for name in STAGE1_FILES
    ]

    for path in required:
        if not path.is_file():
            return False, f"Missing Stage 1 artifact: {path.name}"

    try:
        report = json.loads(
            (OUTPUT_DIR / "laya_processing_report.json")
            .read_text(encoding="utf-8")
        )

        chunks_count = count_jsonl(
            OUTPUT_DIR / "laya_chunks.jsonl"
        )

        articles_count = count_jsonl(
            OUTPUT_DIR / "laya_processed_articles.jsonl"
        )

        if report.get("tokenizer_type") != "laya":
            return False, "Unexpected tokenizer type."

        if not report.get("token_counts_are_actual_laya_tokens"):
            return False, "Token counts are not verified Laya token counts."

        if report.get("invalid_records") != 0:
            return False, "Stage 1 contains invalid records."

        if report.get("chunks_exceeding_configured_limit") != 0:
            return False, "Some chunks exceed the configured limit."

        if report.get("articles_failing_reconstruction"):
            return False, "Some articles failed reconstruction."

        if report.get("tokenizer_warning") is not None:
            return False, "Stage 1 report contains a tokenizer warning."

        if chunks_count != report.get("total_chunks"):
            return False, "Chunk count does not match Stage 1 report."

        if articles_count != report.get("processed_records"):
            return False, "Article count does not match Stage 1 report."

        if report.get("input_file") != str(INPUT_FILE):
            return False, "Stage 1 input file does not match configured input."

        return True, "Stage 1 artifacts validated."

    except Exception as exc:
        return False, f"Stage 1 validation failed: {exc}"


def build_manifest() -> dict:
    """Create a fingerprint of the source, configuration, and Stage 1 outputs."""

    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "input_sha256": sha256_file(INPUT_FILE),
        "config_sha256": sha256_file(CONFIG_FILE),
        "stage1_artifacts": {
            name: sha256_file(OUTPUT_DIR / name)
            for name in STAGE1_FILES
        },
    }


def save_manifest() -> None:
    """Persist the current Stage 1 fingerprint."""

    manifest = build_manifest()

    MANIFEST_PATH.write_text(
        json.dumps(manifest, indent=2),
        encoding="utf-8",
    )


def validate_manifest() -> tuple[bool, str]:
    """Check that the existing Stage 1 outputs match their fingerprint."""

    if not MANIFEST_PATH.is_file():
        return False, "No previous run manifest exists."

    try:
        saved = json.loads(
            MANIFEST_PATH.read_text(encoding="utf-8")
        )

        current = build_manifest()

        if saved.get("input_sha256") != current["input_sha256"]:
            return False, "Input dataset has changed."

        if saved.get("config_sha256") != current["config_sha256"]:
            return False, "Pipeline configuration has changed."

        if saved.get("stage1_artifacts") != current["stage1_artifacts"]:
            return False, "Stage 1 outputs have changed."

        return True, "Run manifest validated."

    except Exception as exc:
        return False, f"Manifest validation failed: {exc}"


def backup_existing_outputs() -> Path | None:
    """Move existing pipeline artifacts into a timestamped backup directory."""

    files = (
        STAGE1_FILES
        + INFERENCE_FILES
        + AGGREGATION_FILES
        + ["laya_run_manifest.json"]
    )

    existing = [
        OUTPUT_DIR / name
        for name in files
        if (OUTPUT_DIR / name).is_file()
    ]

    if not existing:
        return None

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    backup_dir = (
        ROOT
        / "data"
        / "interim"
        / "nlp"
        / "laya_raw"
        / "backups"
        / timestamp
    )

    backup_dir.mkdir(parents=True, exist_ok=False)

    for source in existing:
        destination = backup_dir / source.name
        shutil.move(str(source), str(destination))
        print(f"Backed up: {source.name}")

    return backup_dir


def run_stage1() -> int:
    """Execute preprocessing and chunking."""

    print("\n[1/3] STAGE 1 — PREPROCESSING AND CHUNKING")
    print("-" * 65)

    args = Namespace(
        input=None,
        output_dir=None,
        article_id=None,
        sample_size=None,
        show_chunks=False,
        max_display_chars=500,
        tokenizer="laya",
    )

    result = stage1.run(args)

    if result != 0:
        print(f"Stage 1 failed with exit code {result}.")
        return result

    valid, message = validate_stage1_outputs()

    if not valid:
        print(f"Stage 1 validation failed: {message}")
        return 2

    print(message)
    save_manifest()

    return 0


def run_stage2() -> int:
    """Execute resumable chunk-level inference."""

    print("\n[2/3] STAGE 2 — LAYA SENTIMENT INFERENCE")
    print("-" * 65)

    chunks_path = OUTPUT_DIR / "laya_chunks.jsonl"

    args = Namespace(
        input=chunks_path,
        output_dir=OUTPUT_DIR,
        device=None,
        max_chunks=None,
        article_id=None,
        article_ids_file=None,
        no_resume=False,
        no_checkpoint=False,
        allow_truncated=False,
        sample_size=5,
    )

    result = stage2.run(args)

    if result != 0:
        print(f"Stage 2 failed with exit code {result}.")
        print("Existing checkpoints have been preserved.")
        return result

    return 0


def run_stage3() -> int:
    """Execute article-level aggregation."""

    print("\n[3/3] STAGE 3 — ARTICLE-LEVEL AGGREGATION")
    print("-" * 65)

    args = Namespace(
        input_dir=OUTPUT_DIR,
        output_dir=OUTPUT_DIR,
        primary_method="token_count_weighted_mean",
    )

    result = stage3.run(args)

    if result != 0:
        print(f"Stage 3 failed with exit code {result}.")

    return result


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Run the complete Laya sentiment pipeline."
    )

    modes = p.add_mutually_exclusive_group()

    modes.add_argument(
        "--resume",
        dest="mode",
        action="store_const",
        const="resume",
        help="Reuse validated preprocessing and inference checkpoints (default).",
    )

    modes.add_argument(
        "--full-rebuild",
        dest="mode",
        action="store_const",
        const="full_rebuild",
        help="Back up existing artifacts and rebuild the entire pipeline.",
    )

    p.set_defaults(mode="resume")

    return p


def run() -> int:
    args = parser().parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("\n" + "=" * 65)
    print("FINAIRA — COMPLETE LAYA SENTIMENT PIPELINE")
    print("=" * 65)

    print(f"Execution mode: {args.mode.upper()}")

    if args.mode == "full_rebuild":
        print("\nBacking up existing pipeline artifacts...")

        backup_dir = backup_existing_outputs()

        if backup_dir:
            print(f"Backup directory: {backup_dir}")
        else:
            print("No existing pipeline artifacts to back up.")

        result = run_stage1()

        if result != 0:
            return result

    else:
        print("\nValidating existing preprocessing outputs...")

        valid, message = validate_stage1_outputs()

        if not valid:
            print(f"Cannot resume: {message}")
            print("Run with --full-rebuild to regenerate the pipeline.")
            return 2

        manifest_valid, manifest_message = validate_manifest()

        if not manifest_valid:
            if MANIFEST_PATH.exists():
                print(f"Cannot resume: {manifest_message}")
                print("Run with --full-rebuild to regenerate the pipeline.")
                return 2

            # First run after introducing manifest support.
            # The current Stage 1 outputs have just been independently
            # regenerated and validated.
            print("Initializing the Stage 1 run manifest.")
            save_manifest()

        else:
            print(message)
            print(manifest_message)

        print("Reusing existing Stage 1 outputs.")

    result = run_stage2()

    if result != 0:
        return result

    result = run_stage3()

    if result != 0:
        return result

    print("\n" + "=" * 65)
    print("COMPLETE LAYA PIPELINE FINISHED SUCCESSFULLY")
    print("=" * 65)

    print(f"Output directory: {OUTPUT_DIR}")
    print(f"Final sentiment: {OUTPUT_DIR / 'final_article_sentiment.jsonl'}")
    print(f"Comparison: {OUTPUT_DIR / 'aggregation_comparison.jsonl'}")
    print(f"Report: {OUTPUT_DIR / 'aggregation_report.json'}")

    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    raise SystemExit(run())