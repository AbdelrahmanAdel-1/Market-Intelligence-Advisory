from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import re
import zipfile
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from egx_mi.config import ROOT
from egx_mi.db import connect

LOGGER = logging.getLogger(__name__)
DEFAULT_ARCHIVE = ROOT / "news_data.zip"

# Company associations outside the agreed project universe are excluded,
# but their news articles are still ingested.
EXCLUDED_COMPANY_IDS = {
    "EGXCO_EGS3C251C013",  # Ezz Steel
    "EKHO",                # Egyptian Kuwaiti Holding - USD listing
}

# Normalize the EGP-listed EKOHA identifier to the canonical VALMORA
# company record already used by stock_prices_daily (ticker VLMR).
COMPANY_ID_MAPPINGS = {
    "EKOHA": "EGXCO_EGS69082C013",
}


@dataclass
class ArticleRecord:
    source_name: str
    base_url: str | None
    url: str
    title: str
    body: str | None
    language: str
    published_at: datetime
    content_hash: str
    associations: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class SnapshotRecord:
    member: str
    snapshot_sha256: str
    position: int
    raw_record: Any
    article_url: str | None = None
    errors: list[str] = field(default_factory=list)


@dataclass
class ImportReport:
    snapshots_found: int = 0
    records_read: int = 0
    snapshot_errors: list[dict[str, str]] = field(default_factory=list)
    snapshot_counts: dict[str, dict[str, int]] = field(default_factory=dict)
    inserted_provenance: int = 0
    existing_provenance: int = 0
    valid_records: int = 0
    unique_articles: int = 0
    duplicate_urls: int = 0
    invalid_articles: list[dict[str, Any]] = field(default_factory=list)
    source_counts: dict[str, int] = field(default_factory=dict)
    associations_found: int = 0
    associations_without_company_id: int = 0
    associations_without_method: int = 0
    excluded_company_associations: int = 0
    mapped_company_associations: int = 0
    invalid_confidences: list[dict[str, Any]] = field(default_factory=list)
    unresolved_associations: list[dict[str, Any]] = field(default_factory=list)
    missing_snapshot_periods: list[dict[str, Any]] = field(default_factory=list)
    snapshot_period_mismatches: list[dict[str, Any]] = field(default_factory=list)
    cross_url_duplicate_content: list[dict[str, Any]] = field(default_factory=list)
    inserted_articles: int = 0
    existing_articles: int = 0
    inserted_associations: int = 0
    existing_associations: int = 0
    unresolved_company_ids: list[str] = field(default_factory=list)


def first_nonempty(*values: Any) -> Any:
    for value in values:
        if value is not None and value != "":
            return value
    return None


def normalize_source(record: dict[str, Any]) -> str | None:
    raw = first_nonempty(record.get("source"), record.get("_dataset_source"))
    if not isinstance(raw, str):
        return None
    source = raw.strip()
    aliases = {
        "al mal crawler sqlite export": "Al Mal",
        "almal": "Al Mal",
        "al-mal": "Al Mal",
        "al mal": "Al Mal",
        "amwal_al_ghad_ar": "Amwal Al Ghad",
        "amwalalghad": "Amwal Al Ghad",
        "amwal al ghad": "Amwal Al Ghad",
    }
    return aliases.get(source.lower(), source)


def extract_base_url(url: str) -> str | None:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else None


def calculate_content_hash(title: str, body: str | None) -> str:
    content = re.sub(r"\s+", " ", f"{title} {body or ''}").strip()
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def parse_timestamp(value: Any, assume_utc: bool = False) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            if not assume_utc:
                return None
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (ValueError, TypeError):
        return None


def normalize_timestamp(record: dict[str, Any]) -> datetime | None:
    metadata = record.get("original_metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    candidates = [
        (record.get("published_at"), False),
        (record.get("date"), False),
        (record.get("published_at_utc"), True),
        (metadata.get("published_at_utc"), True),
        (metadata.get("date_gmt"), True),
        (metadata.get("page_published_datetime"), False),
    ]
    for value, assume_utc in candidates:
        parsed = parse_timestamp(value, assume_utc)
        if parsed is not None:
            return parsed
    return None


