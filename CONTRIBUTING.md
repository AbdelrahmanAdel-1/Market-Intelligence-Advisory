# Working together

## First day
1. Accept the GitHub invite, clone the repo, follow **Setup** in `README.md`.
   The team uses **Python 3.10** (`requires-python = ">=3.10,<3.11"`; CI runs 3.10).
   Create the venv with `py -3.10 -m venv .venv`, not plain `python`, which may be a newer version.
2. Ask for the data zips (they are not in git) and unzip into `data/raw/quant/`.
3. Load the data and run `db/queries/data_quality.sql`. You should see the expected counts in the README.

## Who owns what
| Area | Folder | Owner |
|---|---|---|
| Price data + database | `db/`, `src/egx_mi/ingestion/quant/` | TODO |
| News scraping | `src/egx_mi/ingestion/news/` | TODO |
| Entity linking + sentiment | `src/egx_mi/nlp/` | TODO |
| Guardrails + NLP evaluation | `src/egx_mi/nlp/guardrails.py`, `review.py`, `evaluation.py` | TODO |
| Modelling + backtest | `qlib_workflows/`, `src/egx_mi/models/`, `features/`, `evaluation/` | TODO |
| Dashboard | `dashboard/` | TODO |
| SRS + literature review | `docs/` | TODO |

## Branches and pull requests
- `main` always works. Never push to it directly.
- One branch per task: `data/load-egx70`, `news/almal-scraper`, `nlp/guardrails-v1`, `docs/srs-usecases`.
- Open a pull request; at least one teammate reviews it; CI must be green.
- Small PRs are reviewed quickly; big ones sit for days.

## Commit messages
Short and specific: `Add Al Mal listing-page parser`, `Fix ASPI placeholder rows in corrections.sql`.

## Rules that protect the results
- Never commit `.env` or anything in `data/`.
- Never edit raw data or prices by hand; use flags, `corporate_actions` or `corrections.sql`.
- Any change to a sentiment model, prompt or threshold = new version in `nlp_models`.
- No look-ahead: nothing after the prediction date may reach a model.
- Important decisions get a file in `docs/decisions/`.
