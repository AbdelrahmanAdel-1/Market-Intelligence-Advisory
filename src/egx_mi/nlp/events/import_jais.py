"""Import the real JAIS event output into the LLM contract (``llm_schema``), keyed on database article ids.

The file arrives as delivered by the LLM team (data/raw/llm_events/JAIS_ALL_articles.json): one record per POC
article, numbered the way the Evaluation Layer run numbers them. Three things are normalised, and counted in
the report, so nothing changes silently:

* Article ids: the run's ids differ from the database's (none overlap). They are joined on URL through the
  run's article_decisions_by_url.csv, then to direct_poc_article_news.url. Every article must match exactly once.
* Intensity sign: JAIS writes intensity unsigned (the run manifest says ``intensity_convention: unsigned``), but a
  few negatives arrive signed. The contract is signed, so the sign is taken from the polarity: negative -> -|x|.
* Events naming no company are dropped: they cannot be placed on any company's timeline.

Run: python -m egx_mi.nlp.events.import_jais [--input PATH] [--output PATH]
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from egx_mi.config import ROOT
from egx_mi.nlp.events.llm_schema import validate_record

INPUT = ROOT / "data" / "raw" / "llm_events" / "JAIS_ALL_articles.json"
OUTPUT = ROOT / "data" / "interim" / "llm_events" / "jais_v1.jsonl"
URL_MAP = ROOT / "data" / "processed" / "nlp" / "evaluation_layer" / "poc_jais_v1.9" / "article_decisions_by_url.csv"
MODEL_NAME = "JAIS-3 7B"


def run_to_db_ids(url_map: Path, db_ids_by_url: dict[str, str]) -> dict[str, str]:
    """The LLM team's article ids -> database ids, joined on URL. Refuses anything but a one-to-one match."""
    with url_map.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    missing = [r["url"] for r in rows if r["url"] not in db_ids_by_url]
    if missing or len(rows) != len(db_ids_by_url) or len({r["url"] for r in rows}) != len(rows):
        raise ValueError(f"The JAIS articles do not match the database one to one by URL "
                         f"({len(rows)} rows, {len(db_ids_by_url)} articles, {len(missing)} URLs not found).")
    return {r["run_article_id"]: db_ids_by_url[r["url"]] for r in rows}


def normalise(raw: list[dict], ids: dict[str, str], source: str) -> tuple[list[dict], Counter]:
    """Contract records plus a count of every change made."""
    report: Counter = Counter(articles=len(raw))
    seen = [str(r["article_id"]) for r in raw]
    if len(set(seen)) != len(seen):
        raise ValueError("The JAIS file has the same article more than once.")
    unknown = set(seen) - set(ids)
    if unknown or len(seen) != len(ids):
        raise ValueError(f"{len(unknown)} JAIS articles have no URL match; {len(ids) - len(set(seen) & set(ids))} "
                         f"database articles have no JAIS record.")
    out = []
    for record in raw:
        events = []
        for event in record["events"]:
            companies = event.get("affected_companies") or []
            if not companies:
                report["events_without_company_dropped"] += 1
                continue
            fixed = []
            for company in companies:
                intensity = float(company["sentiment_intensity"])
                if company["sentiment_polarity"] == "negative" and intensity > 0:
                    report["negative_intensity_signed"] += 1
                    intensity = -intensity
                fixed.append({**company, "sentiment_intensity": intensity})
            events.append({**event, "affected_companies": fixed})
        report["events"] += len(events)
        report["event_company_records"] += sum(len(e["affected_companies"]) for e in events)
        report["articles_with_events"] += bool(events)
        out.append({"article_id": ids[str(record["article_id"])], "news_type": record["news_type"],
                    "events": events, "confidence": record["confidence"], "model_name": MODEL_NAME,
                    "provenance": {"kind": "real", "source": source,
                                   "source_article_id": str(record["article_id"])}})
    problems = {r["article_id"]: p for r in out if (p := validate_record(r))}
    if problems:
        first = next(iter(problems.items()))
        raise ValueError(f"{len(problems)} records still break the contract after normalising, e.g. {first}")
    return out, report


def main() -> None:
    from egx_mi.db import read_sql

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, default=INPUT)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--url-map", type=Path, default=URL_MAP)
    args = parser.parse_args()
    db = read_sql("SELECT article_id, url FROM direct_poc_article_news")
    ids = run_to_db_ids(args.url_map, dict(zip(db["url"], db["article_id"].astype(str), strict=True)))
    raw = json.loads(args.input.read_text(encoding="utf-8"))
    records, report = normalise(raw, ids, args.input.name)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    print(f"Wrote {len(records)} records to {args.output}: " + ", ".join(f"{k} {v}" for k, v in sorted(report.items())))


if __name__ == "__main__":
    main()
