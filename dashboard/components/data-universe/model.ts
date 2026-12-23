/**
 * Pure helpers for the Data & universe page. They run on the server and turn data-layer
 * results into small, serializable view models for the client components.
 */
import type { UniverseResult } from "@/lib/data/schemas";
import { month } from "@/lib/format";

type Review = UniverseResult["reviews"][number];

export interface ReviewColumn {
  label: string;
  /** "Aug 2021 – Jan 2022" */
  span: string;
  from: string;
  to: string;
  /** Starts after the as-of date: not visible to the model at that date. */
  future: boolean;
  /** The review in effect on the as-of date. */
  current: boolean;
}

export interface LaneCell {
  members: number;
  /** null for the first review (start of sample, nothing to compare with). */
  joined: number | null;
  left: number | null;
  /** EGX100 only: members confirmed by the real Al Mal index snapshot. */
  snapshot?: number;
}

export interface MatrixCell {
  tier: "egx30" | "egx100" | null;
  snapshot: boolean;
  change: "join" | "exit" | null;
}

export interface MatrixRow {
  ticker: string;
  name: string;
  cells: MatrixCell[];
  changed: boolean;
}

/** "Post_Aug_2022" → "After the Aug 2022 review"; "Pre_Feb_2022" → "Before the Feb 2022 review". */
export function reviewName(label: string): string {
  const m = /^(Pre|Post)_([A-Za-z]{3})_(\d{4})$/.exec(label);
  if (!m) return label.replace(/_/g, " ");
  return `${m[1] === "Pre" ? "Before" : "After"} the ${m[2]} ${m[3]} review`;
}

export function reviewColumns(reviews: Review[], asOf: string): ReviewColumn[] {
  return reviews.map((r) => ({
    label: reviewName(r.label),
    span: `${month(r.from)} – ${month(r.to)}`,
    from: r.from,
    to: r.to,
    future: r.from > asOf,
    current: r.from <= asOf && asOf <= r.to,
  }));
}

function diff(cur: Set<string>, prev: Set<string> | null) {
  if (!prev) return { joined: null, left: null };
  let joined = 0;
  let left = 0;
  for (const t of cur) if (!prev.has(t)) joined++;
  for (const t of prev) if (!cur.has(t)) left++;
  return { joined, left };
}

export function lanes(reviews: Review[]): { egx30: LaneCell[]; egx100: LaneCell[] } {
  const sets100 = reviews.map((r) => new Set(r.egx100.map((m) => m.ticker)));
  const sets30 = reviews.map((r) => new Set(r.egx30));
  return {
    egx30: sets30.map((s, i) => ({ members: s.size, ...diff(s, i ? sets30[i - 1] : null) })),
    egx100: sets100.map((s, i) => ({
      members: s.size,
      snapshot: reviews[i].egx100.filter((m) => m.source === "snapshot").length,
      ...diff(s, i ? sets100[i - 1] : null),
    })),
  };
}

/** One row per security that was ever a member; joins/exits refer to the EGX100. */
export function matrix(reviews: Review[], nameOf: (ticker: string) => string): MatrixRow[] {
  const tickers = [...new Set(reviews.flatMap((r) => r.egx100.map((m) => m.ticker)))].sort();
  const byReview = reviews.map((r) => ({
    egx100: new Map(r.egx100.map((m) => [m.ticker, m.source])),
    egx30: new Set(r.egx30),
  }));
  return tickers.map((ticker) => {
    const cells: MatrixCell[] = byReview.map((rv, i) => {
      const source = rv.egx100.get(ticker);
      const member = source !== undefined;
      const wasMember = i > 0 && byReview[i - 1].egx100.has(ticker);
      return {
        tier: rv.egx30.has(ticker) ? "egx30" : member ? "egx100" : null,
        snapshot: source === "snapshot",
        change: i === 0 ? null : member && !wasMember ? "join" : !member && wasMember ? "exit" : null,
      };
    });
    const changed = cells.some((c, i) => c.change !== null || (i > 0 && c.tier !== cells[i - 1].tier));
    return { ticker, name: nameOf(ticker), cells, changed };
  });
}

/** Arabic-script names need dir="rtl" and the Arabic font. */
export const isArabic = (s: string) => /[؀-ۿ]/.test(s);

/** Two news sources, told apart by lightness on the news hue (both are news, so both indigo). */
export const SOURCE_COLORS = { amwal: "var(--seq-3)", almal: "var(--seq-5)" } as const;
