/**
 * Company comparison: which companies are compared (?companies=AAA,BBB[,CCC]), how each one is drawn, and the
 * short summary of the main differences, written by fixed rules from real values (never by a language model).
 */
import { num, pct } from "@/lib/format";

export const MAX_COMPARE = 3;

/** One colour, line style and marker per position, so identity never rests on colour alone. */
export const COMPANY_STYLE = [
  { color: "var(--co-1)", dash: undefined, mark: "solid line" },
  { color: "var(--co-2)", dash: "6 3", mark: "dashed line" },
  { color: "var(--co-3)", dash: "2 3", mark: "dotted line" },
] as const;

/** Unique, known tickers from ?companies= (comma separated, at most 3), keeping the order given. */
export function parseCompanies(raw: string | string[] | undefined, known: string[]): string[] {
  const value = Array.isArray(raw) ? raw.join(",") : (raw ?? "");
  const out: string[] = [];
  for (const t of value.split(",").map((s) => s.trim().toUpperCase())) {
    if (t && known.includes(t) && !out.includes(t)) out.push(t);
    if (out.length === MAX_COMPARE) break;
  }
  return out;
}

const list = (items: string[]) => (items.length <= 2 ? items.join(" and ") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`);
const mean = (v: number[]) => (v.length ? v.reduce((a, b) => a + b, 0) / v.length : null);

export type CompareFacts = {
  letter: string;
  day: string;
  companies: number;
  tickers: string[];
  /** Place of each company on the selected day (null: no prediction). */
  placeToday: (number | null)[];
  /** Places over the model's prediction days, per company, aligned by day. */
  places: (number | null)[][];
  /** Weekly actual volatility per company (null weeks skipped). */
  weekly: (number | null)[][];
  /** Price change over the aligned sessions, per company (null: not enough prices). */
  priceChange: (number | null)[];
  priceFrom: string;
  priceTo: string;
  /** Sessions with at least one article, and average net tone on those sessions. */
  newsDays: number[];
  sessions: number;
  tone: (number | null)[];
  /** The factor whose effect differs most between the companies on the selected day. */
  driver: { label: string; pushes: number[] } | null;
};

export function summarise(f: CompareFacts): string[] {
  const out: string[] = [];
  const t = f.tickers;
  const today = t.map((tk, i) => ({ tk, p: f.placeToday[i] })).filter((x): x is { tk: string; p: number } => x.p != null).sort((a, b) => a.p - b.p);
  if (today.length >= 2) {
    out.push(`On ${f.day}, model ${f.letter} places ${list(today.map((x) => `${x.tk} ${x.p}`))} of ${f.companies}: it expects ${today[0].tk} to move the most of these.`);
  }

  const days = f.places[0]?.length ?? 0;
  const avg = t.map((tk, i) => ({ tk, a: mean(f.places[i].filter((v): v is number => v != null)) })).filter((x): x is { tk: string; a: number } => x.a != null);
  if (t.length === 2 && days) {
    let above = 0;
    let both = 0;
    for (let d = 0; d < days; d++) {
      const a = f.places[0][d];
      const b = f.places[1][d];
      if (a == null || b == null) continue;
      both++;
      if (a < b) above++;
    }
    if (both) out.push(`Over model ${f.letter}'s ${both} prediction days, ${t[0]} was placed above ${t[1]} on ${pct(above / both, 0)} of them (average place ${list(avg.map((x) => `${x.tk} ${num(x.a, 1)}`))}).`);
  } else if (avg.length >= 2) {
    out.push(`Average place over model ${f.letter}'s ${days} prediction days: ${list([...avg].sort((a, b) => a.a - b.a).map((x) => `${x.tk} ${num(x.a, 1)}`))}.`);
  }

  const vol = t.map((tk, i) => ({ tk, v: mean(f.weekly[i].filter((v): v is number => v != null)) })).filter((x): x is { tk: string; v: number } => x.v != null).sort((a, b) => b.v - a.v);
  if (vol.length >= 2) {
    out.push(`What actually happened: ${vol[0].tk} moved the most, with a typical weekly volatility of ${pct(vol[0].v)} a day against ${list(vol.slice(1).map((x) => `${pct(x.v)} for ${x.tk}`))}.`);
  }

  const price = t.map((tk, i) => ({ tk, c: f.priceChange[i] })).filter((x): x is { tk: string; c: number } => x.c != null);
  if (price.length >= 2) {
    out.push(`Price from ${f.priceFrom} to ${f.priceTo}: ${list(price.map((x) => `${x.tk} ${pct(x.c, 0, true)}`))}.`);
  }

  out.push(
    `News: ${list(t.map((tk, i) => `${tk} had articles on ${f.newsDays[i]} of ${f.sessions} sessions${f.tone[i] == null ? "" : ` (average tone ${num(f.tone[i]!, 2, true)})`}`))}.`,
  );

  if (f.driver && f.driver.pushes.length >= 2) {
    const hi = Math.max(...f.driver.pushes);
    const lo = Math.min(...f.driver.pushes);
    if (hi - lo >= 0.005) {
      out.push(`The biggest difference in what drives model ${f.letter} on ${f.day} is ${f.driver.label.charAt(0).toLowerCase()}${f.driver.label.slice(1)}: ${list(t.map((tk, i) => `${num(f.driver!.pushes[i] * 100, 1, true)} points for ${tk}`))}.`);
    }
  }
  return out;
}
