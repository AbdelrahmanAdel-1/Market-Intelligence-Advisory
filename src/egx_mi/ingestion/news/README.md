# News scrapers

One file per source, e.g. `amwal_alghad.py`, `almal.py`. Each scraper only has to:

1. collect articles as dicts: `url`, `title`, `body`, `published_at` (with timezone)
2. call `save_articles(source_name, base_url, articles)` from `store.py`

Rules
- `published_at` must include the timezone (`+02:00`/`+03:00` for Cairo). Without it the
  14:30 cut-off can't be applied and the article is rejected.
- Keep the raw HTML/JSON you downloaded in `data/raw/news/<source>/` so you can re-parse
  without scraping again.
- Don't fix duplicates yourself: the URL is unique in the database.
