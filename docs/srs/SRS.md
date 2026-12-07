# Software Requirements Specification
## Market Intelligence & Advisory

Version 0.1 (draft) · Team: <names> · Sponsor: Finaira · Ain Shams University, Faculty of Engineering

> Structure follows IEEE 830 / ISO/IEC/IEEE 29148. Replace every `TODO`.
> Requirement IDs (FR-x, NFR-x) are referenced from code, tests and the thesis. Never reuse an ID.

---

## 1. Introduction
### 1.1 Purpose
TODO: what this document specifies and who reads it (team, supervisor, sponsor).

### 1.2 Scope
A system that collects Egyptian market data and Arabic financial news, measures news sentiment
towards EGX-listed companies, and ranks EGX100 stocks daily, evaluating whether news sentiment
improves stock selection versus the EGX30 benchmark.
TODO: what is out of scope (e.g. trade execution, intraday data, investment advice to the public).

### 1.3 Definitions and abbreviations
| Term | Meaning |
|---|---|
| EGX / EGX30 / EGX100 | Egyptian Exchange; its 30 / 100 most liquid-stock indices |
| OHLCV | Open, High, Low, Close, Volume |
| Alpha158 | Qlib's set of 158 price/volume features |
| IC / RankIC | correlation between predicted and actual returns (ranks for RankIC) |
| Model A / Model B | ranker without / with news-sentiment features |
| Guardrail | automatic check that decides whether a sentiment score is trusted |

### 1.4 References
`docs/literature_review/references.bib`, `docs/decisions/`, `docs/architecture/`.

## 2. Overall description
### 2.1 Product perspective
TODO: context diagram (see `docs/architecture/README.md`).

### 2.2 Product functions (summary)
Data ingestion · news collection · company linking · sentiment scoring · guardrails & human review ·
feature generation · stock ranking · backtesting & evaluation · dashboard.

### 2.3 User classes
| User | Needs |
|---|---|
| Analyst / investor (sponsor's client) | daily ranking, news sentiment per stock, explanation |
| Research team | experiments, evaluation reports |
| Data reviewer | label articles, resolve flagged data |
| Administrator | run pipeline, monitor failures |

### 2.4 Operating environment
Python 3.10, PostgreSQL 16 (Docker), Windows / Linux. TODO: hosting for the dashboard.

### 2.5 Constraints
Data source terms of use · Arabic-language text · limited labelled data · no look-ahead bias.

### 2.6 Assumptions and dependencies
TODO: availability of daily price source, news site stability, LLM/compute access.

## 3. Functional requirements
| ID | Requirement | Priority | Implemented in |
|---|---|---|---|
| FR-1 | Load historical daily OHLCV for EGX100 constituents and the EGX30 index | Must | `ingestion/quant/load_quant_data.py` |
| FR-2 | Flag data-quality issues per row without altering raw values | Must | same |
| FR-3 | Record EGX100 membership per period | Must | `index_constituents` |
| FR-4 | Collect articles from Amwal Al Ghad and Al Mal without duplicates | Must | `ingestion/news/` |
| FR-5 | Link each article to the companies it mentions | Must | `nlp/entity_linking.py` |
| FR-6 | Score sentiment towards each linked company in [-1, 1] | Must | `nlp/sentiment/` |
| FR-7 | Apply guardrails and record failure reasons | Must | `nlp/guardrails.py` |
| FR-8 | Queue doubtful cases for human labelling | Should | `nlp/review.py` |
| FR-9 | Assign each article to the first trading day it can affect (14:30 cut-off) | Must | `v_article_effective_date` |
| FR-10 | Produce a daily ranking of EGX100 stocks (Model A and Model B) | Must | `qlib_workflows/`, `models/` |
| FR-11 | Backtest a top-k portfolio against EGX30 | Must | Qlib `PortAnaRecord` |
| FR-12 | Report Model A vs Model B with significance tests | Must | `evaluation/compare_models.py` |
| FR-13 | Show rankings, sentiment and news per stock in a dashboard | Should | `dashboard/` |
| TODO | | | |

## 4. Non-functional requirements
| ID | Requirement |
|---|---|
| NFR-1 Reproducibility | the database and all results can be rebuilt from raw data + `corrections.sql` |
| NFR-2 No leakage | no information after the prediction date is used (time splits, news cut-off) |
| NFR-3 Traceability | every price row and score records its source / model version |
| NFR-4 Re-runnable | every pipeline step can run twice without duplicating data |
| NFR-5 Performance | TODO: daily pipeline finishes within N minutes after the close |
| NFR-6 Security | credentials only in `.env`; database not exposed publicly |
| NFR-7 Usability | TODO: dashboard requirements |

## 5. Data requirements
See `docs/data_dictionary.md` and the Flyway migrations in `db/migration/`.

## 6. External interfaces
TODO: news websites, price source, LLM endpoint, dashboard ↔ database.

## 7. Use cases
TODO: UC-1 View today's ranking · UC-2 Inspect a stock's news sentiment · UC-3 Label flagged articles ·
UC-4 Run an experiment · UC-5 Run the daily pipeline. (Diagram + main/alternative flows for each.)

## 8. Appendix
Traceability matrix (FR → code → test), glossary, open issues.
