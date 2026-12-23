/**
 * Explainability charts that need no client state: drawn as HTML/SVG on the server.
 * Hover detail comes from Radix tooltips (keyboard-focusable); every value is also in the table twin.
 */
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import type { ExplainabilityResult, FeatureDef, FeatureGroup, Interval } from "@/lib/data/schemas";
import { ciRange, num, pct } from "@/lib/format";
import { cn } from "@/lib/utils";

export const GROUP_COLOR: Record<FeatureGroup, string> = { news: "var(--series-news)", price: "var(--series-price)" };
export const GROUP_LABEL: Record<FeatureGroup, string> = { news: "News features", price: "Price features" };

export const fmtImportance = (measure: "shap" | "gain", v: number) => (measure === "gain" ? pct(v, 1) : num(v, 3));

// ── Global importance: sorted horizontal bars, grouped Price / News ─────────
export function ImportanceBars({ result, features }: { result: ExplainabilityResult; features: Map<string, FeatureDef> }) {
  const max = Math.max(...result.global.map((g) => g.value)) || 1;
  const top5 = new Set(result.global.slice(0, 5).map((g) => g.feature));
  const rankOf = new Map(result.global.map((g, i) => [g.feature, i + 1]));
  return (
    <div className="flex flex-col gap-4">
      {(["price", "news"] as const).map((group) => (
        <div key={group}>
          <div className="mb-1.5 flex items-center gap-2 text-caption font-medium text-muted-foreground">
            <span aria-hidden className="inline-block size-2.5 rounded-[3px]" style={{ background: GROUP_COLOR[group] }} />
            {GROUP_LABEL[group]}
          </div>
          <ul className="flex flex-col">
            {result.global
              .filter((g) => g.group === group)
              .map((g) => {
                const f = features.get(g.feature);
                return (
                  <li key={g.feature}>
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <div tabIndex={0} className="grid cursor-default grid-cols-[124px_1fr_52px] items-center gap-2 rounded-sm py-[3px] outline-offset-1 hover:bg-surface-2">
                          <span className="truncate text-dense text-text-2">{f?.label ?? g.feature}</span>
                          <span className="relative h-3">
                            <span className="absolute inset-y-0 left-0 rounded-r-[4px]" style={{ width: `${(g.value / max) * 100}%`, background: GROUP_COLOR[group] }} />
                          </span>
                          <span className={cn("num text-right text-caption", top5.has(g.feature) ? "text-foreground" : "text-transparent")}>
                            {fmtImportance(result.measure, g.value)}
                          </span>
                        </div>
                      </TooltipTrigger>
                      <TooltipContent className="border-0 bg-transparent p-0 shadow-none" side="top">
                        <TooltipCard title={f?.label ?? g.feature}>
                          <div className="mb-1 max-w-[240px] text-muted-foreground">{f?.description}</div>
                          <TooltipRow label={result.measure === "shap" ? "Mean |SHAP|" : "Gain share"} value={fmtImportance(result.measure, g.value)} />
                          <TooltipRow label="Rank" value={`#${rankOf.get(g.feature)} of ${result.global.length}`} />
                        </TooltipCard>
                      </TooltipContent>
                    </Tooltip>
                  </li>
                );
              })}
          </ul>
        </div>
      ))}
    </div>
  );
}

// ── Price vs news share: one tall segmented bar per period ──────────────────
export function ShareBars({ rows }: { rows: ExplainabilityResult["groupShare"] }) {
  return (
    <ul className="flex flex-col gap-3">
      {rows.map((r) => (
        <li key={r.label} className="grid grid-cols-[72px_1fr] items-center gap-3">
          <span className="text-dense text-text-2">{r.label}</span>
          <Tooltip>
            <TooltipTrigger asChild>
              <div
                tabIndex={0}
                role="img"
                className="flex h-7 gap-[2px] rounded-[4px] outline-offset-2"
                aria-label={`${r.label}: price ${pct(r.price, 0)}, news ${pct(r.news, 0)}`}
              >
                <span className="flex items-center rounded-[4px] pl-2 text-[12px] font-semibold text-[#0e0e14]" style={{ width: `${r.price * 100}%`, background: GROUP_COLOR.price }}>
                  <span className="num">{pct(r.price, 0)}</span>
                </span>
                <span className="flex items-center rounded-[4px] pl-2 text-[12px] font-semibold text-on-series" style={{ width: `${r.news * 100}%`, background: GROUP_COLOR.news }}>
                  {r.news >= 0.09 && <span className="num">{pct(r.news, 0)}</span>}
                </span>
              </div>
            </TooltipTrigger>
            <TooltipContent className="border-0 bg-transparent p-0 shadow-none" side="top">
              <TooltipCard title={r.label}>
                <TooltipRow label="Price features" value={pct(r.price, 1)} />
                <TooltipRow label="News features" value={pct(r.news, 1)} />
              </TooltipCard>
            </TooltipContent>
          </Tooltip>
        </li>
      ))}
    </ul>
  );
}

