-- R__views: all views, as a repeatable migration.
-- Creates v_article_effective_date, v_daily_sentiment, v_price_factor, v_qlib_daily.
-- Flyway re-runs this file whenever its checksum changes, so edit views HERE
-- (never in a V file). Views are dropped and recreated because CREATE OR REPLACE
-- cannot change a view's columns. Order matters: each view is created after
-- the views it reads from.

DROP VIEW IF EXISTS v_qlib_daily CASCADE;
DROP VIEW IF EXISTS v_price_factor CASCADE;
DROP VIEW IF EXISTS v_daily_sentiment CASCADE;
DROP VIEW IF EXISTS v_article_effective_date CASCADE;



-- News -> the trading day it can first affect.
-- Published before that session's close (14:30 Cairo time, or trading_calendar.session_close_local
-- where it differs, e.g. 13:30 in Ramadan 2022: V26) counts for that day; anything later (or on a
-- weekend/holiday) rolls to the next trading day. This prevents look-ahead leakage in Model B.
CREATE VIEW v_article_effective_date AS
SELECT a.article_id,
       a.published_at,
       (SELECT min(c.trade_date)
          FROM trading_calendar c
         WHERE c.trade_date > (a.published_at AT TIME ZONE 'Africa/Cairo')::date
            OR (c.trade_date = (a.published_at AT TIME ZONE 'Africa/Cairo')::date
                AND (a.published_at AT TIME ZONE 'Africa/Cairo')::time
                    < coalesce(c.session_close_local, TIME '14:30'))
       ) AS effective_trade_date
FROM news_articles a;

-- One row per company per trading day that had news (active NLP model only)
CREATE VIEW v_daily_sentiment AS
SELECT s.company_id,
       e.effective_trade_date AS trade_date,
       avg(s.score)::NUMERIC(6,4)   AS sent_mean,
       count(*)                     AS news_count
FROM article_sentiment s
JOIN nlp_models m              ON m.model_id = s.model_id AND m.is_active
JOIN v_article_effective_date e ON e.article_id = s.article_id
WHERE s.passed_guardrails
  AND e.effective_trade_date IS NOT NULL
GROUP BY s.company_id, e.effective_trade_date;

-- Price adjustment factor per company per day, from corporate_actions.
-- Backward adjustment: every price BEFORE an ex_date is multiplied by that action's ratio
-- (4-for-1 split -> ratio 0.25), so the series has no artificial jump.
CREATE VIEW v_price_factor AS
SELECT p.company_id,
       p.trade_date,
       COALESCE((SELECT exp(sum(ln(ca.ratio)))
                   FROM corporate_actions ca
                  WHERE ca.company_id = p.company_id
                    AND ca.ex_date > p.trade_date
                    AND ca.ratio IS NOT NULL), 1.0) AS factor
FROM stock_prices_daily p;

-- What Qlib reads: adjusted prices + sentiment (0 on no-news days).
-- * symbol  = latest ticker, so a renamed stock (EIUD -> GPIM) stays ONE instrument
-- * a stock that left EGX100 and came back gets a new symbol per stretch (ABUK, ABUK_S1, ...)
--   so Qlib never computes returns or rolling features across the missing months
-- Model A ignores sent_mean/news_count; Model B uses them.
CREATE VIEW v_qlib_daily AS
WITH latest_ticker AS (
    SELECT DISTINCT ON (company_id) company_id, ticker
    FROM stock_prices_daily
    ORDER BY company_id, trade_date DESC
),
seg AS (
    SELECT p.*,
           sum(CASE WHEN p.quality_flag LIKE '%SERIES_RESTART%' THEN 1 ELSE 0 END)
               OVER (PARTITION BY p.company_id ORDER BY p.trade_date) AS segment_no
    FROM stock_prices_daily p
    WHERE p.is_usable
)
SELECT CASE WHEN s.segment_no = 0 THEN lt.ticker
            ELSE lt.ticker || '_S' || s.segment_no END  AS symbol,
       s.company_id,
       s.trade_date                AS date,
       s.open  * f.factor          AS open,
       s.high  * f.factor          AS high,
       s.low   * f.factor          AS low,
       s.close * f.factor          AS close,
       s.volume / f.factor         AS volume,
       f.factor,
       COALESCE(ds.sent_mean, 0)   AS sent_mean,
       COALESCE(ds.news_count, 0)  AS news_count
