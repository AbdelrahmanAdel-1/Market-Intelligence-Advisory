from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "src"))

from egx_mi.nlp.laya.inference import (
    CLASSES,
    MODEL_ID,
    load_agent,
    load_prompt,
)


# =========================================================
# CONFIGURATION
# =========================================================

SAMPLE_PATH = Path(
    ROOT / "data/processed/nlp/laya/archived/validation/validation_sample_100.jsonl"
)

ARTICLES_PATH = Path(
    ROOT / "data/processed/nlp/laya/laya_processed_articles.jsonl"
)

OUTPUT_DIR = Path(
    ROOT / "data/processed/nlp/laya/archived/predict_long_100"
)

PREDICTIONS_PATH = OUTPUT_DIR / "article_predictions.jsonl"
FAILURES_PATH = OUTPUT_DIR / "failed_articles.jsonl"
REPORT_PATH = OUTPUT_DIR / "inference_report.json"

PROMPT_PATH = ROOT / "prompts/nlp/laya/sentiment.txt"

PROMPT_VERSION = "laya-sentiment-v1"


# =========================================================
# INPUT LOADING
# =========================================================

def load_validation_ids() -> list[str]:

    ids = []

    with SAMPLE_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                row = json.loads(line)
                ids.append(str(row["article_id"]))

    if len(ids) != 100:
        raise ValueError(
            f"Expected 100 validation articles, found {len(ids)}"
        )

    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate article IDs found")

    return ids


def load_articles(
    target_ids: set[str],
) -> dict[str, dict[str, Any]]:

    articles = {}

    with ARTICLES_PATH.open("r", encoding="utf-8") as f:

        for line in f:

            if not line.strip():
                continue

            row = json.loads(line)
            article_id = str(row["article_id"])

            if article_id not in target_ids:
                continue

            title = row.get("preprocessed_title") or ""
            body = row.get("preprocessed_body") or ""

            article_text = "\n\n".join(
                part for part in (title, body) if part
            ).strip()

            if not article_text:
                raise ValueError(
                    f"Empty preprocessed text: {article_id}"
                )

            articles[article_id] = {
                "article_id": article_id,
                "article_text": article_text,
                "metadata": row.get("metadata", {}),
            }

    missing = target_ids - set(articles)

    if missing:
        raise ValueError(
            f"Missing articles: {sorted(missing)}"
        )

    return articles


# =========================================================
# CHECKPOINT MANAGEMENT
# =========================================================

def load_checkpoint() -> dict[str, dict[str, Any]]:

    completed = {}

    if not PREDICTIONS_PATH.exists():
        return completed

    raw = PREDICTIONS_PATH.read_bytes()
    lines = raw.splitlines(keepends=True)

    offset = 0

    for index, raw_line in enumerate(lines):

        try:

            row = json.loads(raw_line.decode("utf-8"))
            article_id = str(row["article_id"])

            probabilities = [
                float(row[f"sentiment_{name}_probability"])
                for name in CLASSES
            ]

            valid = (
                row.get("processing_status") == "success"
                and all(
                    math.isfinite(p) and 0 <= p <= 1
                    for p in probabilities
                )
                and math.isclose(
                    sum(probabilities),
                    1.0,
                    abs_tol=1e-3,
                )
            )

            if not valid:
                raise ValueError("Invalid checkpoint prediction")

            completed[article_id] = row

        except Exception:

            if index == len(lines) - 1:

                with PREDICTIONS_PATH.open("r+b") as f:
                    f.truncate(offset)

            else:
                raise ValueError(
                    f"Corrupt checkpoint record at line {index + 1}"
                )

        else:
            offset += len(raw_line)

    return completed


def append_jsonl(
    path: Path,
    row: dict[str, Any],
) -> None:

    with path.open("a", encoding="utf-8", newline="\n") as f:

        f.write(
            json.dumps(
                row,
                ensure_ascii=False,
                allow_nan=False,
            ) + "\n"
        )

        f.flush()


# =========================================================
# PREDICTION VALIDATION
# =========================================================

def extract_prediction(
    result: dict[str, Any],
) -> dict[str, Any]:

    answer = result["answers"]["sentiment"]
    probabilities = answer["probabilities"]

    if isinstance(probabilities, dict):

        values = [
            float(probabilities[name])
            for name in CLASSES
        ]

    else:
        values = [float(value) for value in probabilities]

    if len(values) != 3:
        raise ValueError(
            "Expected three sentiment probabilities"
        )

    if not all(
        math.isfinite(p) and 0 <= p <= 1
        for p in values
    ):
        raise ValueError(
            f"Invalid probabilities: {values}"
        )

    total = sum(values)

    if not math.isclose(
        total,
        1.0,
        abs_tol=1e-3,
    ):
        raise ValueError(
            f"Probability sum is invalid: {total}"
        )

    values = [p / total for p in values]

    usage = result.get("usage") or {}

    if not isinstance(usage, dict):
        raise ValueError("Invalid usage metadata")

    truncated = usage.get("truncated", 0)

    if truncated > 0:
        raise ValueError(
            f"Prediction was truncated: {truncated}"
        )

    predicted = CLASSES[values.index(max(values))]

    return {
        "sentiment_positive_probability": values[0],
        "sentiment_negative_probability": values[1],
        "sentiment_neutral_probability": values[2],
        "predicted_sentiment": predicted,
        "answer_confidence": answer.get("answer_confidence"),
        "confidence": answer.get("confidence"),
        "window": answer.get("window"),
        "usage": usage,
    }


