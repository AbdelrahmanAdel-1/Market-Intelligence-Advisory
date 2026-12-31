/**
 * The risk models, named once for the whole app: always show `label`, never a shortened name.
 * "News analysis" means both parts of the NLP layer: Laya tone and LLM events. Inputs say what each model learns from; status
 * says whether it is in use or tested only. All four are trained the same way (same companies, days, schedule and score).
 */
export type ModelKey = "price" | "sentiment" | "analysis" | "newsOnly";
export type ChallengerKey = Exclude<ModelKey, "price">;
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
  /** The question its comparison with the price model answers. */
  question: string;
  /** What it adds to, or uses instead of, the price model, for "Adding … moved 3 companies". */
  adds: string;
};

export const MODELS: Record<ModelKey, ModelInfo> = {
  price: {
    key: "price", label: "Price model", hint: "Past prices only", inputs: ["prices"], status: "live",
    about: "Ranks the 15 companies by expected volatility from past prices and trading alone. This is the model in use.",
    question: "How well do prices alone rank risk?", adds: "nothing",
  },
  sentiment: {
    key: "sentiment", label: "Price + sentiment model", hint: "Prices plus news tone (Laya)", inputs: ["prices", "tone"], status: "tested",
    about: "The price model plus six measures of how positive or negative each company's news sounds, from Laya.",
    question: "Does the tone of the news add what prices miss?", adds: "the news tone",
  },
  analysis: {
    key: "analysis", label: "Price + news analysis model", hint: "Prices plus news tone and events (Laya + LLM)", inputs: ["prices", "tone", "events"], status: "tested",
    about: "The price model plus the full news analysis: six measures of news tone from Laya and four measures of the events the JAIS LLM found in approved articles over the last 20 sessions (how many, how many still pending, how many strongly negative, and their tone).",
    question: "Do news events add what prices miss?", adds: "the news tone and events",
  },
  newsOnly: {
    key: "newsOnly", label: "News analysis model", hint: "News tone and events, no prices", inputs: ["events", "tone"], status: "tested",
    about: "Ranks from the news alone, with no price data: the same six tone measures and four event measures. Shows how much the news knows on its own.",
    question: "How much does the news know on its own?", adds: "news alone instead of prices",
  },
};

export const MODEL_ORDER: ModelKey[] = ["price", "sentiment", "analysis", "newsOnly"];
export const CHALLENGERS: ChallengerKey[] = ["sentiment", "analysis", "newsOnly"];

export const INPUT_LABEL: Record<ModelInput, string> = { prices: "Prices", tone: "News tone", events: "News events" };
export const STATUS_LABEL: Record<ModelStatus, string> = { live: "In use", tested: "Tested", waiting: "Not trained yet" };

/** URL value → model; the old `news` value still opens the sentiment model. */
export function modelFromParam(v: string | string[] | undefined): ModelKey {
  const s = Array.isArray(v) ? v[0] : v;
  if (s === "news" || s === "sentiment") return "sentiment";
  if (s === "analysis") return "analysis";
  if (s === "news-only") return "newsOnly";
  return "price";
}
export const MODEL_PARAM: Record<ModelKey, string | null> = { price: null, sentiment: "sentiment", analysis: "analysis", newsOnly: "news-only" };

/** URL value → the model compared with the price model (sentiment when none or the price model is asked for). */
export function challengerFromParam(v: string | string[] | undefined): ChallengerKey {
  const m = modelFromParam(v);
  return m === "price" ? "sentiment" : m;
}

/** Shown wherever unseen-test results appear: the unseen period is short. */
export const UNSEEN_NOTE = "42 test days contain only about 2 independent 20-session windows, so treat these intervals as approximate.";

/** The wording for news models that do not beat the price model. */
export const NO_EVIDENCE = "no evidence of improvement in this test period";
