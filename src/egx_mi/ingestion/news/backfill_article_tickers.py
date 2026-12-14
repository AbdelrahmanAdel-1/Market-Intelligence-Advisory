"""Copy the original ZIP ticker values into news_articles.ticker."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Iterator

from egx_mi.db import connect
from egx_mi.ingestion.news.load_news_data import DEFAULT_ARCHIVE, ImportReport, read_snapshots


MAPPING_FIELDS = (
    "company_associations",
    "company_mappings_unified",
    "company_mappings_v4",
    "company_mappings",
)
TICKER_FIELDS = ("ticker", "reuters_ticker", "rics")


def ticker_values(record: dict[str, Any]) -> Iterator[str]:
    metadata = record.get("original_metadata")
    sources = [record]
    if isinstance(metadata, dict):
        sources.append(metadata)
    context = record.get("_snapshot_company")
    mappings = [
        item
        for source in sources
        for key in MAPPING_FIELDS
        if isinstance(source.get(key), list)
        for item in source[key]
        if isinstance(item, dict)
    ]
    if isinstance(context, dict):
        mappings.append(context)

    for source in [*sources, *mappings]:
        for field in TICKER_FIELDS:
            value = source.get(field)
            for ticker in value if isinstance(value, list) else [value]:
                if isinstance(ticker, str) and ticker.strip():
                    yield ticker


def collect_tickers(archive: Path) -> dict[str, list[str]]:
    report = ImportReport()
    by_url: dict[str, dict[str, None]] = {}
    for _, records in read_snapshots(archive, report):
        for record in records:
            if not isinstance(record, dict):
                continue
            url = record.get("url")
            if not isinstance(url, str) or not url.strip():
                continue
            tickers = by_url.setdefault(url.strip(), {})
            for value in ticker_values(record):
                tickers[value] = None
    if report.snapshot_errors:
        raise ValueError(f"Archive could not be read completely: {report.snapshot_errors}")
    return {url: list(tickers) for url, tickers in by_url.items()}


def company_records(value: Any) -> Iterator[tuple[str, set[str]]]:
    if isinstance(value, list):
        for item in value:
            yield from company_records(item)
    elif isinstance(value, dict):
        company_id = value.get("canonical_company_id") or value.get("company_id") or value.get("issuer_id")
        if isinstance(company_id, str) and company_id.strip():
            direct = set()
            for key in TICKER_FIELDS:
                raw = value.get(key)
                for ticker in raw if isinstance(raw, list) else [raw]:
                    if isinstance(ticker, str) and ticker.strip():
                        direct.add(ticker)
            yield company_id, direct
        for item in value.values():
            yield from company_records(item)


def infer_missing_tickers(
    archive: Path, direct_tickers: dict[str, list[str]],
) -> tuple[dict[str, list[str]], dict[str, int]]:
    report = ImportReport()
    evidence: dict[str, dict[str, set[str]]] = {
        url: {} for url, tickers in direct_tickers.items() if not tickers
    }
    for _, records in read_snapshots(archive, report):
        snapshot_tickers: dict[str, set[str]] = {}
        for company_id, tickers in company_records(records):
            snapshot_tickers.setdefault(company_id, set()).update(tickers)
        for record in records:
            if not isinstance(record, dict) or not isinstance(record.get("url"), str):
                continue
            url = record["url"].strip()
            if url not in evidence:
                continue
            for company_id, _ in company_records(record):
                seen = evidence[url].setdefault(company_id, set())
                seen.update(snapshot_tickers.get(company_id, set()))
    if report.snapshot_errors:
        raise ValueError(f"Archive could not be read completely: {report.snapshot_errors}")

    inferred: dict[str, list[str]] = {}
    complete = partial = unresolved = 0
    for url, companies in evidence.items():
        resolved = [next(iter(values)) for values in companies.values() if len(values) == 1]
        inferred[url] = list(dict.fromkeys(resolved))
        if not resolved:
            unresolved += 1
        elif len(resolved) == len(companies):
            complete += 1
        else:
            partial += 1
    return inferred, {
        "fully_mapped_articles": complete,
        "partially_mapped_articles": partial,
        "unresolved_articles": unresolved,
    }


def backfill(tickers_by_url: dict[str, list[str]], *, inferred: bool = False) -> dict[str, int]:
    from psycopg import sql

    column = sql.Identifier("inferred_ticker" if inferred else "ticker")
    eligible = sql.SQL("AND cardinality(a.ticker) = 0" if inferred else "")
    with connect() as conn, conn.cursor() as cursor:
        cursor.execute("""
            CREATE TEMP TABLE staged_news_article_tickers (
                url TEXT PRIMARY KEY,
                ticker TEXT[] NOT NULL
            ) ON COMMIT DROP
        """)
        with cursor.copy("COPY staged_news_article_tickers (url, ticker) FROM STDIN") as copy:
            for url, tickers in tickers_by_url.items():
                copy.write_row((url, tickers))

        cursor.execute("""
            SELECT count(*)
            FROM staged_news_article_tickers s
            JOIN public.news_articles a ON a.url = s.url
        """)
        matched = cursor.fetchone()[0]
        cursor.execute(sql.SQL("""
            UPDATE public.news_articles a
            SET {column} = s.ticker
            FROM staged_news_article_tickers s
            WHERE a.url = s.url AND a.{column} IS DISTINCT FROM s.ticker
            {eligible}
        """).format(column=column, eligible=eligible))
        return {
            "matched_articles": matched,
            "archive_urls_not_in_database": len(tickers_by_url) - matched,
            "updated_articles": cursor.rowcount,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--dry-run", action="store_true", help="Inspect the ZIP without connecting to PostgreSQL.")
    parser.add_argument("--infer-missing", action="store_true",
                        help="Fill inferred_ticker for articles with no original ZIP ticker.")
    args = parser.parse_args()
    tickers_by_url = collect_tickers(args.archive)
    report = {
        "archive_urls": len(tickers_by_url),
        "urls_with_tickers": sum(bool(values) for values in tickers_by_url.values()),
        "urls_with_multiple_tickers": sum(len(values) > 1 for values in tickers_by_url.values()),
    }
    if args.infer_missing:
        tickers_by_url, inferred_report = infer_missing_tickers(args.archive, tickers_by_url)
        report.update(inferred_report)
    if not args.dry_run:
        report.update(backfill(tickers_by_url, inferred=args.infer_missing))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
