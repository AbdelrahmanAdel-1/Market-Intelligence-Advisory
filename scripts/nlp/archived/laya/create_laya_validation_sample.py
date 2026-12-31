import json
import random
from pathlib import Path
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / "data/processed/nlp/laya/archived/validation"
SEED = 42

FILES = {
    "articles": BASE / "laya_processed_articles.jsonl",
    "chunks": BASE / "laya_chunks.jsonl",
    "predictions": BASE / "chunk_predictions.jsonl",
    "comparison": BASE / "aggregation_comparison.jsonl",
}

OUTPUT = BASE / "validation_sample_100.jsonl"

QUOTAS = {
    "unanimous": {"long": 10, "short": 25},
    "majority_only_disagreement": {"long": 10, "short": 15},
    "mean_methods_disagree": {"long": 13, "short": 27},
}


def load_jsonl(path):
    with path.open("r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def get_label(record, method):
    return record["aggregation_results"][method]["predicted_sentiment"]


articles = load_jsonl(FILES["articles"])
chunks = load_jsonl(FILES["chunks"])
predictions = load_jsonl(FILES["predictions"])
comparisons = load_jsonl(FILES["comparison"])

articles_by_id = {a["article_id"]: a for a in articles}
comparison_by_id = {a["article_id"]: a for a in comparisons}

chunks_by_id = defaultdict(list)
predictions_by_id = defaultdict(list)

for c in chunks:
    chunks_by_id[c["article_id"]].append(c)

for p in predictions:
    predictions_by_id[p["article_id"]].append(p)

if set(articles_by_id) != set(comparison_by_id):
    raise ValueError("Article/comparison ID mismatch.")

if set(chunks_by_id) != set(predictions_by_id):
    raise ValueError("Chunk/prediction article mismatch.")

groups = defaultdict(lambda: {"long": [], "short": []})

for article_id, comparison in comparison_by_id.items():
    equal = get_label(comparison, "equal_weighted_mean")
    weighted = get_label(comparison, "token_count_weighted_mean")
    majority = get_label(comparison, "majority_vote")

    if equal == weighted == majority:
        category = "unanimous"
    elif equal == weighted:
        category = "majority_only_disagreement"
    else:
        category = "mean_methods_disagree"

    chunk_count = len(chunks_by_id[article_id])
    length = "long" if chunk_count >= 9 else "short"

    groups[category][length].append(article_id)

rng = random.Random(SEED)
selected_ids = []

print("Sampling availability:")

for category, quotas in QUOTAS.items():
    for length, quota in quotas.items():
        candidates = groups[category][length].copy()
        rng.shuffle(candidates)

        if len(candidates) < quota:
            raise ValueError(
                f"Insufficient {length} articles for {category}: "
                f"{len(candidates)} available, {quota} required."
            )

        selected = candidates[:quota]
        selected_ids.extend(selected)

        print(
            f"{category:35} {length:6} "
            f"selected={len(selected):2}/{quota}"
        )

if len(selected_ids) != 100 or len(set(selected_ids)) != 100:
    raise ValueError("Sample size or uniqueness validation failed.")

output_records = []

for article_id in selected_ids:
    article = articles_by_id[article_id]
    comparison = comparison_by_id[article_id]

    article_chunks = sorted(
        chunks_by_id[article_id],
        key=lambda x: x["chunk_index"]
    )

    article_predictions = sorted(
        predictions_by_id[article_id],
        key=lambda x: x["chunk_index"]
    )

    chunk_indices = [c["chunk_index"] for c in article_chunks]
    prediction_indices = [p["chunk_index"] for p in article_predictions]

    if chunk_indices != prediction_indices:
        raise ValueError(f"Chunk alignment error: {article_id}")

    article_text = article.get("article_text")

    if not article_text:
        title = article.get("clean_title", "")
        body = article.get("clean_body", "")
        article_text = "\n\n".join(
            x for x in [title, body] if x
        )

    equal = get_label(comparison, "equal_weighted_mean")
    weighted = get_label(comparison, "token_count_weighted_mean")
    majority = get_label(comparison, "majority_vote")

    if equal == weighted == majority:
        category = "unanimous"
    elif equal == weighted:
        category = "majority_only_disagreement"
    else:
        category = "mean_methods_disagree"

    chunk_records = []

    for chunk, prediction in zip(article_chunks, article_predictions):
        chunk_records.append({
            "chunk_index": chunk["chunk_index"],
            "token_count": chunk["token_count"],
            "chunk_text": chunk.get(
                "chunk_text",
                chunk.get("text", "")
            ),
            "sentiment_positive_probability":
                prediction["sentiment_positive_probability"],
            "sentiment_negative_probability":
                prediction["sentiment_negative_probability"],
            "sentiment_neutral_probability":
                prediction["sentiment_neutral_probability"],
            "predicted_sentiment": prediction["predicted_sentiment"],
        })

    output_records.append({
        "article_id": article_id,
        "validation_category": category,
        "chunk_count": len(article_chunks),
        "article_text": article_text,
        "metadata": {
            "company_ids": article.get("company_ids"),
            "source": article.get("source"),
            "published_at": article.get("published_at"),
            "effective_trade_date": article.get("effective_trade_date"),
        },
        "aggregation_results": comparison["aggregation_results"],
        "chunks": chunk_records,
        "independent_assessment": {
            "sentiment": None,
            "reasoning": None,
        },
    })

with OUTPUT.open("w", encoding="utf-8") as f:
    for record in output_records:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

print("\n" + "=" * 60)
print("FINAL SAMPLE VALIDATION")
print("=" * 60)

for category in QUOTAS:
    selected = [
        r for r in output_records
        if r["validation_category"] == category
    ]

    long_count = sum(r["chunk_count"] >= 9 for r in selected)

    print(
        f"{category}: {len(selected)} articles | "
        f"Long: {long_count} | Short: {len(selected)-long_count}"
    )

print(f"\nTotal: {len(output_records)}")
print(f"Unique IDs: {len(set(selected_ids))}")
print(f"Saved: {OUTPUT}")
print("Validation: PASS")