// ── Ablation: dot + CI whisker per dropped group, one facet per metric ─────
type AblationRow = ExplainabilityResult["ablation"][number];

function nice(m: number) {
  const steps = [0.005, 0.01, 0.02, 0.025, 0.05, 0.1, 0.2, 0.25, 0.5, 1, 2];
  return steps.find((s) => s >= m) ?? Math.ceil(m);
}

function AblationFacet({ rows, metric, label, digits }: { rows: AblationRow[]; metric: "ndcg30" | "sharpe"; label: string; digits: number }) {
  const m = nice(Math.max(...rows.flatMap((r) => [Math.abs(r[metric].lo), Math.abs(r[metric].hi)])) * 1.05);
  const pos = (v: number) => `${((v + m) / (2 * m)) * 100}%`;
  const fmt = (v: number) => num(v, digits, true);
  return (
    <div className="min-w-0">
      <div className="mb-2 text-caption font-medium text-muted-foreground">{label}</div>
      <div className="relative">
        {/* zero rule spans the rows */}
        <span aria-hidden className="absolute inset-y-0 w-px bg-foreground/60" style={{ left: pos(0) }} />
        <ul className="flex flex-col">
          {rows.map((r) => {
            const i: Interval = r[metric];
            const sig = i.lo > 0 || i.hi < 0;
            return (
              <li key={r.group} className="h-9">
                <Tooltip>
                  <TooltipTrigger asChild>
                    <div tabIndex={0} role="img" className="relative h-full cursor-default rounded-sm outline-offset-1 hover:bg-surface-2/70" aria-label={`${r.label}, ${label}: ${fmt(i.value)} (95% CI ${ciRange(i.lo, i.hi, fmt)})`}>
                      <span aria-hidden className="absolute top-1/2 h-[2px] -translate-y-1/2 rounded-full" style={{ left: pos(i.lo), width: `calc(${pos(i.hi)} - ${pos(i.lo)})`, background: GROUP_COLOR[r.kind] }} />
                      <span
                        aria-hidden
                        className={cn("absolute top-1/2 size-[10px] -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-surface-1", !sig && "bg-surface-1")}
                        style={{ left: pos(i.value), background: sig ? GROUP_COLOR[r.kind] : undefined, boxShadow: sig ? undefined : `inset 0 0 0 2px ${GROUP_COLOR[r.kind]}` }}
                      />
                    </div>
                  </TooltipTrigger>
                  <TooltipContent className="border-0 bg-transparent p-0 shadow-none" side="top">
                    <TooltipCard title={`Without ${r.label.toLowerCase()}`}>
                      <TooltipRow label={label} value={fmt(i.value)} />
                      <TooltipRow label="95% CI" value={ciRange(i.lo, i.hi, fmt)} />
                      <div className="mt-1 text-[11px] text-subtle">{i.hi < 0 ? "Clearly worse without it: the group helps." : i.lo > 0 ? "Better without it." : "CI crosses zero: no clear effect."}</div>
                    </TooltipCard>
                  </TooltipContent>
                </Tooltip>
              </li>
            );
          })}
        </ul>
      </div>
      <div className="num relative mt-1 h-4 text-[11px] text-subtle">
        <span className="absolute left-0">{fmt(-m)}</span>
        <span className="absolute -translate-x-1/2" style={{ left: pos(0) }}>
          0
        </span>
        <span className="absolute right-0">{fmt(m)}</span>
      </div>
    </div>
  );
}

export function AblationChart({ rows }: { rows: AblationRow[] }) {
  return (
    <div className="grid grid-cols-[minmax(0,150px)_1fr_1fr] gap-x-8">
      <div>
        <div className="mb-2 text-caption font-medium text-muted-foreground">Group removed</div>
        <ul className="flex flex-col">
          {rows.map((r) => (
            <li key={r.group} className="flex h-9 items-center gap-2 text-dense leading-4 text-text-2">
              <span aria-hidden className="inline-block size-2.5 shrink-0 rounded-[3px]" style={{ background: GROUP_COLOR[r.kind] }} />
              {r.label}
            </li>
          ))}
        </ul>
      </div>
      <AblationFacet rows={rows} metric="ndcg30" label="Δ NDCG@30" digits={3} />
      <AblationFacet rows={rows} metric="sharpe" label="Δ Sharpe" digits={2} />
    </div>
  );
}
