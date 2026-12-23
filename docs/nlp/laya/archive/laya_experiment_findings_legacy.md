# Laya experiment findings

This document records the local Laya experiment evidence supplied for the
NLP-L1-US01 foundation. It is not an evaluation of sentiment accuracy.

## Verified experimental findings

- Python 3.11.9 and PyTorch 2.11.0+cu126 were used.
- CUDA was available on an NVIDIA GeForce MX450 with 2 GB dedicated VRAM.
- The `laya` package was installed and working in that tested environment.
- `laya.load("convaiinnovations/laya-multilingual", device="cuda")` loaded
  the model successfully.
- Arabic article inference succeeded using `agent.predict(article, questions)`.
- Class probabilities were returned at
  `result["answers"]["sentiment"]["probabilities"]` with keys `positive`,
  `negative`, and `neutral`.
- Inference usage included `truncated` and `input_tokens` metadata.
- A long-input stress test processed four consecutive chunks successfully;
  peak VRAM was approximately 1.48 GB and no truncation was reported.
- The long-input test used synthetic repeated sentences. It is a technical
  stress test, not a valid evaluation of sentiment quality.
- The chunking in that stress test used tokenizer decode/re-encode behavior;
  it is not the production strategy. Production chunks must preserve source
  text losslessly and must not reconstruct text by tokenizer decoding.

The values in the experiment description (for example, 0.9998 positive) are an
illustrative output shape, not a general performance claim. No sentiment
accuracy or calibration has been validated.

## Proposed implementation decisions

- Keep Laya article-level inference independent of the existing company-level
  sentiment implementation and Qwen event extraction.
- Start with one model load per run, sequential chunk inference, batch size 1,
  target chunks of 700 tokens, a hard maximum of 760, and no overlap.
- Preserve title and body as separate normalized fields until chunking; preserve
  all source text losslessly, split oversized sentences at whitespace
  boundaries, and reject truncated inference.
- Retain equal-weighted mean, token-count-weighted mean, and majority vote as
  separate experimental aggregations.
- Track chunk and article progress with incremental checkpoint persistence and
  retry failed chunks.
- Monitor GPU memory in real runs. The four-chunk stress test does not establish
  memory behavior for all article lengths or datasets.

## Stage 1 runnable demonstration

Run from any working directory:

```text
python scripts/nlp/run_laya_preprocessing.py
```

Useful options are `--input`, `--output-dir`, `--article-id`, `--sample-size`,
`--show-chunks`, `--max-display-chars`, and `--tokenizer {auto,proxy,laya}`.
The script writes `laya_processed_articles.jsonl`, `laya_chunks.jsonl`, and
`laya_processing_report.json` under `data/processed/nlp/laya/`. It never runs
sentiment inference.

The complete local POC export was processed with 1,803 records, 1,803 valid
records, zero invalid records, zero duplicate IDs, and 2,513 chunks. With the
proxy tokenizer, the maximum chunk count was 760 and 134 chunks (5.33%) were
below the 100-token preferred size. These are proxy statistics, not Laya-token
statistics.

The current system interpreter cannot import the installed Laya runtime: the
only package copy is in the stale Python 3.11 virtual environment, whose
launcher targets a missing WindowsApps executable; its compiled NumPy also
cannot be loaded by Python 3.13. However, the exact cached model snapshot
contains the Laya tokenizer files. The demonstration loaded that tokenizer via
the supported `transformers` representation of the snapshot, without loading
model weights or substituting another tokenizer. The tokenizer identity was
`convaiinnovations/laya-multilingual`, snapshot
`d271d5625fc09acfb6e28398584275fdbec9134f`, with Transformers 5.14.1.

Full actual-tokenizer validation processed all 1,803 articles into 5,296
chunks. The average was 2.937 chunks/article and 573.31 tokens/chunk; the
minimum was 3 and maximum 760. No chunks exceeded 760 tokens and no article
failed reconstruction. The report records
`tokenizer_type=laya` and `token_counts_are_actual_laya_tokens=true`, while
also noting that the Laya runtime import itself remains unavailable.

If the original runtime is restored later, `--tokenizer laya` will prefer
`laya.load(...).tok`; otherwise it uses the exact cached tokenizer snapshot.

Short fragments are merged with the preceding fragment when the combined chunk
fits the configured maximum. With the actual tokenizer, 153 chunks (2.89%) were
below the 100-token preferred threshold; the value is not a hard minimum, so
remaining short chunks can be legitimate final or indivisible sentence
fragments.
