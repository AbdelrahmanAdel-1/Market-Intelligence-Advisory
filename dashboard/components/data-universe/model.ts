/**
 * Pure helpers for the Data & universe page. They run on the server and turn the live
 * index tables (index_periods, index_constituents) into small, serializable view models.
 */
import type { DataUniverse } from "@/lib/data/schemas";
import { month } from "@/lib/format";
import { bi } from "@/lib/bi";
import { SOURCE_AR } from "@/i18n/data-ar";

type Period = DataUniverse["periods"][number];

/** The POC study year: the reviews that overlap it are highlighted. */
export const POC_YEAR = { from: "2021-08-01", to: "2022-07-31" } as const;

export interface ReviewColumn {
  label: string;
  /** "Aug 2021 – Jan 2022" */
  span: string;
  from: string;
  to: string;
  /** Overlaps the POC study year. */
  poc: boolean;
}

export interface LaneCell {
  members: number;
  /** As stated in index_periods.constituent_count; may differ from the stored members. */
  stated: number | null;
  /** null for the first review (start of sample, nothing to compare with). */
  joined: number | null;
  left: number | null;
}

export interface MatrixCell {
  member: boolean;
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
  const mon = month(`${m[3]}-${String(MON.indexOf(m[2]) + 1).padStart(2, "0")}`);
  return bi(`${m[1] === "Pre" ? "Before" : "After"} the ${m[2]} ${m[3]} review`, `${m[1] === "Pre" ? "قبل" : "بعد"} مراجعة ${mon}`);
}

export function reviewColumns(periods: Period[]): ReviewColumn[] {
  return periods.map((p) => ({
    label: reviewName(p.name),
    span: `${month(p.first)} – ${month(p.last)}`,
    from: p.first,
    to: p.last,
    poc: p.first <= POC_YEAR.to && p.last >= POC_YEAR.from,
  }));
}

const memberSets = (periods: Period[]) => periods.map((p) => new Set(p.members.map((m) => m.companyId)));

export function lane(periods: Period[]): LaneCell[] {
  const sets = memberSets(periods);
  return sets.map((s, i) => {
    const prev = i ? sets[i - 1] : null;
    let joined: number | null = null;
    let left: number | null = null;
    if (prev) {
      joined = [...s].filter((c) => !prev.has(c)).length;
      left = [...prev].filter((c) => !s.has(c)).length;
    }
    return { members: s.size, stated: periods[i].statedCount, joined, left };
  });
}

/** One row per security that was ever a member, under its latest ticker. */
export function matrix(u: DataUniverse): MatrixRow[] {
  const sets = memberSets(u.periods);
  return u.securities.map((s) => {
    const cells: MatrixCell[] = sets.map((set, i) => {
      const member = set.has(s.companyId);
      const was = i > 0 && sets[i - 1].has(s.companyId);
      return { member, change: i === 0 ? null : member && !was ? "join" : !member && was ? "exit" : null };
    });
    return { ticker: s.ticker, name: s.name ?? s.ticker, cells, changed: cells.some((c) => c.change !== null) };
  });
}

/** Arabic-script names need dir="rtl" and the Arabic font. */
export const isArabic = (s: string) => /[؀-ۿ]/.test(s);

/** News sources, told apart by lightness on the news hue (all are news, so all indigo). */
export const SOURCE_COLORS = ["var(--seq-5)", "var(--seq-3)", "var(--seq-2)"] as const;

/** Display name of a news source as stored in news_sources.name. */
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const sourceName = (name: string) => {
  const en = name === "alborsa" ? "Alborsa" : name;
  return bi(en, SOURCE_AR[en] ?? en);
};
