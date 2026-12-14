CREATE TABLE public.poc_article_news (
    article_id BIGINT PRIMARY KEY REFERENCES public.news_articles (article_id),
    company_ids TEXT[] NOT NULL CHECK (cardinality(company_ids) > 0),
    source TEXT NOT NULL,
    url TEXT NOT NULL,
    published_at TIMESTAMPTZ NOT NULL,
    effective_trade_date DATE NOT NULL,
    language TEXT,
    archive_language_status TEXT NOT NULL,
    clean_title TEXT NOT NULL,
    clean_body TEXT NOT NULL,
    article_text TEXT NOT NULL,
    quality_flags TEXT[] NOT NULL,
    review_note TEXT
);

CREATE INDEX idx_poc_article_news_effective_date
    ON public.poc_article_news (effective_trade_date);

WITH poc_companies AS (
    SELECT DISTINCT company_id
    FROM public.poc_stock_prices_daily
    WHERE trade_date BETWEEN DATE '2021-08-01' AND DATE '2022-07-31'
), eligible_company_links AS (
    SELECT ac.article_id, array_agg(ac.company_id ORDER BY ac.company_id) AS company_ids
    FROM public.article_companies ac
    JOIN poc_companies pc USING (company_id)
    GROUP BY ac.article_id
), selected AS (
    SELECT
        n.article_id, c.company_ids, n.source, n.url, n.published_at,
        q.effective_trade_date, n.language, q.archive_language_status,
        n.clean_title, n.clean_body, n.article_text, q.quality_flags, q.quality_status,
        CASE
            WHEN q.quality_status = 'needs_review'
             AND q.quality_flags = ARRAY['short_body_under_40_words']::TEXT[]
             AND (
                n.url LIKE 'https://almalnews.com/1278147/%'
                OR n.url LIKE 'https://almalnews.com/1278406/%'
             )
            THEN 'Short article reviewed against the archive. Text names Ghabbour Auto and describes a vehicle pricing or launch announcement.'
        END AS review_note
    FROM public.v_news_articles_preprocessed n
    JOIN public.v_news_article_quality q USING (article_id)
    JOIN eligible_company_links c USING (article_id)
    WHERE q.effective_trade_date BETWEEN DATE '2021-08-01' AND DATE '2022-07-31'
      AND EXISTS (
        SELECT 1
        FROM public.news_article_provenance p
        WHERE p.article_id = n.article_id
          AND p.snapshot_path IN ('news_data/Pre_Feb_2022.json', 'news_data/Post_Feb_2022.json')
      )
)
INSERT INTO public.poc_article_news (
    article_id, company_ids, source, url, published_at, effective_trade_date,
    language, archive_language_status, clean_title, clean_body, article_text,
    quality_flags, review_note
)
SELECT
    article_id, company_ids, source, url, published_at, effective_trade_date,
    language, archive_language_status, clean_title, clean_body, article_text,
    quality_flags, review_note
FROM selected
WHERE quality_status = 'ready' OR review_note IS NOT NULL;
