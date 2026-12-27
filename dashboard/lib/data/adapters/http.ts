/**
 * FastAPI adapter (future backend). Same DataSource contract as the mock adapter.
 *
 * To switch:   DATA_SOURCE=http  API_BASE_URL=https://api.example.com  (see README)
 * Every response is validated with the shared Zod schemas, so a contract mismatch fails
 * loudly. Endpoint paths below are the proposed REST surface for the backend team.
 */
import "server-only";
import { z } from "zod";
import * as S from "../schemas";
import type { DataSource, Envelope } from "../source";

const BASE = process.env.API_BASE_URL ?? "http://localhost:8000";

async function get<T extends z.ZodTypeAny>(
  pathname: string,
  schema: T,
  params: Record<string, string | number | undefined> = {},
): Promise<Envelope<z.infer<T>>> {
  const url = new URL(pathname, BASE);
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== "") url.searchParams.set(k, String(v));
  const res = await fetch(url, { headers: { accept: "application/json" } });
  if (!res.ok) throw new Error(`GET ${url.pathname} failed: ${res.status} ${res.statusText}`);
  return S.envelope(schema).parse(await res.json()) as Envelope<z.infer<T>>;
}

async function getOrNull<T extends z.ZodTypeAny>(pathname: string, schema: T, params?: Record<string, string | number | undefined>) {
  try {
    return await get(pathname, schema, params);
  } catch (err) {
    if (err instanceof Error && err.message.includes(" 404 ")) return null;
    throw err;
  }
}

export const httpSource: DataSource = {
  getMeta: () => get("/v1/meta", S.AppMeta),
  searchArticles: (q) => get("/v1/articles", S.ArticlePage, { ...q }),
  getArticle: (id) => getOrNull(`/v1/articles/${encodeURIComponent(id)}`, S.ArticleWithNlp),
  listCompanies: () => get("/v1/companies", z.array(S.CompanySummary)),
  getCompany: (t) => getOrNull(`/v1/companies/${t}`, S.CompanySummary),
  getCompanyTimeseries: (t) => getOrNull(`/v1/companies/${t}/timeseries`, S.CompanyTimeseries),
  getOverview: (asOf, model, k) => get("/v1/overview", S.OverviewResult, { asOf, model, k }),
  getRankings: ({ asOf, model, k }) => get("/v1/rankings", S.RankingSnapshot, { asOf, model, k }),
  getBacktest: ({ period, model, k }) => get("/v1/backtests", S.BacktestResult, { period, model, k }),
  getRankMovers: ({ asOf, model, k, limit }) => get("/v1/rank-movers", z.array(S.RankMover), { asOf, model, k, limit }),
  getExplainability: (model, measure) => get("/v1/explainability", S.ExplainabilityResult, { model, measure }),
  getShapWaterfall: (t, asOf, model) => getOrNull(`/v1/explainability/${t}`, S.ShapWaterfall, { asOf, model }),
  getWatchSummaries: (asOf, model) => get("/v1/watch-summaries", S.WatchSummaries, { asOf, model }),
  getNlpQuality: () => get("/v1/nlp/quality", S.NlpQualityResult),
  getUniverse: () => get("/v1/universe", S.UniverseResult),
  getCoverage: () => get("/v1/coverage", S.CoverageResult),
  getDataQuality: () => get("/v1/data-quality", S.DataQualityReport),
};

// ── daily risk ranking ───────────────────────────────────────────────────────
// Real results with no mock, so they always come from the API, whatever DATA_SOURCE is.
async function getRisk<T extends z.ZodTypeAny>(pathname: string, schema: T, query?: Record<string, string | number | boolean | undefined>): Promise<RiskResult<z.infer<T>>> {
  const url = new URL(pathname, BASE);
  for (const [k, v] of Object.entries(query ?? {})) if (v !== undefined && v !== "" && v !== false) url.searchParams.set(k, String(v));
  let res: Response;
  try {
    res = await fetch(url, { headers: { accept: "application/json" }, cache: "no-store", signal: AbortSignal.timeout(10_000) });
  } catch {
    return { ok: false, problem: "api" };
  }
  if (res.status === 404) return { ok: false, problem: "empty" };
  if (res.status === 503) return { ok: false, problem: "database" };
  if (!res.ok) throw new Error(`GET ${url.pathname} failed: ${res.status} ${res.statusText}`);
  return { ok: true, ...(S.envelope(schema).parse(await res.json()) as Envelope<z.infer<T>>) };
}

/** Expected failures are values, so the page can say what to start or load. */
export type RiskResult<T> = ({ ok: true } & Envelope<T>) | { ok: false; problem: "api" | "database" | "empty" };

/** The models whose rankings can be explained day by day. */
export type ExplainedModel = "price" | "sentiment";

export const httpRisk = {
  getRiskSummary: (model: ExplainedModel = "price") => getRisk("/v1/risk-ranking", S.RiskSummary, { model: model === "price" ? undefined : model }),
  getRiskScorecard: (model: ExplainedModel = "price") => getRisk("/v1/risk-ranking/scorecard", S.RiskScorecard, { model: model === "price" ? undefined : model }),
  getRiskDay: (date: string) => getRisk(`/v1/risk-ranking/${encodeURIComponent(date)}`, S.RiskDay),
  getRiskExplanation: (date: string, model: ExplainedModel = "price") =>
    getRisk(`/v1/risk-ranking/${encodeURIComponent(date)}/explanation`, S.RiskExplanation, { model: model === "price" ? undefined : model }),
};

// ── news analysis ────────────────────────────────────────────────────────────
// Same handling as the risk ranking: always from the API, expected failures returned as values.
export const httpNews = {
  getNewsAnalysis: () => getRisk("/v1/news-analysis", S.NewsAnalysis),
  getNewsCompany: (ticker: string) => getRisk(`/v1/news-analysis/companies/${encodeURIComponent(ticker)}`, S.NewsCompany),
  getNewsMarket: () => getRisk("/v1/news-analysis/market", S.NewsMarket),
  getNewsValue: () => getRisk("/v1/news-analysis/value", S.NewsValue),
  getNewsContext: (date: string) => getRisk(`/v1/news-analysis/context/${encodeURIComponent(date)}`, S.NewsContext),
  getModelCompare: () => getRisk("/v1/news-analysis/compare", S.ModelCompare),
  getModelCompareDay: (date: string) => getRisk(`/v1/news-analysis/compare/${encodeURIComponent(date)}`, S.ModelCompareDay),
  getGuardrails: () => getRisk("/v1/news-analysis/guardrails", S.Guardrails),
  getNewsFeed: (q: S.FeedQuery) => getRisk("/v1/news-analysis/feed", S.FeedPage, q),
};

// ── POC companies: real profile per company, always from the API ─────────────
export const httpCompanies = {
  listPocCompanies: () => getRisk("/v1/poc-companies", z.array(S.PocCompany)),
  getPocDaily: () => getRisk("/v1/poc-companies/daily", S.PocDaily),
  getPocCompany: (ticker: string) => getRisk(`/v1/poc-companies/${encodeURIComponent(ticker)}`, S.PocCompanyDetail),
};
