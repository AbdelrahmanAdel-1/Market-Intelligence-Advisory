/** What /api/dalil returns: every text was written by our own templates on the server, never by Gemini. */
export type DalilAction = Record<string, unknown> & { intent: string; language?: "en" | "ar" };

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
};

export type DalilReply = { answer: DalilAnswer; query: DalilAction | null; cached?: boolean };

export type DalilContext = { page: string; model: string | null; date: string | null; company: string | null };

export type Message =
  | { id: number; role: "user"; text: string }
  | { id: number; role: "dalil"; answer: DalilAnswer };
