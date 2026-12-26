# Validation and experiments

The validation sample contains 100 articles selected by stratified aggregation
behavior and article length. It is diagnostic, not a random representative
sample. Its reference labels were produced by assistant assessment rather than
independent human annotation. Therefore the reported results are agreement with
assistant-generated reference assessments, not independently verified model
accuracy.

## Aggregation comparison

| Method | Agreement | Macro-F1 |
|---|---:|---:|
| Equal-weighted mean | 44% | 0.4026 |
| Token-count-weighted mean | 47% | 0.4263 |
| Majority vote | 32% | 0.3189 |

Token-count weighting is the provisional production selection because it was the
best tested alternative, not because the sample establishes objective sentiment
accuracy.

## Rejected experiments

The preserved experiment archive contains results for Financial Prompt V2,
Financial Passage V1, hybrid aggregation, neutral-class calibration, and
`predict_long()`. The production pipeline does not use any of these changes.

`predict_long()` achieved 42% agreement and 0.3776 Macro-F1, compared with 47%
and 0.4263 for token-weighted chunk aggregation, so it remains rejected.

Known limitations include assistant-generated labels, non-representative sample
selection, provisional model evaluation, and the absence of independent human
annotation. No additional prompt changes or probability calibration are part of
the final pipeline.
