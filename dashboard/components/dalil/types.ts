/** What /api/dalil returns: every text was written by our own templates on the server, never by Gemini. */
export type DalilAction = Record<string, unknown> & { intent: string; language?: "en" | "ar" };

/** The volatility group key as stored (shown as High / Medium / Low on the app's sequential scale). */
export type Light = "red" | "yellow" | "green";

/**
 * A structured copy of numbers already in the answer, for cards. Strings were formatted on the server and passed
 * the same number check as the text; `value` numbers are only bar lengths and are never shown as text.
 */
export type DalilVisual =
  | {
      kind: "ranking";
      order?: "most" | "least";
      date: string;
      total: string;
      rows: { rank: string; ticker: string; name: string | null; light: Light; group: string; volatility: string | null; value: number | null }[];
    }
  | {
      kind: "why";
      ticker: string;
      name: string | null;
      rank: string;
      total: string;
      light: Light;
      group: string;
      from_average: string;
      bars: { label: string; display: string; value: number }[];
    }
  | {
      kind: "rank_change";
      ticker: string;
      name: string | null;
      from_date: string;
      to_date: string;
      rank_from: string;
      rank_to: string;
      total: string;
      moved: "up" | "down" | "same";
      moved_label: string;
      bars: { label: string; display: string; value: number }[];
    }
  | {
      kind: "pva";
      date: string;
      total: string;
      rows: { ticker: string; name: string | null; predicted: string; actual: string; off: string; off_value: number }[];
    }
  | {
      kind: "companies";
      date: string;
      total: string;
      cards: { ticker: string; name: string | null; rank: string; light: Light; group: string; volatility: string | null; value: number | null; actual: string | null }[];
    }
  | {
      kind: "models";
      period: string;
      bars: { key: ModelKey; letter: string; label: string; value: number; display: string; early: boolean }[];
      baseline: { label: string; value: number; display: string };
      random: { label: string; value: number; display: string };
    }
  | {
      kind: "news_help";
      days: string;
      rows: { key: ModelKey; letter: string; label: string; mean: number; low: number; high: number; display: string; range: string }[];
    };

type ModelKey = "price" | "sentiment" | "analysis" | "newsOnly";

/** Cards that may widen past the message column in full screen (charts and side-by-side comparisons). */
export const WIDE_VISUALS: ReadonlySet<DalilVisual["kind"]> = new Set(["companies", "models", "news_help", "pva"]);

export type DalilAnswer = {
  status: "answer" | "not_found" | "refused" | "clarify" | "unavailable" | "limited" | "smalltalk";
  language: "en" | "ar";
  intent: string;
  text: string;
  understood: string[];
  points: string[];
  table: { head: string[]; rows: string[][] } | null;
  stories: { date: string; source: string; title: string; excerpt: string; url: string }[];
  notes: string[];
  sources: { label: string; href: string }[];
  buttons: { label: string; action: DalilAction }[];
  mascot: "idle" | "happy" | "error" | "greeting" | "confused";
  visual?: DalilVisual | null;
  /** Fixed replies: their id (never repeated twice in a row) and, for greetings, the same text with "{name}" that
   * the browser fills with the user's first name at most once. The name is never sent to the server. */
  talk?: { id: string | null; named: string | null } | null;
};

export type DalilReply = { answer: DalilAnswer; query: DalilAction | null; cached?: boolean };

export type DalilContext = { page: string; model: string | null; date: string | null; company: string | null };

export type Message =
  | { id: number; role: "user"; text: string; at: number }
  | { id: number; role: "dalil"; answer: DalilAnswer; at: number; chosen?: string };

export type Company = { ticker: string; nameEn: string; nameAr: string | null };

/** Prediction days per model (from the API), for the date chip: only real days can be picked. */
export type DalilCalendar = Partial<Record<"price" | "sentiment" | "analysis" | "newsOnly", string[]>>;

/** The signed-in user, for the avatar on their messages. */
export type DalilUser = { name: string | null; image: string | null };
