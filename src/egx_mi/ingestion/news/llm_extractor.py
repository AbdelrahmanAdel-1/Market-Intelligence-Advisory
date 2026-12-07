"""
Optional fallback when normal HTML parsing fails: ask an LLM (e.g. Qwen) to pull
title / body / publish time out of a page and return strict JSON.   Owner: <team member>

Use it inside a scraper's parse_article():
    art = try_normal_parsing(html) or extract_with_llm(url, html)

Rules
- Validate the JSON; never trust a date the LLM could not find in the page text.
- Log which articles came from the LLM (extraction_method) so extraction quality
  can be measured in the evaluation.
"""
from __future__ import annotations

PROMPT = """You extract news articles from Arabic financial websites.
Return ONLY JSON: {"title": str, "body": str, "published_at": "YYYY-MM-DDTHH:MM" or null}.
Copy text exactly as written. If the publish time is not in the page, use null.

PAGE TEXT:
{page_text}
"""


def extract_with_llm(url: str, html: str) -> dict | None:
    """Return {'url','title','body','published_at'} or None."""
    raise NotImplementedError("call the chosen LLM (local Qwen or an API) with PROMPT, parse + validate JSON")
