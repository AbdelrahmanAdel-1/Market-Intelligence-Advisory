/**
 * URL params that travel between pages, so a shared link keeps the same view:
 *   ?model=…  (sentiment, analysis, news-only; none = model A)
 *   ?date=…   (YYYY-MM-DD, snapped to the model's nearest prediction day)
 *   ?company=… (ticker)
 *   ?metric=… (the ranking measure, lib/metrics.ts)
 */
export const CONTEXT_KEYS = ["model", "date", "company", "metric"] as const;

/** Carry the context params over to another route (an explicit value in `href` wins). */
export function withContext(href: string, params: URLSearchParams | null): string {
  if (!params) return href;
  const [path, query = ""] = href.split("?");
  const keep = new URLSearchParams(query);
  for (const key of CONTEXT_KEYS) {
    const v = params.get(key);
    if (v && !keep.has(key)) keep.set(key, v);
  }
  const qs = keep.toString();
  return qs ? `${path}?${qs}` : path;
}

/** Same page, with some URL params replaced; an empty override removes the param. */
export function hrefWith(pathname: string, params: Record<string, string | string[] | undefined>, overrides: Record<string, string>): string {
  const next = new URLSearchParams();
  for (const [key, v] of Object.entries(params)) {
    const value = Array.isArray(v) ? v[0] : v;
    if (value != null) next.set(key, value);
  }
  for (const [key, value] of Object.entries(overrides)) {
    if (value === "") next.delete(key);
    else next.set(key, value);
  }
  const qs = next.toString();
  return qs ? `${pathname}?${qs}` : pathname;
}

/** First value of a search param. */
export const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v);

/** A real calendar day written YYYY-MM-DD: "2022-13-45" or "2022-02-30" are not dates, so they are treated as not given. */
export function isIsoDate(v: unknown): v is string {
  if (typeof v !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(v)) return false;
  const d = new Date(`${v}T00:00:00Z`);
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === v;
}

/** The valid date nearest to `wanted` (ties go to the earlier one); the latest date when none is asked for. */
export function nearestDate(wanted: string | undefined, dates: string[]): { date: string; moved: boolean } {
  if (!dates.length) return { date: wanted ?? "", moved: false };
  if (!wanted || !isIsoDate(wanted)) return { date: dates[dates.length - 1], moved: false };
  if (dates.includes(wanted)) return { date: wanted, moved: false };
  const t = Date.parse(wanted);
  let best = dates[0];
  for (const d of dates) if (Math.abs(Date.parse(d) - t) < Math.abs(Date.parse(best) - t)) best = d;
  return { date: best, moved: true };
}
