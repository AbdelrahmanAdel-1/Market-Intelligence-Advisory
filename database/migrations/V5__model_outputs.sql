-- V5: model outputs that feed the dashboard.
-- Creates model_runs, predictions.
-- One row per experiment run (config + metrics) and its per-stock daily scores.
-- Depends on V1 (companies).

-- ---------------------------------------------------------------------
-- 7. Model outputs (feeds the dashboard)
-- ---------------------------------------------------------------------
CREATE TABLE model_runs (
    run_id        SERIAL PRIMARY KEY,
    model_label   TEXT NOT NULL,                  -- 'A_quant_only' | 'B_quant_plus_nlp'
    config        JSONB,                          -- the Qlib yaml, features, dates
    metrics       JSONB,                          -- IC, RankIC, excess return vs EGX30 ...
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE predictions (
    run_id      INT  NOT NULL REFERENCES model_runs(run_id) ON DELETE CASCADE,
    company_id  TEXT NOT NULL REFERENCES companies(company_id),
    trade_date  DATE NOT NULL,
    score       DOUBLE PRECISION NOT NULL,
    rank        INT,
    PRIMARY KEY (run_id, company_id, trade_date)
);
