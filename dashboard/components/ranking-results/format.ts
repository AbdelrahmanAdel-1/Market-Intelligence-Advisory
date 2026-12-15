/**
 * Number formats for walk-forward ranking results (one place, so tables, charts and tooltips agree).
 * null → "—" everywhere: an undefined IC (every score equal) is missing, never 0.
 */
import { num, pct, pp } from "@/lib/format";

type Num = number | null | undefined;

export const fmt = {
  ndcg: (v: Num) => num(v, 3),
  corr: (v: Num) => num(v, 3, true),
  ir: (v: Num) => num(v, 2, true),
  /** Risk-adjusted return (return per unit of volatility): unitless. */
  riskAdj: (v: Num) => num(v, 3, true),
  /** Spread of risk-adjusted returns, top 3 minus bottom 3. */
  spreadTarget: (v: Num) => num(v, 3, true),
  /** Spread of forward returns, top 3 minus bottom 3, in percentage points. */
  spreadReturn: (v: Num) => pp(v, 2),
  ret: (v: Num) => pct(v, 2, true),
  share: (v: Num) => pct(v, 0),
  score: (v: Num) => num(v, 4, true),
};

/** URL for this page with stage/round/date replaced; undefined removes a key. */
export function resultsHref(
  params: Record<string, string | string[] | undefined>,
  overrides: Partial<Record<"stage" | "round" | "date", string | undefined>>,
): string {
  const next = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    const v = Array.isArray(value) ? value[0] : value;
    if (v != null && !(key in overrides)) next.set(key, v);
  }
  for (const [key, value] of Object.entries(overrides)) if (value != null) next.set(key, value);
  const qs = next.toString();
  return qs ? `/ranking-results?${qs}` : "/ranking-results";
}
