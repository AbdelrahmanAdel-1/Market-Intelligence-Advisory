/**
 * Plain language for text that comes from saved research outputs (guardrail notes, reason labels, jump-rate
 * conditions, explanation groups). The stored data keeps its technical names; only what the page shows is
 * reworded, following docs/glossary.md. Technical names stay in [data-technical] sections and on the Data page.
 */
const RULES: [RegExp, string | ((m: string) => string)][] = [
  [/\s*\((?:Laya|JAIS|LLM|JAIS LLM)\)/g, ""],
  [/\bLaya and the LLM\b/g, "The tone and event readings"],
  [/\bthe JAIS LLM\b/g, "the AI"],
  [/\bThe JAIS LLM\b/g, "The AI"],
  [/\bLaya's combining methods\b/g, "The tone methods"],
  [/\bLaya's methods\b/g, "The tone methods"],
  [/\bLaya's\b/g, "the tone reading's"],
  [/\bLaya\b/g, "the tone reading"],
  [/\bJAIS events?\b/g, "news events"],
  [/\bJAIS\b/g, "the AI"],
  [/\bAny LLM event\b/g, "Any news event"],
  [/\bLLM risk signal\b/g, "News-event risk signal"],
  [/\bLLM events?\b/g, (m) => (m.endsWith("s") ? "news events" : "news event")],
  [/\bthe LLM extraction step\b/g, "the AI event step"],
  [/\bthe LLM step\b/g, "the AI event step"],
  [/\bLow LLM confidence\b/g, "Low AI confidence"],
  [/\bThe LLM\b/g, "The AI"],
  [/\bthe LLM\b/g, "the AI"],
  [/\bLLM\b/g, "AI"],
];

/** Reword one text; sentences that now start with a lower-case reading get a capital. */
export function plain(text: string): string {
  let s = text;
  for (const [re, to] of RULES) s = typeof to === "string" ? s.replace(re, to) : s.replace(re, to);
  return s.replace(/(^|[.!?]\s+|·\s+)(the (?:tone reading|AI))/g, (_m, pre: string, w: string) => pre + w[0].toUpperCase() + w.slice(1));
}

/** Keys whose values are identifiers or technical references, never reworded. */
const KEEP = new Set(["sources", "source", "file", "path", "id", "key", "code", "kind", "contract", "version", "url", "href", "eventModel", "runId", "configVersion"]);

/** Reword every display string of an API payload (values only, never keys). */
export function plainDeep<T>(value: T, key?: string): T {
  if (key && KEEP.has(key)) return value;
  if (typeof value === "string") return (/\b(Laya|JAIS|LLM)\b/.test(value) ? plain(value) : value) as T;
  if (Array.isArray(value)) return value.map((v) => plainDeep(v)) as T;
  if (value && typeof value === "object") {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(value)) out[k] = plainDeep(v, k);
    return out as T;
  }
  return value;
}
