CREATE TABLE public.news_article_provenance (
    snapshot_path       TEXT NOT NULL,
    snapshot_sha256     TEXT NOT NULL CHECK (snapshot_sha256 ~ '^[0-9a-f]{64}$'),
    record_position     INT NOT NULL CHECK (record_position >= 0),
    article_id          BIGINT REFERENCES public.news_articles(article_id) ON DELETE SET NULL,
    archive_record_id   JSON,
    original_article_id JSON,
    raw_record          JSON NOT NULL,
    rejection_reasons   TEXT[] NOT NULL,
    PRIMARY KEY (snapshot_path, snapshot_sha256, record_position)
);

CREATE INDEX idx_news_article_provenance_article_id
    ON public.news_article_provenance (article_id);
