-- Preserve the data and constraints created by V22 under the final table name.
ALTER TABLE public.poc_article_news RENAME TO direct_poc_article_news;

ALTER TABLE public.direct_poc_article_news
    RENAME CONSTRAINT poc_article_news_pkey TO direct_poc_article_news_pkey;

ALTER INDEX public.idx_poc_article_news_effective_date
    RENAME TO idx_direct_poc_article_news_effective_date;
