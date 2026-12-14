import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { Delta } from "@/components/data/delta";
import type { BacktestResult, Interval } from "@/lib/data/schemas";
import { ciRange, int, num, pp } from "@/lib/format";
import { cn } from "@/lib/utils";

const ppNum = (v: number) => num(v * 100, 1, true);

type Outcome = "helped" | "hurt" | "inconclusive";
const outcomeOf = (i: Interval): Outcome => (i.lo > 0 ? "helped" : i.hi < 0 ? "hurt" : "inconclusive");

function scopePhrase(bt: BacktestResult, periodLabel: string): string {
  const n = bt.winRate.total;
  if (bt.period === "train") return `Across ${n} training rebalances (in-sample, so not evidence)`;
  if (bt.period === "test") return `Across ${n} unseen rebalances`;
  return `Across the ${n} unseen rebalances of ${periodLabel.toLowerCase()}`;
}

/**
 * The page's signature (design-spec §0): a sentence and an interval, not a KPI grid.
 * "No" is a legitimate answer: when the CI crosses zero, the copy says so plainly.
 */
export function Verdict({ bt, periodLabel, modelLabel }: { bt: BacktestResult; periodLabel: string; modelLabel: string }) {
  const d = bt.delta.annReturn;
  const outcome = outcomeOf(d);
  const verb = outcome === "helped" ? "improved" : outcome === "hurt" ? "reduced" : "changed";
  const conclusion =
    bt.period === "train"
      ? "Training results are fitted on the same data, so judge the news effect on the test folds."
      : outcome === "helped"
        ? "The whole interval sits above zero: on these periods, the news features added value."
        : outcome === "hurt"
          ? "The whole interval sits below zero: on these periods, the news features cost return."
          : "The interval crosses zero, so this evidence does not show that news adds value. The effect could be positive, zero or negative.";

  return (
    <div className="flex flex-col gap-5">
      <p className="max-w-[44ch] text-[22px] leading-[30px] font-medium tracking-[-0.01em] text-text-2 sm:text-verdict sm:leading-[40px]">
        {scopePhrase(bt, periodLabel)}, adding news {verb} annualised return by{" "}
        <span className="font-semibold whitespace-nowrap text-foreground">{pp(d.value)}</span>{" "}
        <span className="whitespace-nowrap text-muted-foreground">(95% CI {ciRange(d.lo, d.hi, ppNum)}).</span>
      </p>
      <CIBar interval={d} n={bt.winRate.total} resamples={bt.bootstrap.resamples} blockLength={bt.bootstrap.blockLength} outcome={outcome} />
      <p className={cn("max-w-[72ch] text-body", outcome === "inconclusive" ? "text-text-2" : "text-muted-foreground")}>
        {conclusion} <span className="text-muted-foreground">Model: {modelLabel}, top {bt.k}.</span>
      </p>
      <dl className="grid grid-cols-1 gap-x-8 gap-y-3 border-t border-border pt-4 sm:grid-cols-3">
        <SubStat label="Sharpe ratio" i={bt.delta.sharpe} fmt={(v) => num(v, 2, true)} />
        <SubStat label="Rank IC" i={bt.delta.rankIc} fmt={(v) => num(v, 3, true)} />
        <SubStat label="NDCG@30" i={bt.delta.ndcg30} fmt={(v) => num(v, 3, true)} />
      </dl>
    </div>
  );
}

function SubStat({ label, i, fmt }: { label: string; i: Interval; fmt: (v: number) => string }) {
  return (
    <div>
      <dt className="text-caption font-medium text-muted-foreground">{label}, news effect</dt>
      <dd className="mt-0.5 flex flex-wrap items-baseline gap-x-2">
        <Delta value={i.value} format={fmt} className="text-[15px]" label={`${label} news effect`} />
        <span className="num text-caption text-muted-foreground">95% CI {ciRange(i.lo, i.hi, fmt)}</span>
      </dd>
    </div>
  );
}

