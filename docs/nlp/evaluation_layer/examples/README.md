# Examples (illustrative, hand-made)

These inputs are **invented for illustration**. They are not real model outputs and not human labels.
EX1 passes; EX2 is published at 16:00 Cairo but dated for the same session (look-ahead), so it is REJECTED;
EX3 has confidence 0.3, below the provisional 0.5 threshold, so it goes to REVIEW.

    python -m egx_mi.nlp.evaluation_layer.run --articles docs/nlp/evaluation_layer/examples/articles.jsonl \
        --extractions docs/nlp/evaluation_layer/examples/extractions.jsonl \
        --laya docs/nlp/evaluation_layer/examples/laya.jsonl \
        --aliases docs/nlp/evaluation_layer/examples/aliases.csv --out docs/nlp/evaluation_layer/examples/output

`output/` holds what that command produced (the Excel file is left out of git).
