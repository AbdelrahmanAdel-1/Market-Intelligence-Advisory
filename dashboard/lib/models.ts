/**
 * The risk models, named once for the whole app: always show `label`, never a shortened name.
 * "News analysis" means both parts of the NLP layer: Laya tone and LLM events. Inputs say what each model learns from; status
 * says whether it is in use or tested only. All four are trained the same way (same companies, days, schedule and score).
 */
import { currentLocale } from "@/lib/locale";
import { INPUT_LABEL_AR, MODELS_AR, PERIOD_LABEL_AR, STATUS_LABEL_AR, TEXT_AR } from "@/i18n/data-ar";

/** A table that reads in the app language at the moment it is used (server: this request; browser: the page). */
function byLocale<T extends object>(en: T, ar: () => T): T {
  let cached: T | null = null;
  const pick = () => (currentLocale() === "ar" ? (cached ??= ar()) : en);
  return new Proxy(en, {
    get: (_, k) => Reflect.get(pick(), k),
    has: (_, k) => Reflect.has(pick(), k),
    ownKeys: () => Reflect.ownKeys(pick()),
    getOwnPropertyDescriptor: (_, k) => Reflect.getOwnPropertyDescriptor(pick(), k),
  });
}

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

const MODELS_EN: Record<ModelKey, ModelInfo> = {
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

const MODEL_KEYS: ModelKey[] = ["price", "sentiment", "analysis", "newsOnly"];
export const MODEL_ORDER: ModelKey[] = MODEL_KEYS;
export const CHALLENGERS: ChallengerKey[] = ["sentiment", "analysis", "newsOnly"];

/** Each model in the app language: an Arabic page reads the Arabic texts (i18n/data-ar.ts), keys and letters stay the same. */
export const MODELS: Record<ModelKey, ModelInfo> = byLocale(MODELS_EN, () => Object.fromEntries(MODEL_KEYS.map((k) => [k, { ...MODELS_EN[k], ...MODELS_AR[k] }])) as Record<ModelKey, ModelInfo>);

export const INPUT_LABEL: Record<ModelInput, string> = byLocale({ prices: "Prices", tone: "News tone", events: "News events" }, () => INPUT_LABEL_AR);
export const STATUS_LABEL: Record<ModelStatus, string> = byLocale({ live: "Reference", tested: "Early research", waiting: "Not trained yet" }, () => STATUS_LABEL_AR);

/** One colour per model across the app (CSS variables in globals.css, validated for both themes). */
export const MODEL_COLOR: Record<ModelKey, string> = {
  price: "var(--model-a)", sentiment: "var(--model-b)", analysis: "var(--model-c)", newsOnly: "var(--model-d)",
};
/** The naive baseline and random order are references, drawn in neutral greys and never in the model switch. */
export const BASELINE_COLOR = "var(--series-bench)";

/** The study is historical: every result belongs to this window. */
export const studyLabel = () => (currentLocale() === "ar" ? TEXT_AR.study : "Historical study, Aug 2021 to Jul 2022");

export const PERIOD_LABEL: { development: string; final_test: string } = byLocale({ development: "Development", final_test: "Unseen test" }, () => PERIOD_LABEL_AR);
export const outsideLabel = () => (currentLocale() === "ar" ? TEXT_AR.outside : "Outside both test periods");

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
export const unseenNote = () => (currentLocale() === "ar" ? TEXT_AR.unseen : "42 test days contain only about 2 independent 20-session windows, so treat these intervals as approximate.");

/** The wording for news models that do not beat the price model. */
export const noEvidence = () => (currentLocale() === "ar" ? TEXT_AR.noEvidence : "no evidence of improvement in this test period");