def parse_period_date(value: Any) -> date | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def validate_association_period(
    association: dict[str, Any], published_at: datetime, url: str,
    report: ImportReport, company_id: str,
    snapshot_period_start: Any = None, snapshot_period_end: Any = None,
) -> None:
    # Association-level dates take precedence; otherwise use the enclosing
    # snapshot window when the archive stores period metadata at snapshot level.
    raw_start = first_nonempty(association.get("period_start"), snapshot_period_start)
    raw_end = first_nonempty(association.get("period_end"), snapshot_period_end)
    start = parse_period_date(raw_start)
    end = parse_period_date(raw_end)
    published_date = published_at.date()
    if start is None or end is None:
        report.missing_snapshot_periods.append({
            "url": url,
            "company_id": company_id,
            "period_start": raw_start,
            "period_end": raw_end,
        })
        return
    if start > end or not (start <= published_date <= end):
        report.snapshot_period_mismatches.append({
            "url": url,
            "company_id": company_id,
            "published_date_utc": published_date.isoformat(),
            "period_start": start.isoformat(),
            "period_end": end.isoformat(),
        })


def extract_associations(
    record: dict[str, Any], report: ImportReport, url: str, published_at: datetime
) -> list[dict[str, Any]]:
    raw_items: list[Any] = []
    for field_name in ("company_associations", "company_mappings", "company_mappings_unified"):
        values = record.get(field_name)
        if isinstance(values, list):
            raw_items.extend(values)

    metadata = record.get("original_metadata")
    if isinstance(metadata, dict) and isinstance(metadata.get("company_associations"), list):
        raw_items.extend(metadata["company_associations"])

    snapshot_company = record.get("_snapshot_company")
    if isinstance(snapshot_company, dict):
        raw_items.append(snapshot_company)

    associations: dict[str, dict[str, Any]] = {}
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        report.associations_found += 1
        company_id = first_nonempty(
            item.get("canonical_company_id"), item.get("company_id"), item.get("issuer_id")
        )
        if not company_id:
            report.associations_without_company_id += 1
            continue
        company_id = str(company_id).strip()
        if company_id in EXCLUDED_COMPANY_IDS:
            report.excluded_company_associations += 1
            continue

        mapped_company_id = COMPANY_ID_MAPPINGS.get(company_id, company_id)
        if mapped_company_id != company_id:
            report.mapped_company_associations += 1
        company_id = mapped_company_id

        method = first_nonempty(item.get("association_method"), item.get("match_tier"))
        if not isinstance(method, str) or not method.strip():
            method = None
            report.associations_without_method += 1
        else:
            method = method.strip()

        raw_confidence = item.get("confidence")
        confidence = None
        if raw_confidence is not None:
            try:
                candidate = float(raw_confidence)
                if math.isfinite(candidate) and 0 <= candidate <= 1:
                    confidence = candidate
                else:
                    raise ValueError("confidence must be between 0 and 1")
            except (TypeError, ValueError):
                report.invalid_confidences.append({
                    "url": url,
                    "company_id": company_id,
                    "value": raw_confidence,
                    "action": "stored as NULL",
                })

        validate_association_period(
            item, published_at, url, report, company_id,
            record.get("_snapshot_period_start"), record.get("_snapshot_period_end"),
        )
        current = associations.get(company_id)
        candidate = {
            "company_id": company_id,
            "match_method": method,  # NULL is valid and intentional.
            "confidence": confidence,
        }
        if current is None:
            associations[company_id] = candidate
        else:
            if current["match_method"] is None and method is not None:
                current["match_method"] = method
            if current["confidence"] is None and confidence is not None:
                current["confidence"] = confidence
    return list(associations.values())


