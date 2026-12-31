# Market Intelligence & Advisory — project guide

B2B web app (graduation project by the NexaForge team, co-supervised by Finaira) answering one research question:
**"Can Arabic financial-news sentiment improve EGX stock selection and outperform the EGX30?"**

Full system description: `docs/Market_Intelligence_Advisory_End_to_End_Overview.md`.
Design spec (IA, wireframes, components, tokens, charts): `docs/design-spec.md`.

## System in one paragraph
(A) Point-in-time EGX data layer (PostgreSQL) — 154 companies, 129,836 price rows (Apr 2021 – Nov 2026), 1,289 EGX30 index days (Aug 2021 – Nov 2026), 11 EGX100 review periods. The POC study uses 15 companies over 1 Aug 2021 – 31 Jul 2022.
(B) Arabic NLP layer — **Laya** sentiment per article–company pair, plus **JAIS** event extraction (one LLM); guardrails G1–G8 route every record to PASS / REVIEW / REJECT.
(C) Risk ranking — **Ridge** rankers (alpha 10) rank the 15 POC companies by volatility over the next 20 sessions, with a purged expanding walk-forward (development 27 Oct 2021 – 16 Mar 2022, unseen test 17 Apr – 22 Jun 2022). Four models are compared on the same days: price, price + Laya sentiment, price + JAIS news analysis, and news only. The product's core is showing whether news adds value beyond prices and explaining which inputs drive each ranking (Ridge is linear, so the explanation is exact).

## Data rules (research integrity — non-negotiable)
1. **Real vs illustrative.** The app shows **real results**: prices, news, Laya sentiment, approved JAIS events, model predictions, metrics and experiment summaries, all read through the FastAPI service from PostgreSQL and the saved research outputs. Every response carries a provenance (`real` / `mixed` / `illustrative`) and every surface shows it with the provenance badge. If anything is ever not real (for example JAIS events missing), it is labelled "Illustrative" or "Real, partly illustrative". Never present generated numbers as results.
2. **No news ≠ neutral.** Missing news renders as "—", never `0` or "Neutral". In types, use `null`, never `0`.
3. **REVIEW / REJECT never feed features.** Only PASS records contribute to Level-2 features.
4. **Point-in-time everywhere.** Universe = EGX30/EGX100 members as of the rebalance date. Articles map to the first EGX session after publication (sessions Sun–Thu; published after 14:30 Africa/Cairo → next session). No look-ahead in any chart or table.
5. **One identity per security.** Join on `canonical_company_id` (`EGXCO_<ISIN>`), not on ticker or name.
6. **Gaps stay gaps.** Don't fill missing prices or interpolate.
7. Raw news has `rights_status: bulk_reuse_permission_not_confirmed` → the UI shows title + short excerpt + link to source, never full article bodies.

## Raw data facts (from Phase 0 inspection of `data/raw/EGX_News_100MB_Sample.json`)
- 19,859 records → **17,981 unique articles** after de-duplication. Aug 2021 – Jul 2024 (36 months).
- **The database (`news_articles`) now covers more than this sample: 18,867 articles, 1 Aug 2021 – 17 Nov 2026** (Al Mal 11,254 · Amwal Al Ghad 7,595 · Alborsa 18, Aug 2024 – Nov 2025). Use the database for coverage dates, not the sample.
- **Amwal Al Ghad** — 15,645 records, all unique. `published_at_utc` is naive UTC (`date` is Cairo local, +2h/+3h with DST). **No company tags.** 53 `category_ids` (no label map).
- **Al Mal** — 4,214 records but only **2,336 unique URLs** (re-scrapes, identical bodies; 222 groups have differing tickers → union them). `page_published_datetime` is ISO with offset. `company_associations` is already a JSON list (handle stringified too). 104 distinct tickers / canonical ids. Each association carries `association_match_level` (`tag_archive_heading_verified`, `title_match`, `title_match_candidate_review`, `body_mention_boundary_unconfirmed_review`) and an index `snapshot_label` (Pre_Feb_2022 … Post_Feb_2024). 2 records are `http_400` with no date/body.
- 55 empty bodies overall. Body median 1.6k chars.
- **Never load the raw file in the browser or read it whole into context.** Inspect with scripts only (`python -I -X utf8 …`).

## Prepared news sample (`scripts/prepare_data.py` → `dashboard/data/processed/`)
- Built from the first raw sample (above). **No page reads it any more**: every count in the app comes from the database through the API.

## Architecture conventions
- Next.js App Router + TypeScript (strict) + Tailwind + shadcn/ui; Recharts (analytics), TanStack Table (grids), Zod (schemas), lucide-react (icons).
- **Data access only through `lib/data/`**: Zod schemas in `lib/data/schemas.ts`; `lib/data/adapters/http.ts` calls the FastAPI service (`src/egx_mi/api`, `API_BASE_URL`, default `http://localhost:8000`); `lib/data/index.ts` is the only module pages import. Expected failures (API down, database down, nothing loaded) come back as values so the page can say what to start. Pages never import JSON directly.
- Server components by default; `"use client"` only for charts, tables and interactive controls. Data is fetched on the server and passed down as small, serializable props.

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
