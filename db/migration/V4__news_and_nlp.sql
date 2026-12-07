-- V4: news and NLP layer.
-- Creates news_sources, news_articles (+ idx_articles_published), article_companies,
-- nlp_models, article_sentiment, review_queue (+ idx_review_open), human_labels.
-- Scraped articles, which companies they mention, versioned sentiment scores,
-- and the human-review loop. Depends on V1 (companies).

-- ---------------------------------------------------------------------
-- 6. News + NLP layer
-- ---------------------------------------------------------------------
CREATE TABLE news_sources (
    news_source_id  SERIAL PRIMARY KEY,
    name            TEXT NOT NULL UNIQUE,         -- 'Amwal Al Ghad', 'Al Mal'
    base_url        TEXT
);

CREATE TABLE news_articles (
    article_id      BIGSERIAL PRIMARY KEY,
    news_source_id  INT NOT NULL REFERENCES news_sources(news_source_id),
    url             TEXT NOT NULL UNIQUE,         -- stops the scrapers inserting duplicates
    title           TEXT NOT NULL,
    body            TEXT,
    language        CHAR(2) NOT NULL DEFAULT 'ar',
    published_at    TIMESTAMPTZ NOT NULL,         -- store WITH time zone
    scraped_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    content_hash    TEXT                          -- catches the same story at two URLs
);
CREATE INDEX idx_articles_published ON news_articles (published_at);

-- Which companies an article is about (one article can mention several)
CREATE TABLE article_companies (
    article_id    BIGINT NOT NULL REFERENCES news_articles(article_id) ON DELETE CASCADE,
    company_id    TEXT   NOT NULL REFERENCES companies(company_id),
    match_method  TEXT   NOT NULL,                -- 'alias_exact' | 'ner' | 'llm' | 'manual'
    confidence    NUMERIC(4,3) CHECK (confidence BETWEEN 0 AND 1),
    PRIMARY KEY (article_id, company_id)
);

-- Versioned NLP models, so results from different models never mix
CREATE TABLE nlp_models (
    model_id      SERIAL PRIMARY KEY,
    model_name    TEXT NOT NULL,                  -- 'arabert-finetuned', 'qwen2.5-7b-prompt-v3'
    version       TEXT NOT NULL,
    is_active     BOOLEAN NOT NULL DEFAULT FALSE, -- the version Model B reads
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (model_name, version)
);

CREATE TABLE article_sentiment (
    article_id      BIGINT NOT NULL,
    company_id      TEXT   NOT NULL,
    model_id        INT    NOT NULL REFERENCES nlp_models(model_id),
    score           NUMERIC(5,4) NOT NULL CHECK (score BETWEEN -1 AND 1),
    label           TEXT CHECK (label IN ('negative','neutral','positive')),
    confidence      NUMERIC(4,3),
    passed_guardrails BOOLEAN NOT NULL DEFAULT TRUE,   -- output of the evaluation/guardrail layer
    guardrail_reasons TEXT[],                          -- why it failed, e.g. {low_confidence,not_about_company}
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (article_id, company_id, model_id),
    FOREIGN KEY (article_id, company_id) REFERENCES article_companies(article_id, company_id) ON DELETE CASCADE
);

-- Human feedback loop: cases the guardrails send to a person, and the labels they give.
-- Labelled rows become the evaluation set for the NLP layer.
CREATE TABLE review_queue (
    review_id     BIGSERIAL PRIMARY KEY,
    article_id    BIGINT NOT NULL,
    company_id    TEXT   NOT NULL,
    model_id      INT REFERENCES nlp_models(model_id),
    reason        TEXT   NOT NULL,                -- 'guardrail_failed' | 'models_disagree' | 'random_sample'
    status        TEXT   NOT NULL DEFAULT 'open' CHECK (status IN ('open','labelled','skipped')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (article_id, company_id) REFERENCES article_companies(article_id, company_id) ON DELETE CASCADE
);
CREATE INDEX idx_review_open ON review_queue (status) WHERE status = 'open';

CREATE TABLE human_labels (
    article_id     BIGINT NOT NULL,
    company_id     TEXT   NOT NULL,
    labeller       TEXT   NOT NULL,               -- team member name
    is_relevant    BOOLEAN NOT NULL,              -- is the article really about this company?
    label          TEXT CHECK (label IN ('negative','neutral','positive')),
    notes          TEXT,
    labelled_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (article_id, company_id, labeller),
    FOREIGN KEY (article_id, company_id) REFERENCES article_companies(article_id, company_id) ON DELETE CASCADE
);
