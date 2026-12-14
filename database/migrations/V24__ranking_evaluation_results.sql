-- V24: walk-forward ranking evaluation results (US-04 LambdaMART) for the dashboard.
-- Extends model_runs; creates ranking_evaluation_stages, prediction_outcomes, ranking_daily_metrics.
-- Depends on V1 (companies) and V5 (model_runs, predictions).
--
-- Rows are written only by egx_mi.evaluation.load_ranking_results, which copies the files that
-- egx_mi.models.ranking_report wrote. Nothing here is recomputed. Development (R1-R4) and final
-- lockbox (R5-R6) results are kept apart by `stage` and are never pooled.

-- ---------------------------------------------------------------------
-- 1. One model_runs row per evaluated walk-forward round
-- ---------------------------------------------------------------------
ALTER TABLE model_runs
    ADD COLUMN stage              TEXT CHECK (stage IN ('development', 'lockbox')),
    ADD COLUMN walk_forward_round SMALLINT CHECK (walk_forward_round > 0),
    ADD COLUMN source_sha256      CHAR(64),           -- hash of the round's report files
    ADD CONSTRAINT model_runs_stage_round_together
        CHECK ((stage IS NULL) = (walk_forward_round IS NULL)),
    ADD CONSTRAINT model_runs_evaluation_has_source
        CHECK (stage IS NULL OR source_sha256 IS NOT NULL);

-- At most one loaded evaluation per model, stage and round.
CREATE UNIQUE INDEX model_runs_one_evaluation_per_round
    ON model_runs (model_label, stage, walk_forward_round)
    WHERE stage IS NOT NULL;

-- ---------------------------------------------------------------------
-- 2. The stage report exactly as written (summary.json, reproducibility.json)
-- ---------------------------------------------------------------------
CREATE TABLE ranking_evaluation_stages (
    model_label      TEXT NOT NULL,                    -- same label as the stage's model_runs rows
    stage            TEXT NOT NULL CHECK (stage IN ('development', 'lockbox')),
    report_version   TEXT NOT NULL,
    source_sha256    CHAR(64) NOT NULL,                -- hash over every loaded file of the stage
    summary          JSONB NOT NULL,                   -- per-round rows, the stage mean row, the stage note
    reproducibility  JSONB NOT NULL,
    loaded_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (model_label, stage)
);

-- ---------------------------------------------------------------------
-- 3. What actually happened to each ranked company (one row per predictions row)
-- ---------------------------------------------------------------------
-- Separate from predictions so live daily scores can exist before their outcome is known.
CREATE TABLE prediction_outcomes (
    run_id                INT  NOT NULL,
    company_id            TEXT NOT NULL,
    trade_date            DATE NOT NULL,
    instrument            TEXT NOT NULL,              -- symbol the model saw
    relevance_grade       SMALLINT NOT NULL CHECK (relevance_grade BETWEEN 0 AND 4),
    risk_adjusted_return  DOUBLE PRECISION NOT NULL,  -- realized; known only after the target exit
    forward_return_5d     DOUBLE PRECISION NOT NULL,  -- realized; known only after the target exit
    target_entry_date     DATE,                       -- NULL when the split files did not carry it
    target_exit_date      DATE,
    score_tie_size        SMALLINT NOT NULL CHECK (score_tie_size >= 1),
    PRIMARY KEY (run_id, company_id, trade_date),
    FOREIGN KEY (run_id, company_id, trade_date)
        REFERENCES predictions (run_id, company_id, trade_date) ON DELETE CASCADE
);

-- ---------------------------------------------------------------------
-- 4. Daily ranking metrics per round (daily_metrics.csv)
-- ---------------------------------------------------------------------
CREATE TABLE ranking_daily_metrics (
    run_id                   INT  NOT NULL REFERENCES model_runs (run_id) ON DELETE CASCADE,
    trade_date               DATE NOT NULL,
    ndcg_at_3                DOUBLE PRECISION NOT NULL,
    ndcg_at_5                DOUBLE PRECISION NOT NULL,
    ndcg_at_10               DOUBLE PRECISION NOT NULL,
    ic                       DOUBLE PRECISION,        -- NULL when undefined (constant scores)
    rank_ic                  DOUBLE PRECISION,
    ic_return                DOUBLE PRECISION,
    rank_ic_return           DOUBLE PRECISION,
    n_distinct_scores        SMALLINT NOT NULL,
    top3_boundary_tie        BOOLEAN NOT NULL,
    bottom3_boundary_tie     BOOLEAN NOT NULL,
    top3_mean_target         DOUBLE PRECISION NOT NULL,
    bottom3_mean_target      DOUBLE PRECISION NOT NULL,
    spread_target            DOUBLE PRECISION NOT NULL,
    spread_target_tie_aware  DOUBLE PRECISION NOT NULL,
    top3_mean_return         DOUBLE PRECISION NOT NULL,
    bottom3_mean_return      DOUBLE PRECISION NOT NULL,
    spread_return            DOUBLE PRECISION NOT NULL,
    spread_return_tie_aware  DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (run_id, trade_date)
);
