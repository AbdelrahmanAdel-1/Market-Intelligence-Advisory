/**
 * The risk models, named once for the whole app: always show `label`, never a shortened name.
 * "News analysis" means both parts of the NLP layer: Laya tone and LLM events. Inputs say what each model learns from; status
 * says whether its results exist yet. The two LLM models wait for the real event output.
 */
export type ModelKey = "price" | "sentiment" | "analysis" | "newsOnly";
export type ModelInput = "prices" | "tone" | "events";
export type ModelStatus = "live" | "tested" | "waiting";

export type ModelInfo = {
  key: ModelKey;
  /** The model's one name, used on every page. */
  label: string;
  /** What it learns from, in a few words. */
  hint: string;
  inputs: ModelInput[];
  status: ModelStatus;
  about: string;
};

export const MODELS: Record<ModelKey, ModelInfo> = {
  price: {
    key: "price", label: "Price model", hint: "Past prices only", inputs: ["prices"], status: "live",
    about: "Ranks the 15 companies by expected volatility from past prices and trading alone. This is the model in use.",
  },
  sentiment: {
    key: "sentiment", label: "Price + sentiment model", hint: "Prices plus news tone (Laya)", inputs: ["prices", "tone"], status: "tested",
    about: "The price model plus six measures of how positive or negative each company's news sounds, from Laya.",
  },
  analysis: {
    key: "analysis", label: "Price + news analysis model", hint: "Prices plus news tone and events (Laya + LLM)", inputs: ["prices", "tone", "events"], status: "waiting",
    about: "The price model plus the full news analysis: the tone of the news from Laya and what it reports from the LLM (earnings, dividends, capital changes and other events, with their status and direction).",
  },
  newsOnly: {
    key: "newsOnly", label: "News analysis model", hint: "News tone and events, no prices", inputs: ["events", "tone"], status: "waiting",
    about: "Ranks from the news alone, events and tone, with no price data: shows how much the news knows on its own.",
  },
};

export const MODEL_ORDER: ModelKey[] = ["price", "sentiment", "analysis", "newsOnly"];

export const INPUT_LABEL: Record<ModelInput, string> = { prices: "Prices", tone: "News tone", events: "News events" };
export const STATUS_LABEL: Record<ModelStatus, string> = { live: "In use", tested: "Tested", waiting: "Waiting for LLM output" };

/** URL value → model; the old `news` value still opens the sentiment model. */
export function modelFromParam(v: string | string[] | undefined): ModelKey {
  const s = Array.isArray(v) ? v[0] : v;
  if (s === "news" || s === "sentiment") return "sentiment";
  if (s === "analysis") return "analysis";
  if (s === "news-only") return "newsOnly";
  return "price";
}
export const MODEL_PARAM: Record<ModelKey, string | null> = { price: null, sentiment: "sentiment", analysis: "analysis", newsOnly: "news-only" };
