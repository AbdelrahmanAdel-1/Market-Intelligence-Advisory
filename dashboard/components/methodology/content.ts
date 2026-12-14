/**
 * Methodology copy, taken from docs/Market_Intelligence_Advisory_End_to_End_Overview.md
 * (§03 rules, §04 worked example, final results). Kept as data so the page stays layout only.
 */

export const RULES = [
  { n: "01", title: "Test on the past as it was", body: "Each rebalance uses the EGX30 and EGX100 members of that review date, never today’s list.", protects: "survivorship bias" },
  { n: "02", title: "One identity per security", body: "Every price row and article is resolved to an ISIN in the Security Master; tickers and names alone are never trusted.", protects: "joining data to the wrong company" },
  { n: "03", title: "No look-ahead, anywhere", body: "Each article goes to the first EGX session after publication. LLM jurors see masked company names; results are split at each model’s training cutoff.", protects: "using information not yet available" },
  { n: "04", title: "Sentiment belongs to a company", body: "Every label is for an article–company pair. A rise in iron-ore prices can help a miner and hurt a steel producer in the same article.", protects: "one label for mixed news" },
  { n: "05", title: "Tone and events are separate signals", body: "Laya measures sentiment; Qwen extracts event, scope, direction, horizon and evidence. In Paper 1 the two readings disagreed 53.5% of the time.", protects: "sentiment-only blind spots" },
  { n: "06", title: "Dynamics are computed, not predicted", body: "Sentiment average, trend and shock (Paper 2) are built at Level 2 from records over time; windows are tested on EGX data.", protects: "borrowed US settings" },
  { n: "07", title: "Humans anchor, LLMs scale", body: "An LLM jury labels the corpus; a locked human gold sample measures it. No model is scored on labels it helped produce.", protects: "grading models with their own errors" },
  { n: "08", title: "Gaps stay gaps", body: "Missing prices are not filled, doubtful records are withheld rather than set to Neutral, and no news is not neutral news.", protects: "fake data that looks real" },
] as const;

export const LEVELS = [
  { level: "Level 1", name: "Correctness", question: "Are the extracted labels right?", how: "Against a locked, human-labelled gold sample of 500 article–company pairs.", href: "/nlp-quality", link: "NLP quality" },
  { level: "Level 2", name: "Coverage", question: "Is there enough news?", how: "Enough articles per company to build stable features over time; no news is kept distinct from neutral news.", href: "/data-universe", link: "Data & universe" },
  { level: "Level 3", name: "Usefulness", question: "Does news improve ranking?", how: "News features must beat a quant-only baseline on unseen periods, and the portfolio is compared with the EGX30.", href: "/model-comparison", link: "Model comparison" },
] as const;

export const EXAMPLE = {
  ar: "ارتفعت أرباح شركة الأفق للصناعات بنسبة ٢٠٪ في الربع الثالث، بينما تراجعت مبيعات منافستها شركة الدلتا.",
  en: "Al-Ofoq Industries’ profits rose 20% in Q3, while sales at its competitor Delta fell.",
  published: "Wed 4 Nov 2026, 16:10 Cairo time",
};

export type StepLayer = "data" | "nlp" | "research";

export const STEPS: { stage: string; layer: StepLayer; what: string; result: string; route?: "PASS" }[] = [
  { stage: "Ingest and time-stamp", layer: "data", what: "Store the article, its source and a time-zone-aware publication time.", result: "Published after the 14:30 close, so it affects the next session: Thu 5 Nov." },
  { stage: "Identify targets", layer: "nlp", what: "Find each affected company and resolve it in the Security Master.", result: "Two pairs: Al-Ofoq (the target) and Delta (its competitor)." },
  { stage: "Level 1 · Laya", layer: "nlp", what: "Score sentiment toward each target company.", result: "0.71 positive, 0.22 neutral, 0.07 negative: positive for Al-Ofoq. Negative for Delta." },
  { stage: "Level 1 · Qwen", layer: "nlp", what: "Extract event, affected subject, direction, horizon and evidence.", result: "Earnings, firm level, positive, short term, with verbatim evidence." },
  { stage: "Guardrails G1–G8", layer: "nlp", what: "Check schema, target, evidence, model conflict, financial logic, confidence, timing and duplicates.", result: "All gates passed; calibrated confidence 0.88 is at or above τ.", route: "PASS" },
  { stage: "Level 2 · Features", layer: "research", what: "Add the PASS record to the company’s history and join it with same-session price features.", result: "Al-Ofoq’s sentiment average, trend, shock and event count update for 5 Nov." },
  { stage: "Level 3 · Rank", layer: "research", what: "At the next rebalance, score every EGX100 member of that date.", result: "Al-Ofoq rises only if the news features carry weight." },
  { stage: "Backtest", layer: "research", what: "Hold the top-K stocks until the next rebalance and record the return.", result: "Compared with the EGX30 and the quant-only portfolio." },
];

export const CHOICES = [
  { decision: "Historical universe", choice: "Reverse and forward replay of official index reviews", why: "No archive of past constituent lists exists; counts are reported as found, not forced." },
  { decision: "Sentiment model", choice: "Laya Multilingual (322M)", why: "Gives class probabilities directly, so scores can be calibrated and averaged over time. Challenger: an Arabic BERT." },
  { decision: "Event extraction", choice: "Qwen3-8B", why: "Reads mixed results, transactions and financing news that tone misses. SILMA-9B is the main challenger; Gemma underperformed." },
  { decision: "Labelling method", choice: "Three-family LLM jury and a 500-pair human gold sample", why: "No labelled Arabic financial news exists; research supports LLM labels only when checked against humans." },
  { decision: "Ranking model", choice: "Learning-to-rank (LambdaMART, ListNet)", why: "The task is ordering stocks at each date, not predicting one stock’s move." },
  { decision: "Benchmarks", choice: "EGX30 index and a quant-only model", why: "Separates “does it beat the market?” from “is it the news that helps?”" },
] as const;
