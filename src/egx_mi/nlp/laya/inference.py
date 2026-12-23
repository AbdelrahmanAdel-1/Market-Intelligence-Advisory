"""Chunk-level sentiment inference and resumable checkpoint management for Laya."""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any, Iterable

MODEL_ID = "convaiinnovations/laya-multilingual"
CLASSES = ("positive", "negative", "neutral")


def load_prompt(path: str | Path) -> dict[str, Any]:
    """Load sentiment instructions and construct Laya's choice definition."""
    lines = Path(path).read_text(encoding="utf-8-sig").splitlines()

    criteria = {}
    instruction_lines = []

    for line in lines:
        stripped = line.strip()

        if not stripped:
            if not criteria:
                instruction_lines.append("")
            continue

        if ":" in stripped:
            label, value = stripped.split(":", 1)
            label = label.strip()
            value = value.strip()

            if label in {"positive", "negative", "neutral"} and value:
                criteria[label] = value
                continue

        if not criteria:
            instruction_lines.append(stripped)

    instructions = "\n".join(instruction_lines).strip()

    if not instructions:
        raise ValueError(f"Sentiment prompt is empty: {path}")

    expected = {"positive", "negative", "neutral"}

    if set(criteria) != expected:
        raise ValueError(
            f"Invalid sentiment criteria. Expected {expected}, got {set(criteria)}"
        )

    return {
        "sentiment": {
            "type": "choice",
            "instructions": instructions,
            "criteria": criteria,
        }
    }


def load_agent(
    device: str = "cuda",
    model_id: str = MODEL_ID,
) -> tuple[Any, str | None]:
    """Load the Laya model."""
    try:
        import laya
    except Exception as exc:
        raise RuntimeError(
            "Laya runtime is unavailable; install/recover the approved runtime "
            "before real inference"
        ) from exc

    return laya.load(model_id, device=device), getattr(laya, "__version__", None)


def _is_oom(exc: BaseException) -> bool:
    """Identify CUDA out-of-memory exceptions."""
    if "out of memory" in str(exc).lower() and "cuda" in str(exc).lower():
        return True

    try:
        import torch

        return isinstance(exc, torch.cuda.OutOfMemoryError)
    except Exception:
        return False


def predict_chunk(
    agent: Any,
    chunk: dict[str, Any],
    prompt: dict[str, Any],
    *,
    prompt_version: str,
    model_version: str | None = None,
) -> dict[str, Any]:
    """Run sentiment inference using only chunk text and the structured prompt."""

    started = time.perf_counter()

    result = agent.predict(chunk["chunk_text"], prompt)

    elapsed = time.perf_counter() - started

    try:
        probs = result["answers"]["sentiment"]["probabilities"]

        if isinstance(probs, dict):
            values = [float(probs[name]) for name in CLASSES]
        else:
            values = [float(value) for value in probs]

    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise ValueError(
            "Laya response lacks three sentiment class probabilities"
        ) from exc

    if len(values) != 3 or not all(
        math.isfinite(p) and 0 <= p <= 1 for p in values
    ):
        raise ValueError(f"Invalid sentiment probabilities: {values!r}")

    total = sum(values)

    if not math.isclose(total, 1.0, rel_tol=0.0, abs_tol=1e-3):
        raise ValueError(
            f"Sentiment probabilities sum to {total}, expected approximately 1"
        )

    values = [value / total for value in values]

    max_probability = max(values)

    entropy = -sum(
        p * math.log(p) for p in values if p > 0
    ) / math.log(3)

    answer = result["answers"]["sentiment"]

    # Laya's verified response places truncation under result["usage"].
    usage = result.get("usage") or {}

    if not isinstance(usage, dict):
        raise ValueError("Invalid Laya usage metadata")

    truncated = bool(
        usage.get(
            "truncated",
            answer.get("truncated", result.get("truncated", False)),
        )
    )

    return {
        "article_id": chunk["article_id"],
        "chunk_index": chunk["chunk_index"],

        "sentiment_positive_probability": values[0],
        "sentiment_negative_probability": values[1],
        "sentiment_neutral_probability": values[2],

        "predicted_sentiment": CLASSES[values.index(max_probability)],

        "model_id": MODEL_ID,
        "model_version": model_version,
        "prompt_version": prompt_version,

        "processing_status": "truncated" if truncated else "success",
        "truncated": truncated,

        "confidence": 1.0 - entropy,
        "answer_confidence": max_probability,

        "inference_duration_seconds": elapsed,

        "token_usage": result.get("token_usage", usage),

        "inference_metadata": {
            key: value
            for key, value in result.items()
            if key not in {"answers", "token_usage", "usage"}
        },

        "raw_response_metadata": result,
    }


