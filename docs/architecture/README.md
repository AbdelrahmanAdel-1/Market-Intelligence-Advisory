# System architecture

## Components

```mermaid
flowchart LR
    subgraph Sources
        P[EGX price files]
        I[EGX30 index]
        N1[Amwal Al Ghad]
        N2[Al Mal]
    end
    subgraph Ingestion
        LQ[load_quant_data]
        SC[scrapers + store.py]
    end
    DB[(PostgreSQL)]
    subgraph NLP
        EL[entity linking]
        SM[sentiment models]
        GR[guardrails]
        RV[human review]
    end
    subgraph Modelling
        QX[qlib_export]
        QA[Model A: Alpha158]
        QB[Model B: Alpha158 + sentiment]
        EV[compare_models]
    end
    subgraph Serving
        RR[ranking_report + load_ranking_results]
        API[FastAPI egx_mi.api]
    end
    DASH[Dashboard: dashboard/]

    P --> LQ --> DB
    I --> LQ
    N1 --> SC --> DB
    N2 --> SC
    DB --> EL --> DB
    DB --> SM --> GR --> DB
    GR -- failed --> RV --> DB
    DB --> QX --> QA & QB --> EV --> DB
    QA --> RR --> DB
    DB --> API --> DASH
```

## Data model (simplified)

```mermaid
erDiagram
    companies ||--o{ company_aliases : "has names/tickers"
    companies ||--o{ stock_prices_daily : "trades"
    companies ||--o{ corporate_actions : "splits/bonus"
    index_periods ||--o{ index_constituents : "members"
    companies ||--o{ index_constituents : "is member"
    news_sources ||--o{ news_articles : "publishes"
    news_articles ||--o{ article_companies : "mentions"
    companies ||--o{ article_companies : "mentioned in"
    article_companies ||--o{ article_sentiment : "scored"
    nlp_models ||--o{ article_sentiment : "produced by"
    article_companies ||--o{ review_queue : "needs review"
    article_companies ||--o{ human_labels : "labelled"
    model_runs ||--o{ predictions : "outputs"
    companies ||--o{ predictions : "ranked"
    predictions ||--o| prediction_outcomes : "realized"
    model_runs ||--o{ ranking_daily_metrics : "evaluated daily"
```

Full definitions: `database/migrations/`. Column-level explanations: `docs/data_dictionary.md`.

## Key rules
- PostgreSQL is the single source of truth; Qlib files are rebuilt from it.
- The dashboard reads results only through the read-only API (`egx_mi.api`), which reads only PostgreSQL.
- No look-ahead: news after 14:30 Cairo counts for the next trading day; train/valid/test split by time;
  no features across a stock's absence from EGX100 (`SERIES_RESTART`).
- Raw data is never edited; fixes go through flags, `corporate_actions` and `db/queries/corrections.sql`.
