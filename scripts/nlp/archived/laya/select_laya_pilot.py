import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]

DEFAULT_INPUT = ROOT / "data/processed/nlp/laya/laya_chunks.jsonl"
OUTPUT_DIR = ROOT / "data/processed/nlp/laya/archived/validation"

SEED = 42

STRATA = {
    "1-2_chunks": (1, 2, 30),
    "3-4_chunks": (3, 4, 8),
    "5-9_chunks": (5, 9, 6),
    "10+_chunks": (10, float("inf"), 6),
}


def load_chunks(path):
    if not path.exists():
        raise FileNotFoundError(f"Input not found: {path}")

    rows = []

    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, 1):
            if not line.strip():
                continue

            row = json.loads(line)

            required = {"article_id", "chunk_index", "chunk_text"}
            if not required.issubset(row):
                raise ValueError(
                    f"Missing required fields at line {line_number}"
                )

            rows.append(row)

    return rows


def select_articles(chunks):
    grouped = defaultdict(list)

    for chunk in chunks:
        grouped[str(chunk["article_id"])].append(chunk)

    for article_id, article_chunks in grouped.items():
        indices = sorted(c["chunk_index"] for c in article_chunks)

        if indices != list(range(len(indices))):
            raise ValueError(
                f"Invalid chunk indices for article {article_id}: {indices}"
            )

    rng = random.Random(SEED)
    selected_ids = []
    strata_report = {}

    for name, (minimum, maximum, sample_count) in STRATA.items():
        eligible = sorted(
            article_id
            for article_id, article_chunks in grouped.items()
            if minimum <= len(article_chunks) <= maximum
        )

        if len(eligible) < sample_count:
            raise ValueError(
                f"Not enough articles in {name}: "
                f"needed {sample_count}, found {len(eligible)}"
            )

        selected = rng.sample(eligible, sample_count)
        selected_ids.extend(selected)

        strata_report[name] = {
            "available_articles": len(eligible),
            "selected_articles": len(selected),
            "selected_article_ids": sorted(selected),
        }

    rng.shuffle(selected_ids)

    selected_chunks = sum(
        len(grouped[article_id]) for article_id in selected_ids
    )

    report = {
        "sampling_method": "stratified_random_sampling",
        "random_seed": SEED,
        "total_articles_available": len(grouped),
        "total_chunks_available": len(chunks),
        "selected_articles": len(selected_ids),
        "selected_chunks": selected_chunks,
        "strata": strata_report,
    }

    return selected_ids, report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    args = parser.parse_args()

    chunks = load_chunks(args.input)
    selected_ids, report = select_articles(chunks)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    ids_path = OUTPUT_DIR / "pilot_50_article_ids.json"
    report_path = OUTPUT_DIR / "pilot_50_selection_report.json"

    if ids_path.exists() or report_path.exists():
        raise FileExistsError(
            "Pilot selection files already exist. "
            "Inspect or archive them before regenerating."
        )

    ids_path.write_text(
        json.dumps(
            {
                "random_seed": SEED,
                "article_count": len(selected_ids),
                "article_ids": selected_ids,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("PILOT SELECTION COMPLETE")
    print("=" * 45)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"\nArticle IDs: {ids_path}")
    print(f"Selection report: {report_path}")


if __name__ == "__main__":
    main()
