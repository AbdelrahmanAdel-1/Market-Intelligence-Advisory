import { ExternalLink } from "lucide-react";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import { RouteChip } from "@/components/data/route-chip";
import { Delta } from "@/components/data/delta";
import type { ShapWaterfall } from "@/lib/data/schemas";
import { DASH, int, num, session } from "@/lib/format";
import { SOURCE_LABEL } from "@/lib/labels";
import { cn } from "@/lib/utils";
import { GROUP_COLOR } from "./static-charts";

const TOP = 8;
const sgn = (v: number) => num(v, 3, true);

type Step = { key: string; label: string; group: "price" | "news" | "other"; shap: number; value: number | null; start: number; end: number; detail?: string };

/** Running-total steps for the waterfall (pure, so it is safe to call during render). */
function buildSteps(base: number, shown: ShapWaterfall["contributions"], rest: ShapWaterfall["contributions"]): Step[] {
  const steps: Step[] = [];
  let run = base;
  for (const c of shown) {
    steps.push({ key: c.feature, label: c.label, group: c.group, shap: c.shap, value: c.value, start: run, end: run + c.shap });
    run += c.shap;
  }
  if (rest.length) {
    const restSum = rest.reduce((s, c) => s + c.shap, 0);
    steps.push({ key: "rest", label: `${rest.length} other features`, group: "other", shap: restSum, value: null, start: run, end: run + restSum, detail: rest.map((c) => c.label).join(", ") });
  }
  return steps;
}

/** One waterfall row: label | track (132px + gap, then the bar area) | value. */
function Row({ label, children, value, muted }: { label: React.ReactNode; children?: React.ReactNode; value: React.ReactNode; muted?: boolean }) {
  return (
    <div className="grid grid-cols-[132px_1fr_64px] items-center gap-2">
      <span className={cn("truncate text-dense", muted ? "text-muted-foreground" : "text-text-2")}>{label}</span>
      <span className="relative h-6">{children}</span>
      <span className="num text-right text-caption">{value}</span>
    </div>
  );
}

/**
 * SHAP waterfall: base → contributions → final score. Bars float from the running total.
 * News features without PASS news contribute nothing and are listed as "no news (not neutral)".
 */
export function Waterfall({ wf }: { wf: ShapWaterfall }) {
  const noNews = wf.contributions.filter((c) => c.group === "news" && c.value === null);
  const active = wf.contributions.filter((c) => !(c.group === "news" && c.value === null));
  const shown = active.slice(0, TOP);
  const rest = active.slice(TOP);

  const steps = buildSteps(wf.base, shown, rest);

  const xs = [wf.base, wf.score, ...steps.flatMap((s) => [s.start, s.end])];
  const lo = Math.min(...xs);
  const hi = Math.max(...xs);
  const pad = (hi - lo) * 0.06 || 0.1;
  const L = lo - pad;
  const R = hi + pad;
  const pos = (v: number) => ((v - L) / (R - L)) * 100;

  const newsTotal = active.filter((c) => c.group === "news").reduce((s, c) => s + c.shap, 0);
  const priceTotal = active.filter((c) => c.group === "price").reduce((s, c) => s + c.shap, 0);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap gap-x-6 gap-y-2 text-dense">
        <span>
          <span className="text-muted-foreground">Score </span>
          <span className="num font-semibold">{num(wf.score, 3)}</span>
        </span>
        <span>
          <span className="text-muted-foreground">from price </span>
          <Delta value={priceTotal} format={sgn} showIcon={false} className="font-semibold" />
        </span>
        <span>
          <span className="text-muted-foreground">from news </span>
          {active.some((c) => c.group === "news") ? <Delta value={newsTotal} format={sgn} showIcon={false} className="font-semibold" /> : <span className="text-subtle">{DASH}</span>}
        </span>
      </div>

      <div className="relative flex flex-col gap-0.5" role="img" aria-label={`SHAP waterfall for ${wf.ticker}: base ${num(wf.base, 3)}, final score ${num(wf.score, 3)}. Price features ${sgn(priceTotal)}, news features ${sgn(newsTotal)}. Use the table view for each feature.`}>
        {/* zero rule across rows */}
        <span aria-hidden className="pointer-events-none absolute inset-y-0 w-px bg-border-strong" style={{ left: `calc(140px + (100% - 212px) * ${pos(0) / 100})` }} />
        <Row label="Base score" value={num(wf.base, 3)} muted>
          <span className="absolute top-1/2 h-[2px] w-3 -translate-x-1/2 -translate-y-1/2 bg-foreground" style={{ left: `${pos(wf.base)}%` }} />
        </Row>
        {steps.map((s) => {
          const left = Math.min(s.start, s.end);
          const width = Math.abs(s.end - s.start);
          const color = s.group === "other" ? "var(--subtle)" : GROUP_COLOR[s.group];
          return (
            <Tooltip key={s.key}>
              <TooltipTrigger asChild>
                <div tabIndex={0} className="cursor-default rounded-sm outline-offset-1 hover:bg-surface-2/70">
                  <Row label={s.label} value={<Delta value={s.shap} format={sgn} showIcon={false} className="font-normal" />}>
                    <span className="absolute top-1 bottom-1 rounded-[3px]" style={{ left: `${pos(left)}%`, width: `max(${(width / (R - L)) * 100}%, 2px)`, background: color }} />
                  </Row>
                </div>
              </TooltipTrigger>
              <TooltipContent className="border-0 bg-transparent p-0 shadow-none" side="top">
                <TooltipCard title={s.label}>
                  {s.detail ? (
                    <div className="max-w-[260px] text-muted-foreground">{s.detail}</div>
                  ) : (
                    <TooltipRow label="Feature value" value={s.value == null ? DASH : num(s.value, 3)} />
                  )}
                  <TooltipRow label="SHAP contribution" value={sgn(s.shap)} />
                  <TooltipRow label="Running score" value={num(s.end, 3)} />
                </TooltipCard>
              </TooltipContent>
            </Tooltip>
          );
        })}
        <div className="border-t border-border pt-0.5">
          <Row label={<span className="font-semibold text-foreground">Final score</span>} value={<span className="font-semibold">{num(wf.score, 3)}</span>}>
            <span className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-foreground ring-2 ring-surface-1" style={{ left: `${pos(wf.score)}%` }} />
          </Row>
        </div>
      </div>

      <p className="text-caption text-subtle">Scores are in raw model units; the Rankings page shows the same score rescaled to 0–1.</p>

      {noNews.length > 0 && (
        <div className="rounded-md border border-dashed border-border px-3 py-2 text-caption text-muted-foreground">
          <span className="font-medium text-text-2">No news (not neutral): </span>
          {noNews.map((c) => c.label).join(", ")}. No PASS article fed these in the window, so they add nothing and are not treated as zero sentiment.
        </div>
      )}
    </div>
  );
}

