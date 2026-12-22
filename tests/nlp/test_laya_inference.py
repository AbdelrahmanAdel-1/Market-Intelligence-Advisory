import json
import math
import sys
from types import SimpleNamespace

import pytest

from egx_mi.nlp.laya import inference


def chunk(article_id=7, index=0, text="ONLY THIS TEXT"):
    return {
        "article_id": article_id,
        "chunk_index": index,
        "chunk_text": text,
        "company_id": "SECRET",
        "url": "https://secret",
    }


def expected_prompt():
    return {
        "sentiment": {
            "type": "choice",
            "instructions": "سؤال المشاعر",
            "criteria": {
                "positive": "إيجابي",
                "negative": "سلبي",
                "neutral": "محايد",
            },
        }
    }


class Agent:
    def __init__(self, result=None, error=None):
        self.result = result or {
            "answers": {
                "sentiment": {
                    "probabilities": [0.8, 0.1, 0.1]
                }
            }
        }
        self.error = error
        self.calls = []

    def predict(self, *args):
        self.calls.append(args)
        if self.error:
            raise self.error
        return self.result


# ---------------------------------------------------------
# Prompt loading
# ---------------------------------------------------------

def test_load_prompt_utf8(tmp_path):
    path = tmp_path / "sentiment.txt"
    path.write_text(
        "سؤال المشاعر\n\n"
        "positive: إيجابي\n"
        "negative: سلبي\n"
        "neutral: محايد\n",
        encoding="utf-8",
    )

    result = inference.load_prompt(path)

    assert result == expected_prompt()


def test_load_prompt_uses_existing_project_prompt():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    prompt_path = root / "prompts/nlp/laya/sentiment.txt"

    result = inference.load_prompt(prompt_path)

    assert result["sentiment"]["type"] == "choice"
    assert "التوجه العاطفي العام" in result["sentiment"]["instructions"]
    assert result["sentiment"]["criteria"] == {
        "positive": "إيجابي",
        "negative": "سلبي",
        "neutral": "محايد",
    }


