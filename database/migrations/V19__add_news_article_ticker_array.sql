ALTER TABLE public.news_articles
    ADD COLUMN ticker TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[];

COMMENT ON COLUMN public.news_articles.ticker IS
    'Distinct ticker strings as supplied by the historical news archive. Empty when none were supplied.';
