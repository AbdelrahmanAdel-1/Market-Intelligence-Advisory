/**
 * Public data API — the ONLY module pages and components import data from.
 *
 * Swapping the backend = changing `DATA_SOURCE` (mock | http). Nothing else changes:
 * both adapters implement DataSource and return schema-valid envelopes.
 *
 * Every function is a cached server function (`"use cache"`); arguments are part of the
 * cache key, so read searchParams in the page and pass plain values in.
 */
import "server-only";
import { cacheLife } from "next/cache";
import { httpRisk, httpSource } from "./adapters/http";
import { mockSource } from "./adapters/mock";
import type { ArticleQuery, ModelId, PeriodId } from "./schemas";
import type { DataSource } from "./source";

const source: DataSource = process.env.DATA_SOURCE === "http" ? httpSource : mockSource;

export async function getMeta() {
  "use cache";
  cacheLife("hours");
  return source.getMeta();
}

export async function searchArticles(query: ArticleQuery) {
  "use cache";
  cacheLife("hours");
  return source.searchArticles(query);
}

export async function getArticle(id: string) {
  "use cache";
  cacheLife("hours");
  return source.getArticle(id);
}

export async function listCompanies() {
  "use cache";
  cacheLife("hours");
  return source.listCompanies();
}

export async function getCompany(ticker: string) {
  "use cache";
  cacheLife("hours");
  return source.getCompany(ticker);
}

export async function getCompanyTimeseries(ticker: string) {
  "use cache";
  cacheLife("hours");
  return source.getCompanyTimeseries(ticker);
}

export async function getOverview(asOf: string, model: ModelId, k: number) {
  "use cache";
  cacheLife("hours");
  return source.getOverview(asOf, model, k);
}

export async function getRankings(asOf: string, model: ModelId, k: number) {
  "use cache";
  cacheLife("hours");
  return source.getRankings({ asOf, model, k });
}

export async function getBacktest(period: PeriodId, model: ModelId, k: number) {
  "use cache";
  cacheLife("hours");
  return source.getBacktest({ period, model, k });
}

export async function getRankMovers(asOf: string, model: ModelId, k: number, limit = 12) {
  "use cache";
  cacheLife("hours");
  return source.getRankMovers({ asOf, model, k, limit });
}

export async function getExplainability(model: ModelId, measure: "shap" | "gain") {
  "use cache";
  cacheLife("hours");
  return source.getExplainability(model, measure);
}

export async function getShapWaterfall(ticker: string, asOf: string, model: ModelId) {
  "use cache";
  cacheLife("hours");
  return source.getShapWaterfall(ticker, asOf, model);
}

export async function getNlpQuality() {
  "use cache";
  cacheLife("hours");
  return source.getNlpQuality();
}

export async function getWatchSummaries(asOf: string, model: ModelId) {
  "use cache";
  cacheLife("hours");
  return source.getWatchSummaries(asOf, model);
}

export async function getUniverse() {
  "use cache";
  cacheLife("hours");
  return source.getUniverse();
}

export async function getCoverage() {
  "use cache";
  cacheLife("hours");
  return source.getCoverage();
}

export async function getDataQuality() {
  "use cache";
  cacheLife("hours");
  return source.getDataQuality();
}

// Daily risk ranking: real results, always from the API (PostgreSQL) whatever DATA_SOURCE is.
// Not cached: a newly loaded run, or an API that was just started, shows on the next request.
export async function getRiskSummary() {
  return httpRisk.getRiskSummary();
}

export async function getRiskDay(date: string) {
  return httpRisk.getRiskDay(date);
}

export async function getRiskExplanation(date: string) {
  return httpRisk.getRiskExplanation(date);
}

export type * from "./schemas";
export type { Envelope } from "./source";