/** Nice symmetric axis around zero, in percentage points. */
function axisFor(i: Interval) {
  const m = Math.max(Math.abs(i.lo), Math.abs(i.hi), Math.abs(i.value), 0.01) * 100 * 1.12;
  const step = m > 40 ? 20 : m > 20 ? 10 : m > 8 ? 5 : m > 4 ? 2 : 1;
  const max = Math.ceil(m / step) * step;
  const ticks: number[] = [];
  for (let t = -max; t <= max + 1e-9; t += step) ticks.push(Math.round(t * 10) / 10);
  return { max, ticks };
}

/** Point estimate + 95% CI on a number line with a zero rule. The interval draws in once. */
export function CIBar({ interval, n, resamples, blockLength, outcome }: { interval: Interval; n: number; resamples: number; blockLength: number; outcome: Outcome }) {
  const W = 640;
  const H = 64;
  const PAD = 16;
  const { max, ticks } = axisFor(interval);
  const x = (v: number) => PAD + ((v * 100 + max) / (2 * max)) * (W - 2 * PAD);
  const y = 26;
  const x0 = x(0);
  const xl = x(interval.lo);
  const xh = x(interval.hi);
  const xv = x(interval.value);
  const summary = `News effect on annualised return: point estimate ${pp(interval.value)}, 95% confidence interval ${ciRange(interval.lo, interval.hi, ppNum)} pp, ${outcome === "inconclusive" ? "crossing zero" : outcome === "helped" ? "above zero" : "below zero"}.`;

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <figure tabIndex={0} className="w-full max-w-[640px] cursor-help rounded-md focus-visible:outline-offset-4" aria-label={summary}>
          <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full overflow-visible" aria-hidden>
            {/* axis */}
            <line x1={PAD} x2={W - PAD} y1={y} y2={y} stroke="var(--grid)" strokeWidth={1} />
            {ticks.map((t) => (
              <g key={t}>
                <line x1={x(t / 100)} x2={x(t / 100)} y1={y + 12} y2={y + 16} stroke="var(--axis)" strokeWidth={1} />
                <text x={x(t / 100)} y={y + 30} textAnchor="middle" fontSize={12} fill="var(--axis)" className="num">
                  {t === 0 ? "0" : num(t, 0, true)}
                </text>
              </g>
            ))}
            <text x={W - PAD} y={y + 30} dx={14} fontSize={12} fill="var(--axis)">
              pp
            </text>
            {/* the interval: draws outward from the point estimate */}
            <g className="ci-reveal" style={{ transformOrigin: `${xv}px ${y}px` }}>
              <rect x={xl} y={y - 5} width={Math.max(xh - xl, 2)} height={10} rx={5} fill="var(--series-news)" opacity={0.28} />
              <line x1={xl} x2={xl} y1={y - 9} y2={y + 9} stroke="var(--series-news)" strokeWidth={2} strokeLinecap="round" />
              <line x1={xh} x2={xh} y1={y - 9} y2={y + 9} stroke="var(--series-news)" strokeWidth={2} strokeLinecap="round" />
            </g>
            {/* zero rule: "no effect" */}
            <line x1={x0} x2={x0} y1={y - 18} y2={y + 12} stroke="var(--foreground)" strokeWidth={1.5} />
            <text x={x0} y={y - 22} textAnchor="middle" fontSize={11} fill="var(--muted-foreground)">
              no effect
            </text>
            <circle cx={xv} cy={y} r={6} fill="var(--series-news)" stroke="var(--surface-1)" strokeWidth={2} />
          </svg>
          <figcaption className="sr-only">{summary}</figcaption>
        </figure>
      </TooltipTrigger>
      <TooltipContent className="max-w-xs text-[12px] leading-relaxed">
        Point estimate {pp(interval.value)}; 95% CI {ciRange(interval.lo, interval.hi, ppNum)} pp. Paired block bootstrap over n = {int(n)} rebalances ({int(resamples)} resamples, blocks of {blockLength}). Illustrative generator output, not a research result.
      </TooltipContent>
    </Tooltip>
  );
}
