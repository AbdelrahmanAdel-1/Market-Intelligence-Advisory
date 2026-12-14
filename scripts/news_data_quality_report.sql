-- Run after Flyway migrate. These SELECTs do not change the archive.

-- 1. Count canonical articles by publisher and quality status.
SELECT source, quality_status, archive_language_status, count(*) AS articles
FROM public.v_news_article_quality
GROUP BY source, quality_status, archive_language_status
ORDER BY source, quality_status, archive_language_status;

-- 2. Count each flag. One article can have several flags.
SELECT q.source, f.flag, count(*) AS articles
FROM public.v_news_article_quality q
CROSS JOIN LATERAL unnest(q.quality_flags) AS f(flag)
GROUP BY q.source, f.flag
ORDER BY q.source, articles DESC, f.flag;

-- 3. Reconcile provenance for each exact snapshot version.
SELECT snapshot_path, snapshot_sha256,
       count(*) AS source_records,
       count(DISTINCT article_id) AS linked_articles,
       count(*) FILTER (WHERE cardinality(rejection_reasons) > 0) AS rejected_records,
       count(*) FILTER (WHERE article_id IS NULL AND cardinality(rejection_reasons) = 0)
           AS unlinked_without_error
FROM public.news_article_provenance
GROUP BY snapshot_path, snapshot_sha256
ORDER BY snapshot_path, snapshot_sha256;

-- 4. Review individual flagged articles. Remove LIMIT for the full list.
SELECT article_id, source, url, quality_status, quality_flags,
       body_word_count, matching_content_urls
FROM public.v_news_article_quality
WHERE quality_status <> 'ready'
ORDER BY (quality_status = 'blocked') DESC, article_id
LIMIT 100;
