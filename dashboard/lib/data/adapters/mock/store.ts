/**
 * REAL data store: reads data/processed/ (written by scripts/prepare_data.py).
 * Server-only — the browser never receives these files, only paged query results.
 */
import "server-only";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { z } from "zod";
import type { Article, ArticleCompany, CompanySummary, MatchCode, SourceCode } from "../../schemas";
import { sectorOf } from "./sectors";

const DIR = path.join(process.cwd(), "data", "processed");

// ── raw file schemas (snake_case, as written by the Python script) ──────────
const RawIndexRow = z.object({
  id: z.string(),
  source: z.enum(["amwal", "almal"]),
  title: z.string(),
  published_at_utc: z.string(),
  session_date: z.string(),
  companies: z.array(z.object({ ticker: z.string(), id: z.string(), match: z.string() })).optional(),
  flags: z.array(z.string()).optional(),
});
const RawCompany = z.object({
  id: z.string(),
  ticker: z.string(),
  isin: z.string().nullable(),
  name_en: z.string().nullable(),
  name_ar: z.string().nullable(),
  articles_total: z.number(),
  articles_verified: z.number(),
  articles_alias_derived: z.number(),
  first: z.string().nullable(),
  last: z.string().nullable(),
  index_snapshots: z.array(z.string()),
});
const RawReview = z.object({
  label: z.string(),
  period_start: z.string(),
  period_end: z.string(),
  tickers: z.array(z.string()),
});
const RawCoverage = z.object({
  months: z.array(z.string()),
  by_source: z.record(z.string(), z.array(z.number())),
  by_company: z.record(z.string(), z.object({ verified: z.array(z.number()), alias_derived: z.array(z.number()) })),
});
const RawShard = z.record(z.string(), z.object({ excerpt: z.string(), url: z.string() }));

export type RawReport = Record<string, unknown>;
export type IndexReview = z.infer<typeof RawReview>;
export type RawCoverage = z.infer<typeof RawCoverage>;

export interface NewsStore {
  /** Newest first. */
  articles: Article[];
  byId: Map<string, Article>;
  /** Normalised title for Arabic/English search. */
  searchText: Map<string, string>;
  byTicker: Map<string, Article[]>;
  companies: CompanySummary[];
  companyByTicker: Map<string, CompanySummary>;
  reviews: IndexReview[];
  coverage: RawCoverage;
  report: RawReport;
  shard(month: string): Promise<z.infer<typeof RawShard>>;
}

export const SOURCE_NAMES: Record<SourceCode, string> = { amwal: "Amwal Al Ghad", almal: "Al Mal" };

const MATCH_CODES = new Set<MatchCode>(["verified", "title", "title_review", "body_review", "alias"]);

/** Same normalisation as the Python script: diacritics, alef/ya/ta-marbuta variants, case. */
export function normalizeText(text: string): string {
  return text
    .replace(/[ً-ْٰـ]/g, "")
    .replace(/[إأآٱ]/g, "ا")
    .replace(/ى/g, "ي")
    .replace(/ة/g, "ه")
    .toLowerCase();
}

async function readJson(file: string): Promise<unknown> {
  return JSON.parse(await readFile(path.join(DIR, file), "utf8"));
}

async function load(): Promise<NewsStore> {
  let rawIndex: unknown;
  try {
    rawIndex = await readJson("articles-index.json");
  } catch {
    throw new Error(
      "data/processed/articles-index.json is missing. Run `python -X utf8 scripts/prepare_data.py` first (see README).",
    );
  }
  const [rawCompanies, rawReviews, rawCoverage, report] = await Promise.all([
    readJson("companies.json"),
    readJson("index-reviews.json"),
    readJson("coverage-monthly.json"),
    readJson("prep-report.json"),
  ]);

  const companies: CompanySummary[] = z
    .array(RawCompany)
    .parse(rawCompanies)
    .map((c) => ({
      id: c.id,
      ticker: c.ticker,
      isin: c.isin,
      nameEn: c.name_en,
      nameAr: c.name_ar,
      sector: sectorOf(c.ticker),
      articlesTotal: c.articles_total,
      articlesVerified: c.articles_verified,
      articlesAliasDerived: c.articles_alias_derived,
      firstArticle: c.first,
      lastArticle: c.last,
      indexSnapshots: c.index_snapshots,
    }));
  const companyByTicker = new Map(companies.map((c) => [c.ticker, c]));
  const nameOf = (ticker: string) => {
    const c = companyByTicker.get(ticker);
    return c?.nameEn ?? c?.nameAr ?? ticker;
  };

  const articles: Article[] = z
    .array(RawIndexRow)
    .parse(rawIndex)
    .map((r) => ({
      id: r.id,
      source: r.source,
      title: r.title,
      publishedAtUtc: r.published_at_utc,
      sessionDate: r.session_date,
      companies: (r.companies ?? []).map<ArticleCompany>((c) => ({
        ticker: c.ticker,
        id: c.id,
        name: nameOf(c.ticker),
        match: MATCH_CODES.has(c.match as MatchCode) ? (c.match as MatchCode) : "body_review",
      })),
      flags: r.flags ?? [],
    }));

  const byId = new Map<string, Article>();
  const searchText = new Map<string, string>();
  const byTicker = new Map<string, Article[]>();
  for (const a of articles) {
    byId.set(a.id, a);
    searchText.set(a.id, normalizeText(a.title));
    for (const c of a.companies) {
      const list = byTicker.get(c.ticker);
      if (list) list.push(a);
      else byTicker.set(c.ticker, [a]);
    }
  }

  const shardCache = new Map<string, Promise<z.infer<typeof RawShard>>>();
  return {
    articles,
    byId,
    searchText,
    byTicker,
    companies,
    companyByTicker,
    reviews: z.array(RawReview).parse(rawReviews),
    coverage: RawCoverage.parse(rawCoverage),
    report: report as RawReport,
    shard(month) {
      let p = shardCache.get(month);
      if (!p) {
        p = readJson(path.join("articles", `${month}.json`))
          .then((j) => RawShard.parse(j))
          .catch(() => ({}));
        shardCache.set(month, p);
      }
      return p;
    },
  };
}

// Static, read-only data: load once per server process (not request state).
let storePromise: Promise<NewsStore> | null = null;
export function getStore(): Promise<NewsStore> {
  storePromise ??= load().catch((err) => {
    storePromise = null;
    throw err;
  });
  return storePromise;
}
