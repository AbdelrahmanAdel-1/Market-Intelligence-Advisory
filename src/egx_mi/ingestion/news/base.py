"""
Shared base for all news scrapers. A new source only implements two methods:
list_article_urls() and parse_article(). Rate limiting, raw-HTML caching, resuming
and saving to PostgreSQL are handled here.

    python -m egx_mi.ingestion.news.amwal_alghad --since 2024-01-01
"""
from __future__ import annotations

import argparse
import hashlib
import time
from abc import ABC, abstractmethod
from datetime import date, datetime
from pathlib import Path

from egx_mi.config import path
from egx_mi.ingestion.news.store import save_articles


class BaseScraper(ABC):
    name: str = ""            # e.g. "Amwal Al Ghad"   (must match news_sources.name)
    base_url: str = ""
    delay_seconds: float = 2.0  # be polite: pause between requests

    def __init__(self):
        self.raw_dir = path("raw_news") / self.name.lower().replace(" ", "_")
        self.raw_dir.mkdir(parents=True, exist_ok=True)

    # ---- implement these two in each source -------------------------------
    @abstractmethod
    def list_article_urls(self, since: date) -> list[str]:
        """Return URLs of articles published on/after `since` (e.g. by walking listing pages)."""

    @abstractmethod
    def parse_article(self, url: str, html: str) -> dict | None:
        """Return {'url','title','body','published_at' (tz-aware datetime)} or None to skip."""

    # ---- shared helpers ----------------------------------------------------
    def fetch(self, url: str) -> str:
        """Download a page once; later runs read it from data/raw/news/<source>/."""
        cache = self.raw_dir / (hashlib.md5(url.encode()).hexdigest() + ".html")
        if cache.exists():
            return cache.read_text(encoding="utf-8")
        import requests
        resp = requests.get(url, timeout=30, headers={"User-Agent": "GP-research-bot (Ain Shams University)"})
        resp.raise_for_status()
        cache.write_text(resp.text, encoding="utf-8")
        time.sleep(self.delay_seconds)
        return resp.text

    def run(self, since: date, batch_size: int = 50) -> int:
        urls = self.list_article_urls(since)
        print(f"[{self.name}] {len(urls)} candidate URLs since {since}")
        batch, saved = [], 0
        for url in urls:
            try:
                art = self.parse_article(url, self.fetch(url))
            except Exception as e:                     # one bad page must not stop the run
                print(f"  ! {url}: {e}")
                continue
            if art:
                batch.append(art)
            if len(batch) >= batch_size:
                saved += save_articles(self.name, self.base_url, batch)
                batch = []
        if batch:
            saved += save_articles(self.name, self.base_url, batch)
        print(f"[{self.name}] saved {saved} new articles")
        return saved

    @classmethod
    def cli(cls):
        ap = argparse.ArgumentParser(description=f"Scrape {cls.name}")
        ap.add_argument("--since", type=lambda s: datetime.strptime(s, "%Y-%m-%d").date(), required=True)
        args = ap.parse_args()
        cls().run(args.since)