def read_snapshots(
    archive_path: Path, report: ImportReport,
    provenance: dict[str, list[SnapshotRecord]] | None = None,
) -> list[tuple[str, list[Any]]]:
    if not archive_path.is_file():
        raise FileNotFoundError(f"Archive not found: {archive_path}")
    snapshots = []
    with zipfile.ZipFile(archive_path) as archive:
        json_files = [
            entry for entry in archive.infolist()
            if entry.filename.lower().endswith(".json") and not entry.is_dir()
        ]
        report.snapshots_found = len(json_files)
        if not json_files:
            raise ValueError("No JSON snapshots found.")
        if len({entry.filename for entry in json_files}) != len(json_files):
            raise ValueError("Archive contains duplicate snapshot paths.")
        for entry in sorted(json_files, key=lambda item: item.filename):
            filename = entry.filename
            try:
                payload = archive.read(entry)
                data = json.loads(payload.decode("utf-8-sig"))
                if isinstance(data, list):
                    records = data
                    originals = data
                elif isinstance(data, dict) and isinstance(data.get("companies"), list):
                    records = []
                    originals = []
                    for company in data["companies"]:
                        if not isinstance(company, dict):
                            continue
                        for article in company.get("articles", []) if isinstance(company.get("articles", []), list) else []:
                            originals.append(article)
                            if not isinstance(article, dict):
                                records.append(article)
                                continue
                            normalized = article.copy()
                            normalized["_snapshot_period_start"] = data.get("window_start")
                            normalized["_snapshot_period_end"] = data.get("window_end")
                            # Keep snapshot-window dates distinct from company membership dates.
                            # The former validate the source snapshot; the latter describe
                            # when the company belonged to the index.
                            normalized["_snapshot_company"] = {
                                "issuer_id": company.get("issuer_id"),
                                "company_id": company.get("issuer_id"),
                                "rics": company.get("rics", []),
                                "name_en": company.get("name_en"),
                                "name_ar": company.get("name_ar"),
                                "period_start": data.get("window_start"),
                                "period_end": data.get("window_end"),
                                "member_from": company.get("member_from"),
                                "member_to": company.get("member_to"),
                            }
                            records.append(normalized)
                else:
                    raise ValueError("Unsupported JSON structure.")
                snapshots.append((filename, records))
                if provenance is not None:
                    digest = hashlib.sha256(payload).hexdigest()
                    provenance[filename] = [
                        SnapshotRecord(filename, digest, index, raw)
                        for index, raw in enumerate(originals)
                    ]
            except (UnicodeDecodeError, ValueError, zipfile.BadZipFile) as exc:
                report.snapshot_errors.append({"snapshot": filename, "reason": str(exc)})
    return snapshots


def process_snapshots(
    archive_path: Path, provenance: dict[str, list[SnapshotRecord]] | None = None,
) -> tuple[ImportReport, dict[str, ArticleRecord]]:
    report = ImportReport()
    snapshots = read_snapshots(archive_path, report, provenance)
    articles: dict[str, ArticleRecord] = {}
    source_counts = Counter()

    for snapshot_name, records in snapshots:
        counts = {"read": len(records), "valid": 0, "rejected": 0}
        report.snapshot_counts[snapshot_name] = counts
        for index, raw in enumerate(records):
            original = provenance[snapshot_name][index] if provenance is not None else None
            report.records_read += 1
            if not isinstance(raw, dict):
                counts["rejected"] += 1
                if original is not None:
                    original.errors = ["not_a_json_object"]
                report.invalid_articles.append({
                    "snapshot": snapshot_name, "record": index, "reason": "not a JSON object"
                })
                continue
            url, title = raw.get("url"), raw.get("title")
            source, published_at = normalize_source(raw), normalize_timestamp(raw)
            errors = []
            if not isinstance(url, str) or not url.strip():
                errors.append("missing_url")
            if not isinstance(title, str) or not title.strip():
                errors.append("missing_title")
            if not source:
                errors.append("missing_source")
            if published_at is None:
                errors.append("missing_or_invalid_timestamp")
            if errors:
                counts["rejected"] += 1
                if original is not None:
                    original.errors = errors
                report.invalid_articles.append({
                    "snapshot": snapshot_name, "record": index, "reason": errors
                })
                continue

            body = first_nonempty(raw.get("body"), raw.get("text"), raw.get("summary"))
            if body is not None and not isinstance(body, str):
                body = str(body)
            clean_url = url.strip()
            counts["valid"] += 1
            if original is not None:
                original.article_url = clean_url
            associations = extract_associations(raw, report, clean_url, published_at)
            article = ArticleRecord(
                source_name=source,
                base_url=extract_base_url(clean_url),
                url=clean_url,
                title=title.strip(),
                body=body,
                language=str(raw.get("language") or "ar")[:2],
                published_at=published_at,
                content_hash=calculate_content_hash(title, body),
                associations=associations,
            )
            report.valid_records += 1
            source_counts[source] += 1

            if clean_url in articles:
                report.duplicate_urls += 1
                existing = articles[clean_url]
                by_company = {a["company_id"]: a for a in existing.associations}
                for association in associations:
                    prior = by_company.get(association["company_id"])
                    if prior is None:
                        existing.associations.append(association)
                        by_company[association["company_id"]] = association
                    else:
                        if prior["match_method"] is None and association["match_method"] is not None:
                            prior["match_method"] = association["match_method"]
                        if prior["confidence"] is None and association["confidence"] is not None:
                            prior["confidence"] = association["confidence"]
            else:
                articles[clean_url] = article

    report.unique_articles = len(articles)
    report.source_counts = dict(source_counts)

    hashes: dict[str, list[str]] = defaultdict(list)
    for article in articles.values():
        hashes[article.content_hash].append(article.url)
    report.cross_url_duplicate_content = [
        {"content_hash": digest, "urls": sorted(urls), "url_count": len(urls)}
        for digest, urls in hashes.items() if len(urls) > 1
    ]
    return report, articles