def test_load_prompt_rejects_missing_criteria(tmp_path):
    path = tmp_path / "sentiment.txt"
    path.write_text(
        "سؤال المشاعر\n"
        "positive: إيجابي\n"
        "negative: سلبي\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="criteria"):
        inference.load_prompt(path)


def test_load_prompt_rejects_empty_file(tmp_path):
    path = tmp_path / "sentiment.txt"
    path.write_text("", encoding="utf-8")

    with pytest.raises(ValueError, match="empty"):
        inference.load_prompt(path)


# ---------------------------------------------------------
# Model initialization
# ---------------------------------------------------------

def test_load_agent_uses_verified_model_and_device(monkeypatch):
    fake = SimpleNamespace(
        __version__="0.6.0",
        load=lambda model, device: (model, device),
    )

    monkeypatch.setitem(sys.modules, "laya", fake)

    agent, version = inference.load_agent("cuda")

    assert agent == (inference.MODEL_ID, "cuda")
    assert version == "0.6.0"


# ---------------------------------------------------------
# Inference input
# ---------------------------------------------------------

def test_model_receives_only_chunk_text_and_structured_prompt():
    agent = Agent()
    prompt = expected_prompt()

    inference.predict_chunk(
        agent,
        chunk(),
        prompt,
        prompt_version="v1",
    )

    assert agent.calls == [
        ("ONLY THIS TEXT", prompt)
    ]

    # Metadata must never be passed to the model.
    assert "SECRET" not in str(agent.calls)
    assert "https://secret" not in str(agent.calls)


# ---------------------------------------------------------
# Probability extraction and prediction
# ---------------------------------------------------------

def test_probability_extraction_prediction_and_entropy_confidence():
    row = inference.predict_chunk(
        Agent(),
        chunk(),
        expected_prompt(),
        prompt_version="v1",
    )

    assert row["sentiment_positive_probability"] == pytest.approx(0.8)
    assert row["sentiment_negative_probability"] == pytest.approx(0.1)
    assert row["sentiment_neutral_probability"] == pytest.approx(0.1)

    assert row["predicted_sentiment"] == "positive"
    assert row["answer_confidence"] == pytest.approx(0.8)

    expected_entropy = -(
        0.8 * math.log(0.8)
        + 0.1 * math.log(0.1)
        + 0.1 * math.log(0.1)
    ) / math.log(3)

    assert row["confidence"] == pytest.approx(1 - expected_entropy)


@pytest.mark.parametrize(
    "probabilities",
    [
        [float("nan"), 0, 1],
        [-0.1, 0.5, 0.6],
        [0.5, 0.2, 0.2],
        [1, 0],
        [float("inf"), 0, 0],
    ],
)
def test_invalid_probabilities_rejected(probabilities):
    agent = Agent({
        "answers": {
            "sentiment": {
                "probabilities": probabilities
            }
        }
    })

    with pytest.raises(ValueError):
        inference.predict_chunk(
            agent,
            chunk(),
            expected_prompt(),
            prompt_version="v1",
        )


def test_probabilities_can_be_extracted_from_dictionary():
    agent = Agent({
        "answers": {
            "sentiment": {
                "probabilities": {
                    "positive": 0.7,
                    "negative": 0.2,
                    "neutral": 0.1,
                }
            }
        }
    })

    row = inference.predict_chunk(
        agent,
        chunk(),
        expected_prompt(),
        prompt_version="v1",
    )

    assert row["predicted_sentiment"] == "positive"


# ---------------------------------------------------------
# Truncation
# ---------------------------------------------------------

def test_truncated_prediction_marked():
    agent = Agent({
        "answers": {
            "sentiment": {
                "probabilities": [0.2, 0.3, 0.5],
            }
        },
        "usage": {
            "truncated": True,
        },
    })

    row = inference.predict_chunk(
        agent,
        chunk(),
        expected_prompt(),
        prompt_version="v1",
    )

    assert row["truncated"] is True


# ---------------------------------------------------------
# Errors and CUDA OOM
# ---------------------------------------------------------

def test_model_error_and_cuda_oom():
    class OOM(Exception):
        pass

    oom = OOM("CUDA out of memory")

    with pytest.raises(OOM):
        inference.predict_chunk(
            Agent(error=oom),
            chunk(),
            expected_prompt(),
            prompt_version="v1",
        )

    assert inference._is_oom(oom)


# ---------------------------------------------------------
# Checkpoint and resume
# ---------------------------------------------------------

def test_checkpoint_resume_and_output_schema(tmp_path):
    agent = Agent()

    chunks = [
        chunk(1, 0),
        chunk(1, 1),
    ]

    report = inference.run_inference(
        chunks,
        agent=agent,
        output_dir=tmp_path,
        prompt=expected_prompt(),
        prompt_version="v1",
    )

    assert report["successfully_processed_chunks"] == 2

    resumed = inference.run_inference(
        chunks,
        agent=agent,
        output_dir=tmp_path,
        prompt=expected_prompt(),
        prompt_version="v1",
    )

    assert resumed["skipped_previously_completed_chunks"] == 2
    assert len(agent.calls) == 2

    rows = [
        json.loads(line)
        for line in (
            tmp_path / "chunk_predictions.jsonl"
        ).read_text(encoding="utf-8").splitlines()
    ]

    required = {
        "article_id",
        "chunk_index",
        "sentiment_positive_probability",
        "sentiment_negative_probability",
        "sentiment_neutral_probability",
        "predicted_sentiment",
        "model_id",
        "model_version",
        "prompt_version",
        "processing_status",
        "truncated",
        "confidence",
        "answer_confidence",
    }

    assert all(required <= set(row) for row in rows)

    assert len({
        (row["article_id"], row["chunk_index"])
        for row in rows
    }) == 2


def test_failed_chunk_persisted_and_retried(tmp_path):
    agent = Agent(error=RuntimeError("boom"))

    first = inference.run_inference(
        [chunk()],
        agent=agent,
        output_dir=tmp_path,
        prompt=expected_prompt(),
        prompt_version="v1",
    )

    assert first["failed_chunks"] == 1

    failed = json.loads(
        (tmp_path / "failed_chunks.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()[0]
    )

    assert failed["article_id"] == 7
    assert "boom" in failed["error"]


def test_incomplete_trailing_checkpoint_record_is_repaired(tmp_path):
    path = tmp_path / "chunk_predictions.jsonl"

    valid = inference.predict_chunk(
        Agent(),
        chunk(),
        expected_prompt(),
        prompt_version="v1",
    )

    path.write_text(
        json.dumps(valid) + "\n{",
        encoding="utf-8",
    )

    rows, invalid = inference.read_checkpoint(path)

    assert len(rows) == 1
    assert invalid == 1
    assert path.read_text(encoding="utf-8").endswith("\n")


def test_truncated_goes_to_failures_by_default(tmp_path):
    agent = Agent({
        "answers": {
            "sentiment": {
                "probabilities": [0.2, 0.3, 0.5],
            }
        },
        "usage": {
            "truncated": True,
        },
    })

    report = inference.run_inference(
        [chunk()],
        agent=agent,
        output_dir=tmp_path,
        prompt=expected_prompt(),
        prompt_version="v1",
    )

    assert report["failed_chunks"] == 1
    assert report["truncated_chunks"] == 1

    assert not (
        tmp_path / "chunk_predictions.jsonl"
    ).exists()
