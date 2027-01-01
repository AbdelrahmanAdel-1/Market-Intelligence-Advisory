/**
 * FastAPI adapter: every page reads the project API (src/egx_mi/api) through these functions.
 *
 * Base URL: API_BASE_URL (default http://localhost:8000). Every response is validated with the
 * shared Zod schemas, so a contract mismatch fails loudly.
 */
import "server-only";
import { z } from "zod";
import * as S from "../schemas";
import { plainDeep } from "../../plain";

export interface Envelope<T> {
  data: T;
  provenance: S.Provenance;
}

const BASE = process.env.API_BASE_URL ?? "http://localhost:8000";

// ── daily volatility ranking ───────────────────────────────────────────────────────
// Display text is reworded to plain language (lib/plain.ts); the Data page (raw) keeps the technical names.
async function getRisk<T extends z.ZodTypeAny>(pathname: string, schema: T, query?: Record<string, string | number | boolean | undefined>, raw = false): Promise<RiskResult<z.infer<T>>> {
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
  return { ok: true, ...(S.envelope(schema).parse(raw ? await res.json() : plainDeep(await res.json())) as Envelope<z.infer<T>>) };
}

/** Expected failures are values, so the page can say what to start or load. */
export type RiskResult<T> = ({ ok: true } & Envelope<T>) | { ok: false; problem: "api" | "database" | "empty" };

/** The models whose rankings can be explained day by day: all four. */
export type ExplainedModel = "price" | "sentiment" | "analysis" | "newsOnly";
/** The tested models, each compared with the price model on the same days. */
export type ChallengerModel = Exclude<ExplainedModel, "price">;

export const httpRisk = {
  getRiskSummary: (model: ExplainedModel = "price") => getRisk("/v1/risk-ranking", S.RiskSummary, { model: model === "price" ? undefined : model }),
  getRiskScorecard: (model: ExplainedModel = "price") => getRisk("/v1/risk-ranking/scorecard", S.RiskScorecard, { model: model === "price" ? undefined : model }),
  getRiskDay: (date: string, model: ExplainedModel = "price") =>
    getRisk(`/v1/risk-ranking/${encodeURIComponent(date)}`, S.RiskDay, { model: model === "price" ? undefined : model }),
  getModels: () => getRisk("/v1/models", S.ModelCatalogue),
  getModelHistory: (model: ExplainedModel) => getRisk(`/v1/models/${model}/history`, S.ModelHistory),
  getRankChange: (model: ExplainedModel, company: string, from?: string, to?: string) =>
    getRisk(`/v1/models/${model}/change`, S.RankChange, { company, from, to }),
  getWeeklyVolatility: () => getRisk("/v1/market/weekly-volatility", S.WeeklyVolatility),
  getRiskExplanation: (date: string, model: ExplainedModel = "price") =>
    getRisk(`/v1/risk-ranking/${encodeURIComponent(date)}/explanation`, S.RiskExplanation, { model: model === "price" ? undefined : model }),
};

// ── news analysis ────────────────────────────────────────────────────────────
// Same handling as the volatility ranking: always from the API, expected failures returned as values.
export const httpNews = {
  getNewsAnalysis: () => getRisk("/v1/news-analysis", S.NewsAnalysis),
  getNewsCompany: (ticker: string) => getRisk(`/v1/news-analysis/companies/${encodeURIComponent(ticker)}`, S.NewsCompany),
  getNewsMarket: () => getRisk("/v1/news-analysis/market", S.NewsMarket),
  getNewsValue: () => getRisk("/v1/news-analysis/value", S.NewsValue),
  getNewsContext: (date: string) => getRisk(`/v1/news-analysis/context/${encodeURIComponent(date)}`, S.NewsContext),
  getModelCompare: (model: ChallengerModel = "sentiment") =>
    getRisk("/v1/news-analysis/compare", S.ModelCompare, { model: model === "sentiment" ? undefined : model }),
  getModelCompareDay: (date: string, model: ChallengerModel = "sentiment") =>
    getRisk(`/v1/news-analysis/compare/${encodeURIComponent(date)}`, S.ModelCompareDay, { model: model === "sentiment" ? undefined : model }),
  getGuardrails: () => getRisk("/v1/news-analysis/guardrails", S.Guardrails),
  getNewsFeed: (q: S.FeedQuery) => getRisk("/v1/news-analysis/feed", S.FeedPage, q),
};

// ── POC companies: real profile per company, always from the API ─────────────
export const httpCompanies = {
  listPocCompanies: () => getRisk("/v1/poc-companies", z.array(S.PocCompany)),
  getPocDaily: () => getRisk("/v1/poc-companies/daily", S.PocDaily),
  getPocCompany: (ticker: string) => getRisk(`/v1/poc-companies/${encodeURIComponent(ticker)}`, S.PocCompanyDetail),
  getDataSummary: () => getRisk("/v1/data/summary", S.DataSummary),
  getDataUniverse: () => getRisk("/v1/data/universe", S.DataUniverse, undefined, true),
  getNewsCoverage: () => getRisk("/v1/data/news", S.NewsCoverage, undefined, true),
  getBaseline: () => getRisk("/v1/baseline", S.Baseline),
};
