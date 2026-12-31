/**
 * Public data API — the ONLY module pages and components import data from.
 *
 * Every function reads the project's FastAPI service (PostgreSQL and the saved research
 * outputs). Nothing is cached: a newly loaded run, or an API that was just started, shows on
 * the next request. Expected failures (API down, database down, nothing loaded) come back as
 * values, so a page can say what to start or load.
 */
import "server-only";
import { httpCompanies, httpNews, httpRisk, type ChallengerModel, type ExplainedModel } from "./adapters/http";
import type { FeedQuery } from "./schemas";

// Daily volatility ranking: real results from PostgreSQL.
export async function getRiskSummary(model: ExplainedModel = "price") {
  return httpRisk.getRiskSummary(model);
}

export async function getRiskScorecard(model: ExplainedModel = "price") {
  return httpRisk.getRiskScorecard(model);
}

export async function getRiskDay(date: string, model: ExplainedModel = "price") {
  return httpRisk.getRiskDay(date, model);
}

// The four models side by side: each model's own dates, its full ranking history, and what happened.
export async function getModels() {
  return httpRisk.getModels();
}

export async function getModelHistory(model: ExplainedModel) {
  return httpRisk.getModelHistory(model);
}

/** Why one company's score and rank changed between two prediction days (exact Ridge parts). */
export async function getRankChange(model: ExplainedModel, company: string, from?: string, to?: string) {
  return httpRisk.getRankChange(model, company, from, to);
}

export async function getWeeklyVolatility() {
  return httpRisk.getWeeklyVolatility();
}

export async function getRiskExplanation(date: string, model: ExplainedModel = "price") {
  return httpRisk.getRiskExplanation(date, model);
}

// News analysis: real research and Laya sentiment, LLM events labelled per block. Always from the API.
export async function getNewsAnalysis() {
  return httpNews.getNewsAnalysis();
}

export async function getNewsCompany(ticker: string) {
  return httpNews.getNewsCompany(ticker);
}

export async function getNewsMarket() {
  return httpNews.getNewsMarket();
}

export async function getNewsValue() {
  return httpNews.getNewsValue();
}

export async function getNewsContext(date: string) {
  return httpNews.getNewsContext(date);
}

export async function getModelCompare(model: ChallengerModel = "sentiment") {
  return httpNews.getModelCompare(model);
}

export async function getModelCompareDay(date: string, model: ChallengerModel = "sentiment") {
  return httpNews.getModelCompareDay(date, model);
}

export async function getGuardrails() {
  return httpNews.getGuardrails();
}

export async function getNewsFeed(query: FeedQuery) {
  return httpNews.getNewsFeed(query);
}

// POC companies: real names, prices, model ranks and Laya tone. Always from the API, not cached.
export async function listPocCompanies() {
  return httpCompanies.listPocCompanies();
}

export async function getPocDaily() {
  return httpCompanies.getPocDaily();
}

export async function getPocCompany(ticker: string) {
  return httpCompanies.getPocCompany(ticker);
}

// Data & universe: live database counts, index membership and news coverage.
export async function getDataSummary() {
  return httpCompanies.getDataSummary();
}

export async function getDataUniverse() {
  return httpCompanies.getDataUniverse();
}

export async function getNewsCoverage() {
  return httpCompanies.getNewsCoverage();
}

// Naive baseline and interval sensitivity: a reference rule for the four models, not a model.
export async function getBaseline() {
  return httpCompanies.getBaseline();
}

export type * from "./schemas";
export type { ChallengerModel, ExplainedModel } from "./adapters/http";
export type { Envelope } from "./adapters/http";
