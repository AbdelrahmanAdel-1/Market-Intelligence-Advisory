# Market Intelligence & Advisory — project guide

B2B web app (graduation project by the NexaForge team, co-supervised by Finaira) answering one research question:
**"Can Arabic financial-news sentiment improve EGX stock selection and outperform the EGX30?"**

Full system description: `docs/Market_Intelligence_Advisory_End_to_End_Overview.md`.
Design spec (IA, wireframes, components, tokens, charts): `docs/design-spec.md`.

## System in one paragraph
(A) Point-in-time EGX data layer — 155 securities, 128,097 price rows, 1,289 EGX30 index days.
(B) Arabic NLP layer — Laya sentiment + Qwen event extraction per article–company pair; guardrails G1–G8 route every record to PASS / REVIEW / REJECT.
(C) Learning-to-rank (LambdaMART / ListNet) ranks EGX100 members at each rebalance; the top-K portfolio is backtested against the EGX30 **and** a quant-only model. The product's core is proving whether news adds value (Quant-only vs Quant+NLP) and explaining which features drive the ranking.

## Data rules (research integrity — non-negotiable)
1. **Real vs illustrative.** REAL: news articles, sources, dates, company tags, coverage counts (from `data/processed/`). ILLUSTRATIVE: NLP outputs, features, rankings, backtests, metrics — produced by a seeded deterministic generator over real tickers. Every surface showing illustrative data renders `<IllustrativeBadge />` ("Illustrative — pending backtest"). Never present generated numbers as results. Exception, REAL: walk-forward ranking results on `/ranking-results` (ranked lists, NDCG, IC/RankIC, spreads), which come only from the results API (PostgreSQL, `httpResults`) whatever `DATA_SOURCE` is. They have no mock and must never be generated; when the API is down the page says so instead.
2. **No news ≠ neutral.** Missing news renders as "—", never `0` or "Neutral". In types, use `null`, never `0`.
3. **REVIEW / REJECT never feed features.** Only PASS records contribute to Level-2 features.
4. **Point-in-time everywhere.** Universe = EGX30/EGX100 members as of the rebalance date. Articles map to the first EGX session after publication (sessions Sun–Thu; published after 14:30 Africa/Cairo → next session). No look-ahead in any chart or table.
5. **One identity per security.** Join on `canonical_company_id` (`EGXCO_<ISIN>`), not on ticker or name.
6. **Gaps stay gaps.** Don't fill missing prices or interpolate.
7. Raw news has `rights_status: bulk_reuse_permission_not_confirmed` → the UI shows title + short excerpt + link to source, never full article bodies.

## Raw data facts (from Phase 0 inspection of `data/raw/EGX_News_100MB_Sample.json`)
- 19,859 records → **17,981 unique articles** after de-duplication. Aug 2021 – Jul 2024 (36 months).
- **Amwal Al Ghad** — 15,645 records, all unique. `published_at_utc` is naive UTC (`date` is Cairo local, +2h/+3h with DST). **No company tags.** 53 `category_ids` (no label map).
- **Al Mal** — 4,214 records but only **2,336 unique URLs** (re-scrapes, identical bodies; 222 groups have differing tickers → union them). `page_published_datetime` is ISO with offset. `company_associations` is already a JSON list (handle stringified too). 104 distinct tickers / canonical ids. Each association carries `association_match_level` (`tag_archive_heading_verified`, `title_match`, `title_match_candidate_review`, `body_mention_boundary_unconfirmed_review`) and an index `snapshot_label` (Pre_Feb_2022 … Post_Feb_2024). 2 records are `http_400` with no date/body.
- 55 empty bodies overall. Body median 1.6k chars.
- **Never load the raw file in the browser or read it whole into context.** Inspect with scripts only (`python -I -X utf8 …`).

## Processed data (`scripts/prepare_data.py` → `data/processed/`)
- `articles-index.json` (< 5 MB): slim records `{id, source, title, published_at_utc, session_date, companies:[{ticker,name,id,match_level}]}`
- `articles/YYYY-MM.json`: per-month shards with `excerpt` and full `url` (loaded on demand, server-side)
- `companies.json`, `coverage-monthly.json`, `prep-report.json` (counts, dedup stats, flags)

## Architecture conventions
- Next.js App Router + TypeScript (strict) + Tailwind + shadcn/ui; Recharts (analytics), lightweight-charts (price), TanStack Table (grids), Zod (schemas), lucide-react (icons).
- **Data access only through `lib/data/`**: interfaces in `lib/data/types.ts` + Zod schemas in `lib/data/schemas.ts`; the active adapter is chosen in `lib/data/index.ts`. Mock adapter = `lib/data/adapters/mock.ts` (reads `data/processed/` + seeded generator); a future `adapters/http.ts` talks to FastAPI. Pages never import JSON or generators directly.
- Server components by default; `"use client"` only for charts, tables and interactive controls. Data is fetched on the server and passed down as small, serializable props.
- Generator is seeded (`lib/data/generator/`), pure, and deterministic for a given (seed, ticker, date).

## Design tokens (Finaira brand)
- Fonts: **DM Sans** (UI, `font-variant-numeric: tabular-nums` for numbers); **IBM Plex Sans Arabic** for Arabic text (`dir="rtl"`, `lang="ar"`).
- Primary `#5E6BFF` · hover `#4652E0` · pressed `#3F4BD8` · light accent `#8E97FF` · violet `#7A3FE0`
- Dark (default): bg `#0E0E14`, card `#141414`, text `#FFFFFF` / `#E6E6EE`
- Light: text `#2A2A35`, muted `#6A6A7A` / `#8A8AA0`, border `#E6E6EE`, tints `#F4F5FF` / `#ECEEFF` / `#F1E9FF`
- Semantic: positive `#1A8F62` (bg `#E3F6EE`), negative `#C92B44` (bg `#FFE8EC`), warning/REVIEW `#A86A12` (bg `#FFF2DC`)
- Glow: blurred `#B07CFF → #5E6BFF`, sparingly (header/hero, empty states).
- Red/green always paired with an icon or +/− sign. Formats: EGP, %, bps, tabular numbers.
- Sponsor logo (`public/brand/finaira-logo-white.png` dark / `finaira-logo.png` light) appears **only** in the footer "Co-supervised by", ~18–20px tall, ~70% opacity.

## Workflow
- Per page: build → run → Playwright screenshots → self-review against design spec + web-design-guidelines → fix → commit.
- Commit messages: imperative, scoped (`feat(model-comparison): …`). Never commit `data/raw/`.
