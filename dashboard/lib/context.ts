/**
 * Global point-in-time context, stored in the URL so any view can be shared or frozen:
 *   ?asof=2023-06-04&model=lambdamart&k=20&period=test
 * Values are validated against AppMeta; anything unknown falls back to the defaults.
 */
import type { AppMeta, ModelId, PeriodId } from "@/lib/data/schemas";

export interface ResearchContext {
  asOf: string;
  model: ModelId;
  k: number;
  period: PeriodId;
}

export const CONTEXT_KEYS = ["asof", "model", "k", "period"] as const;

type Params = Record<string, string | string[] | undefined> | URLSearchParams;

function read(params: Params, key: string): string | undefined {
  if (params instanceof URLSearchParams) return params.get(key) ?? undefined;
  const v = params[key];
  return Array.isArray(v) ? v[0] : v;
}

export function resolveContext(params: Params, meta: AppMeta): ResearchContext {
  const asOfRaw = read(params, "asof");
  const valid = meta.rebalances.map((r) => r.date);
  // Snap any date to the latest rebalance on or before it (point-in-time).
  const asOf = asOfRaw ? ([...valid].reverse().find((d) => d <= asOfRaw) ?? valid[0]) : meta.defaultAsOf;
  const modelRaw = read(params, "model");
  const model = meta.models.some((m) => m.id === modelRaw) ? (modelRaw as ModelId) : meta.models[0].id;
  const kRaw = Number(read(params, "k"));
  const k = meta.kOptions.includes(kRaw) ? kRaw : meta.defaultK;
  const periodRaw = read(params, "period");
  const period = meta.periods.some((p) => p.id === periodRaw) ? (periodRaw as PeriodId) : "test";
  return { asOf, model, k, period };
}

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
