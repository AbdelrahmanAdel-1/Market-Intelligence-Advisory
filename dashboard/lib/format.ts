/**
 * One number language for the whole app (design-spec §5 "Formatting rules").
 *  - Real minus sign (U+2212); positive values carry "+" when `signed`.
 *  - Returns in %, differences between strategies in pp, small spreads in bps.
 *  - null → "—" (no data / no news — never 0 or "Neutral").
 */
import { currentLocale } from "@/lib/locale";

export const DASH = "—";
const MINUS = "−";

type Num = number | null | undefined;

function fixed(x: number, digits: number, signed: boolean): string {
  const abs = Math.abs(x).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  const isZero = Number(abs.replace(/,/g, "")) === 0;
  if (x < 0 && !isZero) return `${MINUS}${abs}`;
  return signed && !isZero ? `+${abs}` : abs;
}

/**
 * In Arabic text a sign or a percent sign would be reordered by the bidi algorithm ("0.4+", "%3.8"), so such a number
 * is kept left-to-right with an isolate (LRI…PDI), as Dalil does. Invisible; English is unchanged.
 */
const LRI = "\u2066";
const PDI = "\u2069";
function keep(s: string): string {
  return /[%+\u2212±]/.test(s) && currentLocale() === "ar" ? `${LRI}${s}${PDI}` : s;
}

/** 0.123 → "12.3%" */
export function pct(x: Num, digits = 1, signed = false): string {
  return x == null || Number.isNaN(x) ? DASH : keep(`${fixed(x * 100, digits, signed)}%`);
}

/** Difference of two returns, 0.021 → "+2.1 pp" */
export function pp(x: Num, digits = 1, signed = true): string {
  return x == null || Number.isNaN(x) ? DASH : keep(`${fixed(x * 100, digits, signed)} pp`);
}

/** 0.0035 → "+35 bps" */
export function bps(x: Num, signed = true): string {
  return x == null || Number.isNaN(x) ? DASH : keep(`${fixed(x * 10_000, 0, signed)} bps`);
}

export function num(x: Num, digits = 2, signed = false): string {
  return x == null || Number.isNaN(x) ? DASH : keep(fixed(x, digits, signed));
}

export function int(x: Num): string {
  return x == null || Number.isNaN(x) ? DASH : Math.round(x).toLocaleString("en-US");
}

export function egp(x: Num, digits = 2): string {
  return x == null || Number.isNaN(x) ? DASH : `EGP ${fixed(x, digits, false)}`;
}

/** Signed rank change: +12 means moved up 12 places. */
export function rankDelta(x: Num): string {
  if (x == null) return DASH;
  return x === 0 ? "0" : keep(fixed(x, 0, true));
}

const MONTHS_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DAYS_EN = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
// Arabic month and day names as used in Egypt; digits stay 0-9 ("26 مايو 2022").
const MONTHS_AR = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"];
const DAYS_AR = ["الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"];
const ar = () => currentLocale() === "ar";
const MONTH = (i: number) => (ar() ? MONTHS_AR : MONTHS_EN)[i];
const DAY = (i: number) => (ar() ? DAYS_AR : DAYS_EN)[i];

/** "2023-06-04" → "4 Jun 2023" */
export function date(iso: string | null | undefined): string {
  if (!iso) return DASH;
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return `${d} ${MONTH(m - 1)} ${y}`;
}

/** "2023-06-04" → "Sun 4 Jun 2023" (an EGX session) */
export function session(iso: string | null | undefined): string {
  if (!iso) return DASH;
  const dt = new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  return `${DAY(dt.getUTCDay())} ${date(iso)}`;
}

/** "2023-06" or "2023-06-04" → "Jun 2023" */
export function month(iso: string | null | undefined): string {
  if (!iso) return DASH;
  const [y, m] = iso.split("-").map(Number);
  return `${MONTH(m - 1)} ${y}`;
}

/** "2023-06" → "Jun ’23" (compact axis label) */
export function monthShort(iso: string): string {
  const [y, m] = iso.split("-").map(Number);
  return ar() ? `${MONTH(m - 1)} ${String(y).slice(2)}` : `${MONTH(m - 1)} ’${String(y).slice(2)}`;
}

/** UTC timestamp → Cairo local time, e.g. "4 Jun 2023, 16:10" */
export function cairoTime(isoUtc: string | null | undefined): string {
  if (!isoUtc) return DASH;
  const d = new Date(isoUtc);
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Africa/Cairo",
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).formatToParts(d);
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  const mon = ar() ? MONTHS_AR[Number(new Intl.DateTimeFormat("en-GB", { timeZone: "Africa/Cairo", month: "numeric" }).format(d)) - 1] : get("month");
  return `${get("day")} ${mon} ${get("year")}${ar() ? "، " : ", "}${get("hour")}:${get("minute")}`;
}

export type Polarity = "pos" | "neg" | "zero" | "none";
export function polarity(x: Num, epsilon = 1e-9): Polarity {
  if (x == null || Number.isNaN(x)) return "none";
  if (x > epsilon) return "pos";
  if (x < -epsilon) return "neg";
  return "zero";
}

/**
 * A 95% interval with the unit written once: ci(lo, hi, v => num(v, 1, true), "pp") → "−0.4 to +4.6 pp".
 */
export function ciRange(lo: Num, hi: Num, fmt: (x: number) => string, unit = ""): string {
  if (lo == null || hi == null) return DASH;
  return `${fmt(lo)} ${ar() ? "إلى" : "to"} ${fmt(hi)}${unit ? ` ${unit}` : ""}`;
}