FROM seg s
JOIN latest_ticker lt  ON lt.company_id = s.company_id
JOIN v_price_factor f  ON f.company_id = s.company_id AND f.trade_date = s.trade_date
LEFT JOIN v_daily_sentiment ds
       ON ds.company_id = s.company_id AND ds.trade_date = s.trade_date;


CREATE OR REPLACE VIEW public.v_news_articles_preprocessed AS
WITH prepared AS (
    SELECT
        a.*,
        regexp_replace(
            replace(replace(a.title, '&nbsp;', ' '), '&amp;', '&'),
            '</?strong[[:space:]]*>', '', 'gi'
        ) AS prepared_title,
        regexp_replace(
            replace(replace(a.body, '&nbsp;', ' '), '&amp;', '&'),
            '</?strong[[:space:]]*>', '', 'gi'
        ) AS prepared_body
    FROM public.news_articles a
),
cleaned AS (
    SELECT
        a.article_id,
        a.news_source_id,
        s.name AS source,
        a.url,
        btrim(a.language) AS language,
        a.published_at,
        a.scraped_at,
        a.content_hash,
        nullif(btrim(regexp_replace(
            replace(a.prepared_title, chr(160), ' '), '[[:space:]]+', ' ', 'g'
        )), '') AS clean_title,
        nullif(btrim(regexp_replace(
            replace(a.prepared_body, chr(160), ' '), '[[:space:]]+', ' ', 'g'
        )), '') AS clean_body
    FROM prepared a
    JOIN public.news_sources s USING (news_source_id)
),
flagged AS (
    SELECT
        *,
        array_remove(ARRAY[
            CASE WHEN clean_title IS NULL THEN 'empty_title' END,
            CASE WHEN clean_body IS NULL THEN 'empty_body' END,
            CASE WHEN concat_ws(' ', clean_title, clean_body)
                ~* '<(?!https?://|IR>)/?[A-Za-z][A-Za-z0-9:-]*([[:space:]][^>]*)?/?>'
                THEN 'possible_html' END,
            CASE WHEN concat_ws(' ', clean_title, clean_body)
                ~ '&(#[0-9]+|#[xX][0-9A-Fa-f]+|[A-Za-z][A-Za-z0-9]+);'
                THEN 'possible_html_entity' END
        ], NULL) AS quality_flags
    FROM cleaned
)
SELECT
    *,
    concat_ws(E'\n\n', clean_title, clean_body) AS article_text,
    cardinality(quality_flags) = 0 AS ready_for_nlp
FROM flagged;

