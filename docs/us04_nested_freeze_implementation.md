# US-04 Nested Freeze and Lockbox Workflow

> **Historical implementation-stage record:** Status and statements below about an unapproved proposal or lockbox not yet executed describe this document's original proposal/implementation stage. They are not current freeze-status assertions. The file is retained to explain the mechanism; consult [QUANT_TRAINING_HANDOFF.md](./QUANT_TRAINING_HANDOFF.md) for current methodology guidance. No lockbox values are disclosed here.

## Status

The nested methodology proposal is generated at
`data/processed/ranking/lambdamart_artifacts/nested_validation/freeze_manifest.proposed.json`.
It is intentionally `approved: false`. The pre-existing
`data/processed/ranking/lambdamart_artifacts/freeze_manifest.json` is not
rewritten by development training or proposal generation.

No R5/R6 training or evaluation is performed by proposal generation.

## Frozen selection procedure

Each round is selected independently with LightGBM `LGBMRanker`, objective
`lambdarank`, 157 authoritative Alpha158EGX features, relevance grades 0–4,
and daily groups of 15 instruments. Each round has an independent Optuna TPE
study with 30 trials, `n_startup_trials=10`, a frozen per-round sampler seed,
and the versioned search space in `nested_validation.py`.

Three expanding chronological inner folds use 16 validation date groups each.
The six immediately preceding date groups are purged; training target exits
must be strictly before the validation start. Inner-fold early stopping uses
NDCG@3 with the configured patience. The objective is the arithmetic mean of
the three inner-validation NDCG@3 scores. Ties choose the lower trial number.
The chosen iteration count is the median of that winning trial's three fold
best iterations. A fresh model is refit on the full round training window at
that count.

The R5/R6 seeds are 4205 and 4206. R5 and R6 are selected from their own
training windows; only the selection procedure is common, not the resulting
hyperparameters or iteration counts. This is the explicit interpretation of
the walk-forward configuration's shared-procedure language while preserving
all split dates and boundaries.

## Decision integrity and approval

The `us04-nested-freeze-decision-v1` canonical decision binds:

- Model, feature set and feature-list hash, label and group settings.
- Current model configuration and walk-forward split configuration hashes.
- Hashes of `train_ranker.py`, `nested_validation.py`, the ranking metric
  implementation, and the split-generation implementation.
- The saved pre-experiment code snapshot hashes where the nested experiment
  recorded them. The original nested experiment plan did not snapshot the
  then-untracked `nested_validation.py`; its exact historical source hash is
  therefore unavailable. Saved per-round protocol digests, trial records,
  model files, and the current lockbox implementation hash remain bound, but
  the proposal does not claim a source hash for that historical file.
- Nested plan and summary hashes; each R1–R4 winning configuration, fold
  scores, fold best iterations, selected median, protocol hash, and hashes of
  the persisted study/model/prediction/metric artifacts.
- Search space, trial budget, TPE settings and round-specific seeds, fold and
  purge design, NDCG@3 objective, iteration policy, refit policy, and access
  ordering.

`validate_freeze()` reconstructs the decision from current files and saved
R1–R4 evidence, compares it with the manifest, checks the canonical digest,
and requires a reviewer-supplied `--approved-freeze-decision-sha256` equal to
the complete decision hash. The manifest's own digest is not a trusted
approval source. Approval still assumes the human reviewer supplies the hash
through a trusted channel and controls the manifest's explicit approved
status; this is not a digital signature.

## Lockbox access ordering

`run_lockbox()` validates approval before reading any lockbox segment. It then
loads only R5 training data, creates folds, runs its study, and refits; it
repeats those steps for R6. Only after both selected configurations and
full-window refits are persisted does it construct either test path and call
the generic loader. The generic loader independently checks approval and
requires the internal workflow token before `pandas.read_csv` can open a
recognized lockbox test path. Direct generic-loader access without that token
fails before the CSV read.

The token is an in-process safeguard, not an OS sandbox against arbitrary
Python code that deliberately bypasses the project loader or imports private
module state. Do not use raw `pandas.read_csv` on lockbox paths. The approved
workflow is the supported access path.

After a human approves a copy of the proposal, invoke the workflow with the
approved manifest path and trusted digest, for example:

```powershell
python -m egx_mi.models.train_ranker lockbox `
  --manifest data/processed/ranking/lambdamart_artifacts/nested_validation/freeze_manifest.approved.json `
  --approved-freeze-decision-sha256 <reviewer-supplied-decision-hash>
```

The command is documented only; it was not run during this implementation.

## Development evidence

The saved R1–R4 decisions remain independently configured. Their winning
iterations are R1=10, R2=6, R3=1, and R4=8. Proposal generation validates the
saved plan, each protocol digest, each winner's three fold records and
histories, the arithmetic mean objective, the median iteration, and required
persisted artifact hashes. It does not retrain.

Prior R1–R4 outer validation results were examined during earlier experiments.
Nested selection prevents these new decisions from using their corresponding
outer validation data, but does not restore full historical independence.
R5/R6 remain the untouched final lockbox.

## Commands and tests

Generate a new unapproved proposal from saved evidence (no model fit):

```powershell
python -m egx_mi.models.train_ranker nested-proposal
```

Proposal creation is exclusive and refuses to overwrite an existing proposal.
The lockbox command and all R5/R6 paths were not executed/read for this change.