def validate_company_ids(articles: dict[str, ArticleRecord], report: ImportReport) -> set[str]:
    supplied = sorted({
        a["company_id"] for article in articles.values() for a in article.associations
    })
    if not supplied:
        return set()
    with connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT company_id FROM companies WHERE company_id = ANY(%s)", (supplied,))
            existing = {str(row[0]) for row in cursor.fetchall()}
    unresolved = sorted(set(supplied) - existing)
    report.unresolved_company_ids = unresolved
    for article in articles.values():
        for association in article.associations:
            if association["company_id"] not in existing:
                report.unresolved_associations.append({
                    "url": article.url, **association, "reason": "company_id not found"
                })
    return existing


def insert_articles(
    articles: dict[str, ArticleRecord], report: ImportReport,
    provenance: dict[str, list[SnapshotRecord]] | None = None,
) -> None:
    with connect() as conn:
        with conn.cursor() as cursor:
            supplied = sorted({
                a["company_id"] for article in articles.values() for a in article.associations
            })
            existing_ids = set()
            if supplied:
                cursor.execute("SELECT company_id FROM companies WHERE company_id = ANY(%s)", (supplied,))
                existing_ids = {str(row[0]) for row in cursor.fetchall()}
            report.unresolved_company_ids = sorted(set(supplied) - existing_ids)
            for article in articles.values():
                for association in article.associations:
                    if association["company_id"] not in existing_ids:
                        report.unresolved_associations.append({
                            "url": article.url, **association, "reason": "company_id not found; association not inserted"
                        })

            source_ids = {}
            for article in articles.values():
                if article.source_name not in source_ids:
                    cursor.execute(
                        """
                        INSERT INTO news_sources (name, base_url)
                        VALUES (%s, %s)
                        ON CONFLICT (name) DO UPDATE
                        SET base_url = COALESCE(news_sources.base_url, EXCLUDED.base_url)
                        RETURNING news_source_id
                        """,
                        (article.source_name, article.base_url),
                    )
                    source_ids[article.source_name] = cursor.fetchone()[0]

            for article in articles.values():
                cursor.execute(
                    """
                    INSERT INTO news_articles (
                        news_source_id, url, title, body, language,
                        published_at, content_hash
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (url) DO NOTHING
                    RETURNING article_id
                    """,
                    (
                        source_ids[article.source_name], article.url, article.title,
                        article.body, article.language, article.published_at,
                        article.content_hash,
                    ),
                )
                result = cursor.fetchone()
                if result:
                    article_id = result[0]
                    report.inserted_articles += 1
                else:
                    cursor.execute("SELECT article_id FROM news_articles WHERE url = %s", (article.url,))
                    existing = cursor.fetchone()
                    if existing is None:
                        raise RuntimeError(f"Could not retrieve article after URL conflict: {article.url}")
                    article_id = existing[0]
                    report.existing_articles += 1
                for association in article.associations:
                    company_id = association["company_id"]
                    if company_id not in existing_ids:
                        continue
                    cursor.execute(
                        """
                        INSERT INTO article_companies (
                            article_id, company_id, match_method, confidence
                        )
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (article_id, company_id) DO NOTHING
                        """,
                        (article_id, company_id, association["match_method"], association["confidence"]),
                    )
                    if cursor.rowcount:
                        report.inserted_associations += 1
                    else:
                        report.existing_associations += 1

            if provenance is not None:
                write_provenance(cursor, provenance, report)


