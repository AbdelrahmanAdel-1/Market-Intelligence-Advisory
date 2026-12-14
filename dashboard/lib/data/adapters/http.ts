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

// ── walk-forward ranking results ─────────────────────────────────────────────
// Always served by the API (PostgreSQL), whatever DATA_SOURCE is: these are real results and
// have no mock. Failures carry a message prefix so the page can tell "API not running or too
// slow" from "API running but its database isn't" from "API answered something the schemas reject".
export const RESULTS_UNAVAILABLE = "RESULTS_API_UNAVAILABLE";
export const RESULTS_DATABASE = "RESULTS_API_DATABASE";
export const RESULTS_CONTRACT = "RESULTS_API_CONTRACT";

async function getResults<T extends z.ZodTypeAny>(pathname: string, schema: T): Promise<Envelope<z.infer<T>> | null> {
  const url = new URL(pathname, BASE);
  let res: Response;
  try {
    res = await fetch(url, { headers: { accept: "application/json" }, signal: AbortSignal.timeout(10_000) });
  } catch (err) {
    const timedOut = err instanceof Error && err.name === "TimeoutError";
    throw new Error(`${RESULTS_UNAVAILABLE}: ${timedOut ? `${url.origin} did not answer within 10 seconds` : `no response from ${url.origin}`}`);
  }
  if (res.status === 404) return null;
  if (res.status === 503) {
    // The API's own reason: database down, too slow, or its results tables missing.
    const detail = await res.json().then(
      (body: { detail?: unknown }) => (typeof body?.detail === "string" ? body.detail : ""),
      () => "",
    );
    throw new Error(`${RESULTS_DATABASE}: ${detail || "the API cannot read PostgreSQL"}`);
  }
  if (!res.ok) throw new Error(`GET ${url.pathname} failed: ${res.status} ${res.statusText}`);
  const parsed = S.envelope(schema).safeParse(await res.json());
  if (!parsed.success) {
    const where = parsed.error.issues.slice(0, 3).map((i) => i.path.join(".") || "(root)").join(", ");
    throw new Error(`${RESULTS_CONTRACT}: ${url.pathname} does not match lib/data/schemas.ts (${where})`);
  }
  return parsed.data as Envelope<z.infer<T>>;
}

export const httpResults = {
  getRankingResults: async () => {
    const env = await getResults("/v1/ranking-results", S.RankingResults);
    if (!env) throw new Error(`${RESULTS_CONTRACT}: /v1/ranking-results returned 404`);
    return env;
  },
  getRankingRound: (stage: S.RankingStage, round: number) =>
    getResults(`/v1/ranking-results/${stage}/rounds/${round}`, S.RankingRoundDetail),
  getRankedList: (stage: S.RankingStage, round: number, date: string) =>
    getResults(`/v1/ranking-results/${stage}/rounds/${round}/ranked-lists/${date}`, S.RankedList),
};

/** Which kind of results failure an error is (see the prefixes above). */
export function resultsErrorKind(err: unknown): "unavailable" | "database" | "contract" | "other" {
  const message = err instanceof Error ? err.message : String(err);
  if (message.includes(RESULTS_UNAVAILABLE)) return "unavailable";
  if (message.includes(RESULTS_DATABASE)) return "database";
  if (message.includes(RESULTS_CONTRACT)) return "contract";
  return "other";
}
