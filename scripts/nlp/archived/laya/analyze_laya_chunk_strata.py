import json
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
BASE_DIR = ROOT / "data/processed/nlp/laya"

COMPARISON_FILE = BASE_DIR / "aggregation_comparison.jsonl"
CHUNKS_FILE = BASE_DIR / "laya_chunks.jsonl"
PREDICTIONS_FILE = BASE_DIR / "chunk_predictions.jsonl"

GROUPS = {
    "1-2 chunks": (1, 2),
    "3-4 chunks": (3, 4),
    "5-8 chunks": (5, 8),
    "9+ chunks": (9, float("inf")),
}


def load_jsonl(path):
    with path.open("r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def get_label(record, method):
    return record["aggregation_results"][method]["predicted_sentiment"]


def get_probability_margin(prediction):
    probabilities = [
        prediction["sentiment_positive_probability"],
        prediction["sentiment_negative_probability"],
        prediction["sentiment_neutral_probability"],
    ]

    values = sorted(probabilities, reverse=True)

    return values[0] - values[1]


# --------------------------------------------------
# Load data
# --------------------------------------------------

print("Loading aggregation data...")

articles = load_jsonl(COMPARISON_FILE)
chunks = load_jsonl(CHUNKS_FILE)
predictions = load_jsonl(PREDICTIONS_FILE)

print(f"Articles: {len(articles):,}")
print(f"Chunks: {len(chunks):,}")
print(f"Predictions: {len(predictions):,}")


# --------------------------------------------------
# Group chunks and predictions by article
# --------------------------------------------------

chunks_by_article = defaultdict(list)
predictions_by_article = defaultdict(list)

for chunk in chunks:
    chunks_by_article[chunk["article_id"]].append(chunk)

for prediction in predictions:
    predictions_by_article[prediction["article_id"]].append(prediction)


# --------------------------------------------------
# Validate matching chunk/prediction counts
# --------------------------------------------------

mismatches = []

for article_id, article_chunks in chunks_by_article.items():
    article_predictions = predictions_by_article.get(article_id, [])

    if len(article_chunks) != len(article_predictions):
        mismatches.append({
            "article_id": article_id,
            "chunks": len(article_chunks),
            "predictions": len(article_predictions),
        })

if mismatches:
    raise ValueError(
        f"Chunk/prediction count mismatches: {mismatches[:10]}"
    )

if len(chunks_by_article) != len(predictions_by_article):
    raise ValueError("Chunk and prediction article sets do not match.")

print("Chunk/prediction count validation: PASS")


# --------------------------------------------------
# Build article-level statistics
# --------------------------------------------------

article_statistics = {}

for article_id, article_chunks in chunks_by_article.items():

    article_predictions = predictions_by_article[article_id]

    # Sort predictions by chunk index for consistency.
    article_predictions.sort(key=lambda p: p["chunk_index"])

    margins = [
        get_probability_margin(p)
        for p in article_predictions
    ]

    token_counts = [
        chunk["token_count"]
        for chunk in article_chunks
    ]

    short_chunks = sum(t < 100 for t in token_counts)

    article_statistics[article_id] = {
        "chunk_count": len(article_chunks),
        "average_tokens": statistics.mean(token_counts),
        "average_margin": statistics.mean(margins),
        "short_chunks": short_chunks,
        "has_short_chunks": short_chunks > 0,
    }


# --------------------------------------------------
# Join aggregation methods with chunk statistics
# --------------------------------------------------

records = []

for article in articles:

    article_id = article["article_id"]

    stats = article_statistics.get(article_id)

    if stats is None:
        continue

    equal_label = get_label(article, "equal_weighted_mean")
    weighted_label = get_label(article, "token_count_weighted_mean")
    majority_label = get_label(article, "majority_vote")

    labels = [equal_label, weighted_label, majority_label]

    equal_weighted_agree = equal_label == weighted_label

    majority_only_differs = (
        equal_weighted_agree
        and majority_label != equal_label
    )

    records.append({
        "article_id": article_id,
        **stats,
        "disagreement": len(set(labels)) > 1,
        "majority_only_differs": majority_only_differs,
        "equal_label": equal_label,
        "weighted_label": weighted_label,
        "majority_label": majority_label,
    })


if len(records) != len(articles):
    raise ValueError(
        f"Only matched {len(records)} of {len(articles)} articles."
    )


# --------------------------------------------------
# Analyze chunk-count groups
# --------------------------------------------------

print("\n" + "=" * 75)
print("CHUNK-COUNT STRATIFICATION ANALYSIS")
print("=" * 75)

report = {
    "total_articles": len(records),
    "groups": {},
}

for group_name, (minimum, maximum) in GROUPS.items():

    group = [
        r for r in records
        if minimum <= r["chunk_count"] <= maximum
    ]

    if not group:
        continue

    total = len(group)

    disagreements = sum(r["disagreement"] for r in group)
    majority_only = sum(r["majority_only_differs"] for r in group)
    short_articles = sum(r["has_short_chunks"] for r in group)

    margins = [r["average_margin"] for r in group]

    average_tokens = statistics.mean(
        r["average_tokens"] for r in group
    )

    disagreement_rate = disagreements / total
    majority_only_rate = majority_only / total
    short_article_rate = short_articles / total

    group_report = {
        "article_count": total,
        "disagreement_count": disagreements,
        "disagreement_rate": disagreement_rate,
        "majority_only_disagreement_count": majority_only,
        "majority_only_disagreement_rate": majority_only_rate,
        "average_chunk_count": statistics.mean(
            r["chunk_count"] for r in group
        ),
        "median_chunk_count": statistics.median(
            r["chunk_count"] for r in group
        ),
        "average_tokens_per_chunk": average_tokens,
        "average_probability_margin": statistics.mean(margins),
        "articles_with_short_chunks": short_articles,
        "short_chunk_article_rate": short_article_rate,
    }

    report["groups"][group_name] = group_report

    print(f"\n{group_name}")
    print("-" * 50)
    print(f"Articles: {total:,}")
    print(f"Disagreements: {disagreements:,} ({disagreement_rate:.2%})")
    print(f"All methods agree: {total - disagreements:,} ({1-disagreement_rate:.2%})")
    print(f"Majority-only disagreements: {majority_only:,} ({majority_only_rate:.2%})")
    print(f"Average chunk count: {group_report['average_chunk_count']:.2f}")
    print(f"Median chunk count: {group_report['median_chunk_count']:.1f}")
    print(f"Average tokens per chunk: {average_tokens:.2f}")
    print(f"Average probability margin: {statistics.mean(margins):.4f}")
    print(f"Articles with short chunks: {short_articles:,} ({short_article_rate:.2%})")


# --------------------------------------------------
# Overall summary
# --------------------------------------------------

total = len(records)

print("\n" + "=" * 75)
print("OVERALL SUMMARY")
print("=" * 75)

print(f"Total analyzed articles: {total:,}")
print(
    f"Overall disagreement rate: "
    f"{sum(r['disagreement'] for r in records) / total:.2%}"
)
print(
    f"Majority-only disagreement rate: "
    f"{sum(r['majority_only_differs'] for r in records) / total:.2%}"
)


# --------------------------------------------------
# Save report
# --------------------------------------------------

output = BASE_DIR / "archived" / "historical_reports" / "chunk_count_stratification_analysis.json"

with output.open("w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=2)

print(f"\nDetailed report saved to: {output}")