def read_checkpoint(
    path: Path,
) -> tuple[dict[tuple[str, int], dict[str, Any]], int]:
    """Read valid complete records and repair a malformed trailing record."""

    completed: dict[tuple[str, int], dict[str, Any]] = {}
    invalid = 0

    if not path.exists():
        return completed, invalid

    raw = path.read_bytes()
    lines = raw.splitlines(keepends=True)
    offset = 0

    for i, raw_line in enumerate(lines):
        line = raw_line.decode(
            "utf-8",
            errors="replace",
        ).rstrip("\r\n")

        if not line.strip():
            offset += len(raw_line)
            continue

        try:
            row = json.loads(line)

            key = (
                str(row["article_id"]),
                int(row["chunk_index"]),
            )

            probs = [
                float(row[f"sentiment_{name}_probability"])
                for name in CLASSES
            ]

            if (
                row.get("processing_status") not in {"success", "truncated"}
                or not all(
                    math.isfinite(p) and 0 <= p <= 1
                    for p in probs
                )
                or not math.isclose(
                    sum(probs),
                    1.0,
                    abs_tol=1e-3,
                )
            ):
                raise ValueError("Invalid checkpoint prediction")

            completed[key] = row

        except Exception:
            invalid += 1

            if i == len(lines) - 1:
                with path.open("r+b") as file:
                    file.truncate(offset)
            else:
                offset += len(raw_line)

        else:
            offset += len(raw_line)

    return completed, invalid


def _append(path: Path, row: dict[str, Any]) -> None:
    """Append one JSONL record safely."""
    with path.open("a", encoding="utf-8", newline="\n") as file:
        file.write(
            json.dumps(
                row,
                ensure_ascii=False,
                allow_nan=False,
            ) + "\n"
        )
        file.flush()


def run_inference(
    chunks: Iterable[dict[str, Any]],
    *,
    agent: Any,
    output_dir: str | Path,
    prompt: dict[str, Any],
    prompt_version: str,
    model_version: str | None = None,
    checkpoint_enabled: bool = True,
    resume: bool = True,
    fail_on_truncation: bool = True,
    device: str = "cuda",
    model_id: str = MODEL_ID,
    report_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run chunk-level inference with incremental checkpointing."""

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    predictions_path = out / "chunk_predictions.jsonl"
    failures_path = out / "failed_chunks.jsonl"

    chunks = list(chunks)

    done, invalid_records = (
        read_checkpoint(predictions_path)
        if checkpoint_enabled and resume
        else ({}, 0)
    )

    existing_failures, _ = read_checkpoint(failures_path)

    start = time.perf_counter()

    processed = 0
    failed = 0
    truncated = 0
    skipped = 0

    attempted_keys: set[tuple[str, int]] = set()

    for chunk in chunks:
        key = (
            str(chunk["article_id"]),
            int(chunk["chunk_index"]),
        )

        if key in attempted_keys:
            raise ValueError(f"Duplicate input chunk key: {key}")

        attempted_keys.add(key)

        if key in done:
            skipped += 1
            continue

        if key in existing_failures and not resume:
            continue

        try:
            row = predict_chunk(
                agent,
                chunk,
                prompt,
                prompt_version=prompt_version,
                model_version=model_version,
            )

            if row["truncated"] and fail_on_truncation:
                _append(
                    failures_path,
                    {
                        **row,
                        "error": "Prediction was truncated",
                    },
                )

                failed += 1
                truncated += 1
                continue

            _append(predictions_path, row)

            done[key] = row
            processed += 1
            truncated += int(row["truncated"])

        except Exception as exc:
            failure = {
                "article_id": chunk["article_id"],
                "chunk_index": chunk["chunk_index"],
                "processing_status": "failed",
                "model_id": model_id,
                "prompt_version": prompt_version,
                "error": f"{type(exc).__name__}: {exc}",
                "cuda_oom": _is_oom(exc),
            }

            _append(failures_path, failure)
            failed += 1

            if failure["cuda_oom"]:
                try:
                    import torch

                    torch.cuda.empty_cache()

                except Exception:
                    pass

    total_duration = time.perf_counter() - start

    report = {
        "total_input_chunks": len(chunks),
        "successfully_processed_chunks": processed,
        "failed_chunks": failed,
        "truncated_chunks": truncated,
        "skipped_previously_completed_chunks": skipped,

        "model_id": model_id,
        "model_version": model_version,
        "prompt_version": prompt_version,

        "execution_device": device,
        "execution_duration_seconds": total_duration,

        "probability_validation": {
            "validated_prediction_count": len(done),
            "invalid_checkpoint_records": invalid_records,
            "sum_tolerance": 1e-3,
            "class_order": list(CLASSES),
        },

        "checkpoint": {
            "enabled": checkpoint_enabled,
            "resume": resume,
            "resume_records_loaded": len(done),
            "predictions_path": str(predictions_path),
        },

        **(report_context or {}),
    }

    (out / "inference_report.json").write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        ) + "\n",
        encoding="utf-8",
    )

    return report
