"""
Scraper for Al Mal.   Owner: <team member>

    python -m egx_mi.ingestion.news.almal --since 2021-08-01

TODO
- Check robots.txt and the site's terms before scraping.
- Confirm the base URL below, then find how to list articles by date
  (category pages, archive pages, sitemap.xml, or an internal API the site calls).
- Find where title, body and publish time live in the HTML.
- Publish times on the site are Cairo local time: attach ZoneInfo("Africa/Cairo").
"""
from __future__ import annotations

from datetime import date
from zoneinfo import ZoneInfo

from egx_mi.ingestion.news.base import BaseScraper

CAIRO = ZoneInfo("Africa/Cairo")


class AlMalScraper(BaseScraper):
    name = "Al Mal"
    base_url = "https://almalnews.com"   # TODO: confirm

    def list_article_urls(self, since: date) -> list[str]:
        raise NotImplementedError("walk the listing pages / sitemap and return article URLs")

    def parse_article(self, url: str, html: str) -> dict | None:
        # from bs4 import BeautifulSoup
        # soup = BeautifulSoup(html, "html.parser")
        # return {"url": url, "title": ..., "body": ...,
        #         "published_at": datetime(..., tzinfo=CAIRO)}
        raise NotImplementedError


if __name__ == "__main__":
    AlMalScraper.cli()
