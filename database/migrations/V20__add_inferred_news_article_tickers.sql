ALTER TABLE public.news_articles
    ADD COLUMN inferred_ticker TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[];

COMMENT ON COLUMN public.news_articles.inferred_ticker IS
    'Ticker inferred from a unique company ID to ticker mapping in the same historical snapshot.';
