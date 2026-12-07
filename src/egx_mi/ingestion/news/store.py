"""
Every scraper saves articles through this one function, so all sources land in the
same table in the same shape.

    from egx_mi.ingestion.news.store import save_articles

    save_articles("Amwal Al Ghad", "https://amwalalghad.com", [
        {"url": "...", "title": "...", "body": "...",
         "published_at": "2026-12-07T13:05:00+02:00"},     # ALWAYS include the timezone
    ])

Re-running a scraper is safe: an article whose URL is already stored is skipped.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime

from egx_mi.db import connect

REQUIRED = ("url", "title", "published_at")


def content_hash(title: str, body: str | None) -> str:
    """Same story published at two URLs -> same hash (whitespace-insensitive)."""
    text = re.sub(r"\s+", " ", f"{title} {body or ''}").strip()
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def validate(article: dict) -> dict:
    missing = [k for k in REQUIRED if not article.get(k)]
    if missing:
        raise ValueError(f"article missing {missing}: {article.get('url')}")
    ts = article["published_at"]
    if isinstance(ts, str):
        ts = datetime.fromisoformat(ts)
    if ts.tzinfo is None:
        raise ValueError(f"published_at has no timezone (needed for the 14:30 cut-off): {article['url']}")
    return {**article, "published_at": ts}


def save_articles(source_name: str, base_url: str, articles: list[dict]) -> int:
    """Insert articles; returns how many were new."""
    rows = [validate(a) for a in articles]
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO news_sources (name, base_url) VALUES (%s, %s)
               ON CONFLICT (name) DO UPDATE SET base_url = EXCLUDED.base_url
               RETURNING news_source_id""",
            (source_name, base_url),
        )
        source_id = cur.fetchone()[0]
        new = 0
        for a in rows:
            cur.execute(
                """INSERT INTO news_articles
                       (news_source_id, url, title, body, language, published_at, content_hash)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (url) DO NOTHING""",
                (source_id, a["url"], a["title"], a.get("body"), a.get("language", "ar"),
                 a["published_at"], content_hash(a["title"], a.get("body"))),
            )
            new += cur.rowcount
        conn.commit()
    return new
