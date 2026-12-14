ALTER TABLE public.news_articles
    ADD COLUMN alias_ticker TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[];

COMMENT ON COLUMN public.news_articles.alias_ticker IS
    'Company master aliases for articles without original or snapshot-inferred tickers.';

WITH missing AS (
    SELECT article_id, (published_at AT TIME ZONE 'Africa/Cairo')::date AS publication_date
    FROM public.news_articles
    WHERE cardinality(ticker) = 0 AND cardinality(inferred_ticker) = 0
), candidates_by_company AS (
    SELECT
        m.article_id,
        ac.company_id,
        array_agg(DISTINCT btrim(ca.alias) ORDER BY btrim(ca.alias))
            FILTER (WHERE ca.alias_type = 'ticker') AS exchange_tickers,
        array_agg(DISTINCT btrim(ca.alias) ORDER BY btrim(ca.alias))
            FILTER (WHERE ca.alias_type = 'reuters_ticker') AS reuters_tickers
    FROM missing m
    JOIN public.article_companies ac USING (article_id)
    JOIN public.company_aliases ca
      ON ca.company_id = ac.company_id
     AND ca.alias_type IN ('ticker', 'reuters_ticker')
     AND (ca.valid_from IS NULL OR ca.valid_from <= m.publication_date)
     AND (ca.valid_to IS NULL OR ca.valid_to >= m.publication_date)
     AND NULLIF(btrim(ca.alias), '') IS NOT NULL
    GROUP BY m.article_id, ac.company_id
), selected AS (
    -- Prefer the exchange ticker; do not use a Reuters alias to bypass a conflict.
    SELECT article_id, coalesce(exchange_tickers, reuters_tickers) AS candidates
    FROM candidates_by_company
), resolved AS (
    SELECT article_id, array_agg(DISTINCT candidates[1] ORDER BY candidates[1]) AS aliases
    FROM selected
    WHERE cardinality(candidates) = 1
    GROUP BY article_id
)
UPDATE public.news_articles n
SET alias_ticker = r.aliases
FROM resolved r
WHERE n.article_id = r.article_id;