/** Articles behind the news features. Only PASS records count; REVIEW / REJECT are shown as excluded. */
export function WaterfallArticles({ wf }: { wf: ShapWaterfall }) {
  const pass = wf.articles.filter((a) => a.route === "PASS");
  const excluded = wf.articles.length - pass.length;
  if (!wf.articles.length) {
    return <p className="text-dense text-muted-foreground">No articles about {wf.ticker} in the 60 sessions before this rebalance, so every news feature is &ldquo;no news&rdquo;.</p>;
  }
  return (
    <div>
      <h3 className="mb-1.5 text-dense font-medium text-text-2">
        Based on {int(pass.length)} PASS {pass.length === 1 ? "article" : "articles"}
        {excluded > 0 && <span className="font-normal text-muted-foreground"> ({int(excluded)} more excluded by the guardrails)</span>}
      </h3>
      <ul className="divide-y divide-border/60 rounded-md border border-border">
        {wf.articles.map((a) => {
          const out = a.route !== "PASS";
          return (
            <li key={a.articleId} className={cn("flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2", out && "bg-surface-2/40")}>
              <RouteChip route={a.route} />
              <a
                href={a.url}
                target="_blank"
                rel="noopener noreferrer"
                dir="rtl"
                lang="ar"
                className={cn("ar min-w-0 flex-1 truncate text-right hover:text-link hover:underline", out ? "text-muted-foreground" : "text-text-2")}
                title={a.title}
              >
                {a.title}
                <ExternalLink className="ms-1 inline size-3 text-subtle" aria-label="(opens source in a new tab)" />
              </a>
              <span className="text-caption whitespace-nowrap text-muted-foreground">
                {SOURCE_LABEL[a.source]}, {session(a.sessionDate)}
              </span>
              <span className="w-12 text-right text-caption">
                {out ? <span className="text-subtle" title="Excluded: does not feed the features">{DASH}</span> : <Delta value={a.score} format={(x) => num(x, 2, true)} showIcon={false} label="Sentiment score" />}
              </span>
            </li>
          );
        })}
      </ul>
      <p className="mt-1.5 text-caption text-subtle">Titles, dates and links are real. Routes and sentiment are illustrative.</p>
    </div>
  );
}
