# FINAIRA | Building the PoC news dataset

The proof of concept (PoC) news table, `public.direct_poc_article_news`, contains **1,803 unique articles** linked to **15 EGX companies** across **2,364 article–company links**. The effective trading dates run from **1 August 2021 through 31 July 2022**. Counts were checked against the PostgreSQL database on 14 December 2026.

## What we did with the historical archive

We loaded **19,347 source records across 11 JSON snapshots** into PostgreSQL. The loader standardized publisher names and publication timestamps, grouped records by URL and consolidated their company associations. This produced **18,867 distinct articles** in `news_articles`. The other **480 source records** were extra occurrences of URLs already represented in the article table.

We preserved each original record in `news_article_provenance`, including its snapshot path, SHA-256 hash, position in the file, raw JSON and link to the canonical article. Company matches were stored as one row per article and company in `article_companies`, using the archive's company associations and canonical company IDs. The PoC selection uses those IDs to join to the stock-price universe.

## How we built the PoC table

1. **Choose the two snapshots.** We required each article to trace back to `news_data/Pre_Feb_2022.json` or `news_data/Post_Feb_2022.json`.
2. **Keep links to the 15 PoC companies.** We took the company universe from `poc_stock_prices_daily` for the PoC period. An article needed at least one matching company. We stored all its qualifying company IDs in one array on the article row.
3. **Assign an effective trading date.** A publication before **14:30 Cairo time** on a trading day maps to that session. A publication at or after 14:30, or on a non-trading day, maps to the next session in the trading calendar. We filtered on the effective trading date and kept the original publication timestamp.
4. **Clean and check the text.** We normalized whitespace, decoded `&nbsp;` and `&amp;`, removed `<strong>` tags, and joined the cleaned headline and body for NLP. Quality checks covered missing text and provenance, invalid URLs, unconfirmed publication times, summary-only or short bodies, residual markup, and identical content under different URLs.
5. **Save articles that passed review.** We kept **1,801** articles with quality status `ready` and **two** manually reviewed Al Mal articles about Ghabbour Auto. Both had the sole flag `short_body_under_40_words` and described vehicle pricing or a launch. The review notes are stored on their rows. Migration V22 created and populated `poc_article_news`, then V23 renamed it to `direct_poc_article_news`.

| Source snapshot | Source records | Articles in the PoC |
| --- | ---: | ---: |
| `Pre_Feb_2022.json` | 1,644 | 882 |
| `Post_Feb_2022.json` | 1,565 | 921 |
| **Total** | **3,209** | **1,803** |

Of the 1,803 articles, **917** came from Amwal Al Ghad and **886** from Al Mal. All 1,803 rows have `language = ar` and `archive_language_status = not_supplied`. The importer defaulted the language to Arabic when the archive had no language field.

## What is inside `direct_poc_article_news`

The table has one row per article. Use `article_id` to trace a row to the full archive and `company_ids` to link it to company and price data.

| Column | PostgreSQL type | Meaning |
| --- | --- | --- |
| `article_id` | `bigint` | Primary key and reference to `news_articles.article_id`. |
| `company_ids` | `text[]` | Sorted, nonempty list of matching PoC company IDs. |
| `source` | `text` | Publisher name. |
| `url` | `text` | Original article URL. |
| `published_at` | `timestamptz` | Timezone-aware publication timestamp. |
| `effective_trade_date` | `date` | Trading session the article is assigned to under the Cairo cutoff rule. |
| `language` | `text`, nullable | Language code stored during ingestion. |
| `archive_language_status` | `text` | Indicates whether the original archive supplied a language value. |
| `clean_title` | `text` | Cleaned headline. |
| `clean_body` | `text` | Cleaned article body. |
| `article_text` | `text` | Cleaned headline and body separated by a blank line, ready for NLP input. |
| `quality_flags` | `text[]` | Quality issues recorded for the article. Empty when all checks passed. |
| `review_note` | `text`, nullable | Explanation for a manually reviewed inclusion. |

The table feeds the NLP pilot. Sentiment scores, model outputs and daily aggregated features belong to later steps. Near-duplicate and syndication review is still open.

## News count by company

Each number counts distinct articles linked to that company. **301 articles** link to more than one PoC company, so the company column totals **2,364 links** across **1,803 articles**.

| Ticker | Company | News articles |
| --- | --- | ---: |
| EGAL | Egypt Aluminum | 309 |
| SUGR | Delta Sugar | 257 |
| ASCM | ASCOM for Mining | 237 |
| ABUK | Abu Qir Fertilizers | 210 |
| MASR | Madinet Masr | 209 |
| COMI | Commercial International Bank (CIB) | 196 |
| HRHO | EFG Holding | 176 |
| PHDC | Palm Hills Developments | 166 |
| EAST | Eastern Company | 141 |
| ISPH | Ibn Sina Pharma | 109 |
| GBCO | GB Corp (Ghabbour Auto during the PoC) | 100 |
| ETEL | Telecom Egypt | 73 |
| SWDY | Elsewedy Electric | 66 |
| PHAR | Egyptian International Pharmaceutical Industries (EIPICO) | 59 |
| SKPC | Sidi Kerir Petrochemicals (SIDPEC) | 56 |
| | **Total article–company links** | **2,364** |

`GBCO` is the stored price-table ticker for the company referred to as `AUTO` in the historical PoC.

## Reproduce the counts

```sql
WITH universe AS (
    SELECT company_id, min(ticker) AS ticker
    FROM public.poc_stock_prices_daily
    WHERE trade_date BETWEEN DATE '2021-08-01' AND DATE '2022-07-31'
    GROUP BY company_id
),
company_news AS (
    SELECT p.article_id, link.company_id
    FROM public.direct_poc_article_news p
    CROSS JOIN LATERAL unnest(p.company_ids) AS link(company_id)
)
SELECT u.ticker, u.company_id, count(DISTINCT n.article_id) AS news_count
FROM universe u
LEFT JOIN company_news n USING (company_id)
GROUP BY u.ticker, u.company_id
ORDER BY news_count DESC, u.ticker;
```

Project references: `src/egx_mi/ingestion/news/load_news_data.py`, `database/migrations/R__views.sql`, and migrations `V8`, `V18`, `V22`, and `V23`.