def write_provenance(cursor, provenance: dict[str, list[SnapshotRecord]], report: ImportReport) -> None:
    from psycopg.types.json import Json

    expected = sum(len(records) for records in provenance.values())
    if not expected:
        return

    cursor.execute("""
        CREATE TEMP TABLE staged_news_provenance (
            snapshot_path TEXT, snapshot_sha256 TEXT, record_position INT,
            article_url TEXT, archive_record_id JSON, original_article_id JSON,
            raw_record JSON, rejection_reasons TEXT[]
        ) ON COMMIT DROP
    """)
    LOGGER.info("Copying %d snapshot records to PostgreSQL", expected)
    copied = 0
    with cursor.copy("""
        COPY staged_news_provenance (
            snapshot_path, snapshot_sha256, record_position, article_url,
            archive_record_id, original_article_id, raw_record, rejection_reasons
        ) FROM STDIN
    """) as copy:
        for records in provenance.values():
            for record in records:
                raw = record.raw_record
                fields = raw if isinstance(raw, dict) else {}
                archive_id = fields.get("id")
                original_id = fields.get("original_id")
                copy.write_row((
                    record.member, record.snapshot_sha256, record.position, record.article_url,
                    Json(archive_id) if archive_id is not None else None,
                    Json(original_id) if original_id is not None else None,
                    Json(raw), record.errors,
                ))
                copied += 1
                if copied % 5000 == 0 or copied == expected:
                    LOGGER.info("Sent %d/%d snapshot records", copied, expected)

    cursor.execute("""
        SELECT s.snapshot_path, s.record_position
        FROM staged_news_provenance s
        WHERE s.article_url IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM public.news_articles a WHERE a.url = s.article_url
          )
        LIMIT 1
    """)
    missing = cursor.fetchone()
    if missing is not None:
        raise ValueError(f"No existing article for snapshot {missing[0]} record {missing[1]}. Run the full import first.")

    LOGGER.info("Linking snapshot records to existing articles")
    cursor.execute("""
        INSERT INTO public.news_article_provenance (
            snapshot_path, snapshot_sha256, record_position, article_id,
            archive_record_id, original_article_id, raw_record, rejection_reasons
        )
        SELECT s.snapshot_path, s.snapshot_sha256, s.record_position, a.article_id,
               s.archive_record_id, s.original_article_id, s.raw_record, s.rejection_reasons
        FROM staged_news_provenance s
        LEFT JOIN public.news_articles a ON a.url = s.article_url
        ON CONFLICT (snapshot_path, snapshot_sha256, record_position) DO NOTHING
    """)
    report.inserted_provenance = cursor.rowcount
    report.existing_provenance = expected - cursor.rowcount


def main() -> None:
    parser = argparse.ArgumentParser(description="Import historical EGX financial news.")
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE,
                        help="Path to the historical news ZIP archive.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Validate and profile without writing to PostgreSQL.")
    parser.add_argument("--provenance-only", action="store_true",
                        help="Backfill provenance without inserting articles or company links.")
    args = parser.parse_args()
    if args.dry_run and args.provenance_only:
        parser.error("--dry-run and --provenance-only cannot be combined.")

    provenance: dict[str, list[SnapshotRecord]] = {}
    report, articles = process_snapshots(args.archive, provenance)
    if args.dry_run:
        validate_company_ids(articles, report)
    elif args.provenance_only:
        LOGGER.info("Parsed %d records from %d snapshots", report.records_read, report.snapshots_found)
        with connect() as conn, conn.cursor() as cursor:
            write_provenance(cursor, provenance, report)
        LOGGER.info("Committed %d new provenance rows", report.inserted_provenance)
    else:
        insert_articles(articles, report, provenance)

    output_dir = ROOT / "data" / "manifests"
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / (
        "news_ingestion_dry_run.json" if args.dry_run else "news_ingestion_report.json"
    )
    report_path.write_text(
        json.dumps(asdict(report), ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    print(json.dumps(asdict(report), ensure_ascii=False, indent=2, default=str))
    if args.dry_run:
        print("\nDRY RUN: No database writes were performed.")
    if report.snapshot_errors:
        raise SystemExit(1)
    print(f"\nReport saved to: {report_path}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        main()
    except Exception:
        LOGGER.exception("News ingestion failed.")
        raise SystemExit(1)
