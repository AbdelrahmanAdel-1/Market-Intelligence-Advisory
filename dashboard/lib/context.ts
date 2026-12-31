/**
 * URL params that travel between pages, so a shared link keeps the same view:
 *   ?model=…  and the ranking metric (lib/metrics.ts).
 */
export const CONTEXT_KEYS = ["asof", "model", "k", "period"] as const;

/** Carry the context params over to another route. */
export function withContext(href: string, params: URLSearchParams | null): string {
  if (!params) return href;
  const keep = new URLSearchParams();
  // The ranking metric (lib/metrics.ts) travels too, so the same measure is used on every page.
  for (const key of [...CONTEXT_KEYS, "metric"]) {
    const v = params.get(key);
    if (v) keep.set(key, v);
  }
  const qs = keep.toString();
  if (!qs) return href;
  return href.includes("?") ? `${href}&${qs}` : `${href}?${qs}`;
}

/** Same page, with some URL params replaced (used by in-page selectors rendered as links). */
export function hrefWith(pathname: string, params: Record<string, string | string[] | undefined>, overrides: Record<string, string>): string {
  const next = new URLSearchParams();
  for (const [key, v] of Object.entries(params)) {
    const value = Array.isArray(v) ? v[0] : v;
    if (value != null) next.set(key, value);
  }
  for (const [key, value] of Object.entries(overrides)) next.set(key, value);
  const qs = next.toString();
  return qs ? `${pathname}?${qs}` : pathname;
}
