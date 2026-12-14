/**
 * ILLUSTRATIVE ranking models.
 *
 * Stand-ins for LambdaMART / ListNet: a linear scorer over cross-sectionally
 * standardised features. Linear ⇒ SHAP values are exact (w·z), so the explainability
 * views are internally consistent with the rankings and the backtest.
 * Weights are re-drawn per walk-forward fold to mimic re-training.
 */
import type { FeatureDef, ModelId } from "../../schemas";
import { rng } from "./rng";

export const FEATURES: FeatureDef[] = [
  // price
  { id: "mom_12_1", label: "Momentum 12–1m", group: "price", family: "momentum", description: "Return from 12 months to 1 month ago" },
  { id: "mom_3m", label: "Momentum 3m", group: "price", family: "momentum", description: "Return over the last 63 sessions" },
  { id: "mom_1m", label: "Momentum 1m", group: "price", family: "momentum", description: "Return over the last 21 sessions" },
  { id: "reversal_5d", label: "Reversal 5d", group: "price", family: "momentum", description: "Return over the last 5 sessions (short-term reversal)" },
  { id: "vol_20d", label: "Volatility 20d", group: "price", family: "risk", description: "Annualised volatility of daily returns, last 20 sessions" },
  { id: "beta_60d", label: "Beta 60d", group: "price", family: "risk", description: "Beta to the EGX30, last 60 sessions" },
  { id: "turnover_20d", label: "Turnover 20d", group: "price", family: "liquidity", description: "Average daily traded value relative to size" },
  { id: "size_log", label: "Size (log cap)", group: "price", family: "liquidity", description: "Log market capitalisation" },
  { id: "value_pb", label: "Price-to-book", group: "price", family: "liquidity", description: "Price-to-book ratio" },
  // news (PASS records only)
  { id: "sent_avg_20s", label: "Sentiment avg 20s", group: "news", family: "sentiment", description: "Confidence-weighted mean PASS sentiment, last 20 sessions" },
  { id: "sent_trend", label: "Sentiment trend", group: "news", family: "sentiment", description: "Last-20 average minus the prior-40 average" },
  { id: "sent_shock", label: "Sentiment shock", group: "news", family: "sentiment", description: "Last-5-session sentiment vs its 60-session norm (z)" },
  { id: "news_count_20s", label: "News count 20s", group: "news", family: "sentiment", description: "Number of PASS articles, last 20 sessions" },
  { id: "event_earnings", label: "Earnings events", group: "news", family: "events", description: "Signed count of earnings events, last 60 sessions" },
  { id: "event_financing", label: "Financing events", group: "news", family: "events", description: "Signed count of financing events, last 60 sessions" },
  { id: "event_transaction", label: "Transaction events", group: "news", family: "events", description: "Signed count of M&A / stake events, last 60 sessions" },
  { id: "event_regulatory", label: "Regulatory events", group: "news", family: "events", description: "Signed count of regulatory events, last 60 sessions" },
];
export const FEATURE_IDS = FEATURES.map((f) => f.id);
export const FEATURE_BY_ID = new Map(FEATURES.map((f) => [f.id, f]));
export const PRICE_FEATURES = FEATURES.filter((f) => f.group === "price").map((f) => f.id);
export const NEWS_FEATURES = FEATURES.filter((f) => f.group === "news").map((f) => f.id);

export type Weights = Record<string, number>;

const BASE_PRICE: Weights = {
  mom_12_1: 0.3,
  mom_3m: 0.18,
  mom_1m: 0.05,
  reversal_5d: -0.03,
  vol_20d: -0.02,
  beta_60d: 0.05,
  turnover_20d: 0.03,
  size_log: -0.03,
  value_pb: -0.07,
};
const BASE_NEWS: Weights = {
  sent_avg_20s: 0.2,
  sent_trend: 0.1,
  sent_shock: 0.12,
  news_count_20s: 0.03,
  event_earnings: 0.07,
  event_financing: 0.03,
  event_transaction: 0.04,
  event_regulatory: 0.02,
};

export const ABLATION_GROUPS: { id: string; label: string; kind: "price" | "news"; features: string[] }[] = [
  { id: "news_all", label: "All news features", kind: "news", features: NEWS_FEATURES },
  { id: "sentiment", label: "Sentiment (avg, trend, shock, count)", kind: "news", features: ["sent_avg_20s", "sent_trend", "sent_shock", "news_count_20s"] },
  { id: "events", label: "Event features", kind: "news", features: ["event_earnings", "event_financing", "event_transaction", "event_regulatory"] },
  { id: "momentum", label: "Momentum", kind: "price", features: ["mom_12_1", "mom_3m", "mom_1m", "reversal_5d"] },
  { id: "risk", label: "Risk (volatility, beta)", kind: "price", features: ["vol_20d", "beta_60d"] },
  { id: "liquidity", label: "Size, value & liquidity", kind: "price", features: ["turnover_20d", "size_log", "value_pb"] },
];

export type Variant = "quant" | "news";

const cache = new Map<string, Weights>();

/** Weights for a model/variant in a walk-forward fold (0 = training fit). */
export function weightsFor(model: ModelId, variant: Variant, fold: number, drop: string[] = []): Weights {
  const key = `${model}|${variant}|${fold}|${drop.join(",")}`;
  const hit = cache.get(key);
  if (hit) return hit;
  const r = rng("weights", model, fold);
  const modelTilt = rng("model-tilt", model);
  const out: Weights = {};
  const shrink = variant === "news" ? 0.92 : 1; // price weights share variance with news in the joint model
  for (const [f, w] of Object.entries(BASE_PRICE)) {
    out[f] = w * shrink * (1 + 0.15 * r.normal()) * (model === "listnet" ? 1 + 0.2 * modelTilt.normal() : 1);
  }
  for (const [f, w] of Object.entries(BASE_NEWS)) {
    const v = w * (1 + 0.18 * r.normal()) * (model === "listnet" ? 0.85 + 0.2 * modelTilt.normal() : 1);
    out[f] = variant === "news" ? v : 0;
  }
  for (const f of drop) out[f] = 0;
  cache.set(key, out);
  return out;
}

export const MODEL_LABELS: Record<ModelId, string> = { lambdamart: "LambdaMART", listnet: "ListNet" };

/** Map a raw linear score to a 0–1 display score. */
export const displayScore = (raw: number) => 1 / (1 + Math.exp(-2 * raw));
