# Working together

## First day
1. Accept the GitHub invite, clone the repo, follow **Setup** in `README.md`.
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
- One branch per task or user story. Open a pull request; at least one teammate reviews it; CI must be green.
- Small PRs are reviewed quickly; big ones sit for days.

### Branch names
Format: `<type>/<short-description>`, all lowercase, words joined with `-` (no spaces, `&`, `_` or capitals).

| Type | Use for |
|---|---|
| `feat` | a new capability or user story |
| `fix` | a bug fix |
| `docs` | documentation only |
| `refactor` | restructuring without behaviour change |
| `test` | tests only |
| `chore` | dependencies, tooling, housekeeping |
| `ci` | GitHub Actions / CI configuration |

Start the description with the story ID when there is one, otherwise use the story title:
- `feat/us04-lambdamart-ranker`
- `feat/generate-ranking-results-performance-report`
- `fix/us03-maturity-purge-boundary`
- `docs/srs-use-cases`
- `chore/pin-quant-deps`

Older branches (`NLP-flow`, `feature/*`, `db/*`) predate this rule; don't rename them, but use the format for new work.

### Pull request titles
Format: `<type>(<scope>): <summary>`, at most 72 characters.
- `type` is one of the branch types above.
- `scope` is the story ID (`us04`) or the area (`nlp`, `news`, `db`, `ranking`, `dashboard`, `ci`, `contributing`).
- `summary` is imperative, starts with a lowercase word, and has no trailing period: "add", not "added" or "adds". Names and acronyms keep their usual case (LambdaMART, POC, EGX30).

Examples: `feat(us04): add LambdaMART quant training pipeline`, `fix(db): correct POC opening prices for Feb-Jul 2022`, `docs(contributing): add branch and PR naming conventions`.

### Pull request descriptions
Fill in every section of the template (`.github/pull_request_template.md`); write "n/a" rather than deleting a section.
- **Summary**: what changes and why, in two or three sentences.
- **User story / acceptance criteria**: the story, plus one checkbox per acceptance criterion it meets.
- **Changes**: the main files or modules, grouped by purpose.
- **How to test**: exact commands a reviewer can copy, for each environment the change touches. There are two:
  - **core**: Python 3.10 with `requirements.txt`; run `python -m pytest -q --ignore=tests/models`.
  - **quant**: Python 3.13 with `requirements-quant-training.txt`, for anything under `src/egx_mi/models/` or `src/egx_mi/evaluation/`; run `python -m pytest -q tests/models tests/evaluation`.

  CI runs both. A bare `pytest` fails in the core environment because `tests/models` needs LightGBM and Optuna.
- **Results / evidence**: aggregated metrics or test output only. Never include raw data, predictions, or lockbox results without the owner's disclosure approval.
- **Checklist and limitations**: tick only what is true; state known limitations honestly.

## Commit messages
Use the same `<type>(<scope>): <summary>` format as PR titles, for example `feat(news): add Al Mal listing-page parser` or `fix(db): remove ASPI placeholder rows in corrections.sql`. Add a body when the reason is not obvious.

## Rules that protect the results
- Never commit `.env` or anything in `data/`. The only exceptions are the files already tracked there: `data/README.md` and the owner-approved feature whitelist `data/processed/ranking/ranking_features.txt`. Never edit the whitelist; its hash is bound into the US-04 freeze.
- Never edit raw data or prices by hand; use flags, `corporate_actions` or `corrections.sql`.
- Any change to a sentiment model, prompt or threshold = new version in `nlp_models`.
- No look-ahead: nothing after the prediction date may reach a model.
- Important decisions get a file in `docs/decisions/`.
