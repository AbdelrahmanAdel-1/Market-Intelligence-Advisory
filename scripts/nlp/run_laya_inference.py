#!/usr/bin/env python3
"""Run Stage 2: infer Laya sentiment independently for each Stage 1 chunk."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from egx_mi.nlp.laya.inference import (
    MODEL_ID,
    load_agent,
    load_prompt,
    run_inference,
)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)

    p.add_argument("--input", type=Path, help="Stage 1 chunk JSONL")
    p.add_argument("--output-dir", type=Path, help="Stage 2 output directory")
    p.add_argument(
        "--device",
        default=None,
        help="Laya device (defaults to config setting; auto resolves to cuda)",
    )
    p.add_argument(
        "--max-chunks",
        type=int,
        help="Process only the first N filtered chunks",
    )
    p.add_argument("--article-id", help="Restrict inference to one article")
    p.add_argument(
        "--article-ids-file",
        type=Path,
        help="JSON file containing article_ids to process",
    )
    p.add_argument(
        "--no-resume",
        action="store_true",
        help="Do not skip valid saved predictions",
    )
    p.add_argument(
        "--no-checkpoint",
        action="store_true",
        help="Disable incremental prediction writes",
    )
    p.add_argument(
        "--allow-truncated",
        action="store_true",
        help="Save truncated output as a prediction",
    )
    p.add_argument(
        "--sample-size",
        type=int,
        default=5,
        help="Number of concise prediction rows to print",
    )

    return p


def _config() -> dict:
    try:
        import yaml
    except ImportError as exc:
        raise RuntimeError(
            "PyYAML is required to read config/nlp/laya.yaml"
        ) from exc

    return yaml.safe_load(
        (ROOT / "config/nlp/laya.yaml").read_text(encoding="utf-8")
    )


def _read_chunks(path: Path) -> list[dict]:
    rows = []

    with path.open(encoding="utf-8-sig") as f:
        for number, line in enumerate(f, 1):
            if not line.strip():
                continue

            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Malformed chunk JSONL line {number}: {exc}"
                ) from exc

            if (
                not isinstance(row, dict)
                or "article_id" not in row
                or not isinstance(row.get("chunk_index"), int)
                or not isinstance(row.get("chunk_text"), str)
                or not row["chunk_text"].strip()
            ):
                raise ValueError(
                    f"Incompatible Stage 1 chunk schema at line {number}"
                )

            rows.append(row)

    return rows


def _read_article_ids(path: Path) -> set[str]:
    if not path.is_file():
        raise FileNotFoundError(
            f"Article selection file not found: {path}"
        )

    data = json.loads(path.read_text(encoding="utf-8-sig"))

    if not isinstance(data, dict):
        raise ValueError("Article selection file must contain a JSON object")

    article_ids = data.get("article_ids")

    if not isinstance(article_ids, list) or not article_ids:
        raise ValueError(
            "Article selection file must contain a non-empty article_ids list"
        )

    normalized = [str(article_id) for article_id in article_ids]

    if any(not article_id.strip() for article_id in normalized):
        raise ValueError("Article IDs cannot be empty")

    if len(normalized) != len(set(normalized)):
        raise ValueError("Duplicate article IDs found in selection file")

    return set(normalized)


def run(args: argparse.Namespace) -> int:
    try:
        if args.article_id is not None and args.article_ids_file is not None:
            raise ValueError(
                "Use either --article-id or --article-ids-file, not both"
            )

        config = _config()

        source = (
            args.input
            or ROOT / "data/processed/nlp/laya/laya_chunks.jsonl"
        )

        output = (
            args.output_dir
            or ROOT / "data/processed/nlp/laya"
        )

        source = source if source.is_absolute() else ROOT / source
        output = output if output.is_absolute() else ROOT / output

        report_path = source.parent / "laya_processing_report.json"

        if not source.is_file() or not report_path.is_file():
            raise ValueError(
                f"Stage 1 outputs are required: {source} and {report_path}"
            )

        stage1 = json.loads(
            report_path.read_text(encoding="utf-8")
        )

        chunks = _read_chunks(source)

        if (
            stage1.get("total_chunks") != len(chunks)
            or not stage1.get("token_counts_are_actual_laya_tokens")
        ):
            raise ValueError(
                "Stage 1 report/chunk count mismatch "
                "or chunk provenance is not verified"
            )

        selected_article_ids = None

        if args.article_id is not None:
            selected_article_ids = {str(args.article_id)}

        elif args.article_ids_file is not None:
            ids_path = args.article_ids_file
            ids_path = (
                ids_path if ids_path.is_absolute()
                else ROOT / ids_path
            )

            selected_article_ids = _read_article_ids(ids_path)

        if selected_article_ids is not None:
            available_ids = {
                str(chunk["article_id"]) for chunk in chunks
            }

            missing_ids = selected_article_ids - available_ids

            if missing_ids:
                raise ValueError(
                    f"Selected article IDs not found in Stage 1: "
                    f"{sorted(missing_ids)}"
                )

            chunks = [
                chunk
                for chunk in chunks
                if str(chunk["article_id"]) in selected_article_ids
            ]

        if args.max_chunks is not None:
            if args.max_chunks < 0:
                raise ValueError("--max-chunks must be non-negative")

            chunks = chunks[:args.max_chunks]

        if not chunks:
            raise ValueError("No chunks selected")

        selected_article_count = len({
            str(chunk["article_id"]) for chunk in chunks
        })

        model_id = config["model"]["identifier"]

        if model_id != MODEL_ID:
            raise ValueError(
                f"Configured model is not the verified model: {model_id}"
            )

        prompt_path = ROOT / config["reproducibility"]["prompt_path"]
        prompt = load_prompt(prompt_path)

        device = args.device or config["model"].get("device", "cuda")
        device = "cuda" if device == "auto" else device

        print("Inference selection:")
        print(f"  Selected articles: {selected_article_count}")
        print(f"  Selected chunks: {len(chunks)}")
        print(f"  Device: {device}")

        # Load the model once for the entire selected dataset.
        agent, model_version = load_agent(device, model_id)

        result = run_inference(
            chunks,
            agent=agent,
            output_dir=output,
            prompt=prompt,
            prompt_version=config["reproducibility"]["prompt_version"],
            model_version=model_version,
            checkpoint_enabled=not args.no_checkpoint,
            resume=not args.no_resume,
            fail_on_truncation=not args.allow_truncated,
            device=device,
            report_context={
                "input_path": str(source),
                "stage1_total_chunks": stage1["total_chunks"],
                "selected_input_chunks": len(chunks),
                "selected_article_count": selected_article_count,
                "batch_size": 1,
            },
        )

        summary_keys = (
            "total_input_chunks",
            "successfully_processed_chunks",
            "failed_chunks",
            "truncated_chunks",
            "skipped_previously_completed_chunks",
            "execution_device",
            "execution_duration_seconds",
        )

        print(
            json.dumps(
                {key: result[key] for key in summary_keys},
                indent=2,
            )
        )

        predpath = output / "chunk_predictions.jsonl"

        if predpath.exists() and args.sample_size > 0:
            samples = []

            with predpath.open(encoding="utf-8") as f:
                for line in f:
                    row = json.loads(line)

                    if (
                        selected_article_ids is None
                        or str(row["article_id"]) in selected_article_ids
                    ):
                        samples.append({
                            key: row[key]
                            for key in (
                                "article_id",
                                "chunk_index",
                                "predicted_sentiment",
                                "sentiment_positive_probability",
                                "sentiment_negative_probability",
                                "sentiment_neutral_probability",
                                "confidence",
                                "answer_confidence",
                                "truncated",
                            )
                        })

                        if len(samples) >= args.sample_size:
                            break

            if samples:
                print(
                    "Sample predictions:\n"
                    + json.dumps(
                        samples,
                        ensure_ascii=False,
                        indent=2,
                    )
                )

        return 1 if result["failed_chunks"] else 0

    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(run(parser().parse_args()))