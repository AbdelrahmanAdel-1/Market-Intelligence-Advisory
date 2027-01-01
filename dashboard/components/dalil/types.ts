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
    };

export type DalilAnswer = {
  status: "answer" | "not_found" | "refused" | "clarify" | "unavailable" | "limited";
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
  mascot: "idle" | "happy" | "error";
  visual?: DalilVisual | null;
};

export type DalilReply = { answer: DalilAnswer; query: DalilAction | null; cached?: boolean };

export type DalilContext = { page: string; model: string | null; date: string | null; company: string | null };

export type Message =
  | { id: number; role: "user"; text: string; at: number }
  | { id: number; role: "dalil"; answer: DalilAnswer; at: number };

export type Company = { ticker: string; nameEn: string; nameAr: string | null };

/** Prediction days per model (from the API), for the date chip: only real days can be picked. */
export type DalilCalendar = Partial<Record<"price" | "sentiment" | "analysis" | "newsOnly", string[]>>;

/** The signed-in user, for the avatar on their messages. */
export type DalilUser = { name: string | null; image: string | null };
