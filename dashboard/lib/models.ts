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
  /** The model's letter: A, B, C or D. Always shown with its colour and label, never colour alone. */
  letter: "A" | "B" | "C" | "D";
  /** The model's one short label, used on every page beside its letter. */
  label: string;
  /** For sentences: "model A (price)". */
  name: string;
  /** B, C and D are early research; A is the reference ranking. */
  early: boolean;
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
    key: "price", letter: "A", label: "Price", name: "model A (price)", early: false, hint: "Past prices only", inputs: ["prices"], status: "live",
    about: "Ranks the 15 companies by expected volatility from past prices and trading alone. It is the reference the other three are compared with.",
    question: "How well do prices alone rank risk?", adds: "nothing",
  },
  sentiment: {
    key: "sentiment", letter: "B", label: "Price + news tone", name: "model B (price + news tone)", early: true, hint: "Prices plus how positive or negative the news sounds", inputs: ["prices", "tone"], status: "tested",
    about: "The price model plus six measures of how positive or negative each company's news sounds, as scored by an AI model.",
    question: "Does the tone of the news add what prices miss?", adds: "the news tone",
  },
  analysis: {
    key: "analysis", letter: "C", label: "Price + news events", name: "model C (price + news events)", early: true, hint: "Prices plus news tone and the business events found in the news", inputs: ["prices", "tone", "events"], status: "tested",
    about: "The price model plus the full AI reading of the news: six measures of news tone and four measures of the business events an AI language model found in approved articles over the last 20 trading days (how many, how many still pending, how many strongly negative, and their tone).",
    question: "Do news events add what prices miss?", adds: "the news tone and events",
  },
  newsOnly: {
    key: "newsOnly", letter: "D", label: "News only", name: "model D (news only)", early: true, hint: "News tone and events, no prices", inputs: ["events", "tone"], status: "tested",
    about: "Ranks from the news alone, with no price data: the same six tone measures and four event measures. Shows how much the news knows on its own.",
    question: "How much does the news know on its own?", adds: "news alone instead of prices",
  },
};

export const MODEL_ORDER: ModelKey[] = ["price", "sentiment", "analysis", "newsOnly"];
export const CHALLENGERS: ChallengerKey[] = ["sentiment", "analysis", "newsOnly"];

export const INPUT_LABEL: Record<ModelInput, string> = { prices: "Prices", tone: "News tone", events: "News events" };
export const STATUS_LABEL: Record<ModelStatus, string> = { live: "Reference", tested: "Early research", waiting: "Not trained yet" };

/** One colour per model across the app (CSS variables in globals.css, validated for both themes). */
export const MODEL_COLOR: Record<ModelKey, string> = {
  price: "var(--model-a)", sentiment: "var(--model-b)", analysis: "var(--model-c)", newsOnly: "var(--model-d)",
};
/** The naive baseline and random order are references, drawn in neutral greys and never in the model switch. */
export const BASELINE_COLOR = "var(--series-bench)";

/** The study is historical: every result belongs to this window. */
export const STUDY_LABEL = "Historical study, Aug 2021 to Jul 2022";

export const PERIOD_LABEL = { development: "Development", final_test: "Unseen test" } as const;
export const OUTSIDE_LABEL = "Outside both test periods";

/** URL value → model; the old `news` value still opens the sentiment model. */
export function modelFromParam(v: string | string[] | undefined): ModelKey {
  const s = (Array.isArray(v) ? v[0] : v)?.toLowerCase();
  if (s === "news" || s === "sentiment" || s === "b") return "sentiment";
  if (s === "analysis" || s === "c") return "analysis";
  if (s === "news-only" || s === "newsonly" || s === "d") return "newsOnly";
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