# =========================================================
# WINDOW CONFIGURATION
# =========================================================

def get_window_configuration(
    agent: Any,
    prompt: dict[str, Any],
) -> dict[str, Any]:

    import laya.agent as agent_module

    internal_question = agent._to_internal(
        prompt["sentiment"]
    )

    window, stride, room = agent_module.window_budget(
        agent.tok,
        [internal_question],
        agent.cfg["max_len"],
        agent.cfg["head_max_len"],
    )

    return {
        "max_len": agent.cfg["max_len"],
        "head_max_len": agent.cfg["head_max_len"],
        "effective_window": window,
        "stride": stride,
        "available_state_room": room,
    }


# =========================================================
# MAIN EXPERIMENT
# =========================================================

def run(
    device: str = "cuda",
    resume: bool = True,
    article_id: str | None = None,
) -> None:

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    validation_ids = load_validation_ids()

    # Optional single-article pilot.
    if article_id is not None:

        if article_id not in validation_ids:
            raise ValueError(
                f"Article {article_id} is not in validation sample"
            )

        validation_ids = [article_id]

    articles = load_articles(set(validation_ids))

    prompt = load_prompt(PROMPT_PATH)

    agent, model_version = load_agent(
        device=device,
        model_id=MODEL_ID,
    )

    window_config = get_window_configuration(
        agent,
        prompt,
    )

    completed = load_checkpoint() if resume else {}

    if not resume and PREDICTIONS_PATH.exists():
        raise RuntimeError(
            "Predictions already exist. Move the experiment "
            "directory before starting a fresh run."
        )

    print("\n" + "=" * 60)
    print("LAYA PREDICT_LONG EXPERIMENT")
    print("=" * 60)

    print("Articles:", len(validation_ids))
    print("Previously completed:", len(completed))
    print(
        "Remaining:",
        sum(
            article not in completed
            for article in validation_ids
        ),
    )

    print("Model:", MODEL_ID)
    print("Model version:", model_version)
    print("Prompt:", PROMPT_VERSION)
    print("Window configuration:", window_config)

    print("=" * 60 + "\n")

    started = time.perf_counter()

    processed = 0
    failed = 0

    for position, current_id in enumerate(
        validation_ids,
        start=1,
    ):

        if current_id in completed:
            print(
                f"[{position}/{len(validation_ids)}] "
                f"SKIPPED: {current_id}"
            )
            continue

        article = articles[current_id]

        article_started = time.perf_counter()

        try:

            result = agent.predict_long(
                article["article_text"],
                prompt,
            )

            prediction = extract_prediction(result)

            row = {
                "article_id": current_id,
                "metadata": article["metadata"],
                "article_character_count": len(
                    article["article_text"]
                ),
                **prediction,
                "model_id": MODEL_ID,
                "model_version": model_version,
                "prompt_version": PROMPT_VERSION,
                "inference_method": "predict_long",
                "processing_status": "success",
                "inference_duration_seconds": (
                    time.perf_counter() - article_started
                ),
            }

            append_jsonl(
                PREDICTIONS_PATH,
                row,
            )

            completed[current_id] = row
            processed += 1

            print(
                f"[{position}/{len(validation_ids)}] "
                f"SUCCESS | Article {current_id} | "
                f"Windows: {prediction['usage'].get('windows')} | "
                f"Sentiment: {prediction['predicted_sentiment']}"
            )

        except Exception as exc:

            failure = {
                "article_id": current_id,
                "processing_status": "failed",
                "error": f"{type(exc).__name__}: {exc}",
                "model_version": model_version,
                "prompt_version": PROMPT_VERSION,
            }

            append_jsonl(
                FAILURES_PATH,
                failure,
            )

            failed += 1

            print(
                f"[{position}/{len(validation_ids)}] "
                f"FAILED | Article {current_id} | {exc}"
            )

            if "out of memory" in str(exc).lower():

                try:
                    import torch
                    torch.cuda.empty_cache()

                except Exception:
                    pass

    duration = time.perf_counter() - started

    report = {
        "experiment": "laya_predict_long_100",
        "model_id": MODEL_ID,
        "model_version": model_version,
        "prompt_version": PROMPT_VERSION,
        "inference_method": "predict_long",
        "total_articles_requested": len(validation_ids),
        "successful_predictions_total": len(completed),
        "newly_processed": processed,
        "failed_articles_this_run": failed,
        "window_configuration": window_config,
        "execution_device": device,
        "execution_duration_seconds": duration,
        "checkpoint_enabled": True,
        "resume_enabled": resume,
    }

    REPORT_PATH.write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        ) + "\n",
        encoding="utf-8",
    )

    print("\nEXPERIMENT SUMMARY")
    print(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
        )
    )


# =========================================================
# CLI
# =========================================================

if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Run isolated Laya predict_long experiment"
    )

    parser.add_argument(
        "--device",
        default="cuda",
    )

    parser.add_argument(
        "--no-resume",
        action="store_true",
    )

    parser.add_argument(
        "--article-id",
        type=str,
        default=None,
        help="Run only one article (pilot mode)",
    )

    args = parser.parse_args()

    run(
        device=args.device,
        resume=not args.no_resume,
        article_id=args.article_id,
    )