-- Assess the complete archive before applying any POC filters.
CREATE OR REPLACE VIEW public.v_news_article_quality AS
WITH snapshot_evidence AS (
    SELECT
        article_id,
        count(*) AS snapshot_records,
        bool_or(NULLIF(btrim(raw_record ->> 'language'), '') IS NOT NULL) AS language_supplied,
        bool_or(
            concat_ws(' ', raw_record ->> 'published_at', raw_record ->> 'date',
                raw_record #>> '{original_metadata,page_published_datetime}')
                ~ '[T ][0-9]{2}:[0-9]{2}(:[0-9]{2}([.][0-9]+)?)?(Z|[+-][0-9]{2}:?[0-9]{2})([[:space:]]|$)'
            OR concat_ws(' ', raw_record ->> 'published_at_utc',
                raw_record #>> '{original_metadata,published_at_utc}',
                raw_record #>> '{original_metadata,date_gmt}') ~ '[T ][0-9]{2}:[0-9]{2}'
        ) AS explicit_timestamp_evidence,
        bool_or(
            NULLIF(btrim(raw_record ->> 'body'), '') IS NOT NULL
            OR NULLIF(btrim(raw_record ->> 'text'), '') IS NOT NULL
        ) AS has_body_or_text,
        bool_or(NULLIF(btrim(raw_record ->> 'summary'), '') IS NOT NULL) AS has_summary
    FROM public.news_article_provenance
    WHERE article_id IS NOT NULL
    GROUP BY article_id
), repeated_content AS (
    SELECT content_hash, count(*) AS matching_urls
    FROM public.news_articles
    WHERE NULLIF(btrim(content_hash), '') IS NOT NULL
    GROUP BY content_hash
    HAVING count(*) > 1
), checks AS (
    SELECT
        n.article_id, n.source, n.url, n.published_at,
        e.effective_trade_date,
        coalesce(p.snapshot_records, 0) AS snapshot_records,
        CASE WHEN p.article_id IS NULL THEN 'no_provenance'
             WHEN p.language_supplied THEN 'supplied'
             ELSE 'not_supplied' END AS archive_language_status,
        coalesce(cardinality(regexp_split_to_array(n.clean_body, '[[:space:]]+')), 0)
            AS body_word_count,
        coalesce(d.matching_urls, 1) AS matching_content_urls,
        n.quality_flags || array_remove(ARRAY[
            CASE WHEN n.url IS NULL
                OR n.url !~* '^https?://[a-z0-9]([a-z0-9.-]*[a-z0-9])?(:[0-9]+)?([/?#][^[:space:][:cntrl:]]*)?$'
                THEN 'invalid_url_format' END,
            CASE WHEN NULLIF(btrim(n.source), '') IS NULL THEN 'missing_source' END,
            CASE WHEN n.published_at IS NULL OR NOT isfinite(n.published_at)
                THEN 'invalid_publication_timestamp' END,
            CASE WHEN n.published_at > n.scraped_at THEN 'published_after_scrape' END,
            CASE WHEN e.effective_trade_date IS NULL THEN 'missing_effective_trade_date' END,
            CASE WHEN p.article_id IS NULL THEN 'missing_snapshot_provenance' END,
            CASE WHEN p.article_id IS NOT NULL AND NOT p.explicit_timestamp_evidence
                THEN 'publication_time_or_timezone_unconfirmed' END,
            CASE WHEN n.clean_body IS NOT NULL
                AND cardinality(regexp_split_to_array(n.clean_body, '[[:space:]]+')) < 40
                THEN 'short_body_under_40_words' END,
            CASE WHEN n.clean_body IS NOT NULL AND p.has_summary AND NOT p.has_body_or_text
                THEN 'summary_only' END,
            CASE WHEN position(chr(65533) IN n.article_text) > 0
                THEN 'unicode_replacement_character' END,
            CASE WHEN n.clean_body ~ '([.]{3}|…)[[:space:]]*$'
                THEN 'possible_truncated_ending' END,
            CASE WHEN d.matching_urls IS NOT NULL THEN 'identical_content_hash_other_urls' END
        ], NULL) AS quality_flags
    FROM public.v_news_articles_preprocessed n
    LEFT JOIN snapshot_evidence p USING (article_id)
    LEFT JOIN repeated_content d USING (content_hash)
    LEFT JOIN public.v_article_effective_date e USING (article_id)
)
SELECT *,
    CASE
        WHEN quality_flags && ARRAY['empty_title', 'empty_body', 'invalid_url_format',
                                    'missing_source', 'invalid_publication_timestamp']
            THEN 'blocked'
        WHEN cardinality(quality_flags) > 0 THEN 'needs_review'
        ELSE 'ready'
    END AS quality_status
FROM checks;
