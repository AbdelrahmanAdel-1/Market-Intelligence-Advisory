import Link from "next/link";
import { ArabicSource } from "@/components/news/arabic-source";
import { ArrowDown, ArrowRight, ArrowUp, ArrowUpRight, Minus } from "lucide-react";
import { ModelTag } from "@/components/context/model-tag";
import { PolarityTag } from "@/components/news-analysis/parts";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import type { Baseline, FeedItem, RiskRow } from "@/lib/data";
import { date as fmtDate, num, session } from "@/lib/format";
import { BASELINE_COLOR, MODEL_COLOR, MODELS, noEvidence, unseenNote, type ModelKey } from "@/lib/models";
import { cn } from "@/lib/utils";

// ── dominant block: the selected model's top 3 and the biggest moves ─────────

export type Move = { ticker: string; name: string | null; from: number; to: number };

export function TopThree({ model, date, rows, moves, before, horizon, rankingHref, names }: {
  names: Record<string, string>;
  model: ModelKey;
  date: string;
  rows: RiskRow[];
  moves: Move[];
  before: string | null;
  horizon: number;
  rankingHref: string;
}) {
  const top = rows.slice(0, 3);
  const known = rows.some((r) => r.actualRank != null);
  return (
    <section aria-labelledby="top3-title" data-tour="top3" className="relative overflow-hidden rounded-xl border border-border bg-surface-1">
      <div aria-hidden className="absolute inset-x-0 top-0 h-1" style={{ backgroundColor: MODEL_COLOR[model] }} />
      <div className="grid gap-6 p-5 main-md:p-6">
        <header className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="flex flex-wrap items-center gap-2 text-caption text-muted-foreground">
              <ModelTag model={model} size="sm" /> <span aria-hidden>·</span> <span>Ranked after the close of {session(date)}</span>
            </p>
            <h2 id="top3-title" className="mt-1.5 text-title-lg font-semibold tracking-[-0.01em] text-foreground main-md:text-[24px] main-md:leading-8">
              Expected to move most over the next {horizon} sessions
            </h2>
            <p className="mt-1 max-w-[62ch] text-dense text-muted-foreground">A high place means large price moves up or down, not a forecast of losses. This is a volatility ranking, not advice to buy or sell.</p>
          </div>
          <Link href={rankingHref} className="inline-flex h-9 items-center gap-1.5 rounded-md bg-primary px-3.5 text-dense font-semibold text-primary-foreground transition-colors hover:bg-primary-hover">
            See the full ranking <ArrowRight className="size-4" aria-hidden />
          </Link>
        </header>

        <ol className="grid gap-3 main-sm:grid-cols-3">
          {top.map((r) => (
            <li key={r.ticker} className="flex min-w-0 flex-col gap-2 rounded-lg bg-surface-2 p-4">
              <div className="flex items-baseline justify-between gap-2">
                <span className="num text-[32px] leading-none font-semibold text-foreground" aria-label={`Rank ${r.rank}`}>{r.rank}</span>
                <Link href={`/companies/${r.ticker}`} className="num text-[15px] font-semibold text-link hover:underline">{r.ticker}</Link>
              </div>
              <p className="truncate text-dense font-medium text-foreground">{names[r.ticker] ?? r.nameEn ?? r.ticker}</p>
              <p className="text-caption text-muted-foreground">{r.reason}</p>
              <p className="mt-auto border-t border-border pt-2 text-caption text-muted-foreground">
                <span className="font-medium text-text-2">What happened next: </span>
                {r.actualRank != null ? <>it was actually the <span className="num font-semibold text-foreground">{ordinal(r.actualRank)}</span> most volatile.</> : <>not available: the {horizon} sessions run past the study&rsquo;s end.</>}
              </p>
            </li>
          ))}
        </ol>

        <div className="grid gap-2">
          <h3 className="text-dense font-semibold text-foreground">
            Biggest rank changes {before ? <span className="font-normal text-muted-foreground">since {fmtDate(before)}, 5 prediction days earlier</span> : null}
          </h3>
          {before && moves.length ? (
            <ul className="grid gap-x-6 gap-y-1.5 main-sm:grid-cols-2">
              {moves.map((m) => {
                const up = m.to < m.from;
                return (
                  <li key={m.ticker} className="flex items-center gap-2 text-dense">
                    {up ? <ArrowUp className="size-4 shrink-0 text-foreground" aria-hidden /> : <ArrowDown className="size-4 shrink-0 text-muted-foreground" aria-hidden />}
                    <Link href={`/explainability?company=${m.ticker}`} className="num font-semibold text-link hover:underline">{m.ticker}</Link>
                    <span className="num text-text-2">{m.from} → {m.to}</span>
                    <span className="text-caption text-muted-foreground">{up ? `up ${m.from - m.to}, expected more volatile` : `down ${m.to - m.from}, expected calmer`}</span>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="text-dense text-muted-foreground">{before ? "No company changed place." : "This is the model's first prediction day, so there is nothing to compare with."}</p>
          )}
          {!known && <p className="text-caption text-muted-foreground">Outcomes for this day are not available yet in the data.</p>}
        </div>
      </div>
    </section>
  );
}

export function ordinal(n: number) {
  const s = ["th", "st", "nd", "rd"];
  const v = n % 100;
  return `${n}${s[(v - 20) % 10] || s[v] || s[0]}`;
}

// ── how do the models compare? ───────────────────────────────────────────────

export type ScoreRow = { key: ModelKey | "baseline" | "random"; label: string; value: number | null };

/** Top-3 ranking score of the four models, the naive baseline and random order, on the same unseen days. */
export function ModelScores({ rows, days, first, last }: { rows: ScoreRow[]; days: number; first: string; last: string }) {
  const models = rows.filter((r) => r.key !== "baseline" && r.key !== "random" && r.value != null);
  const best = [...models].sort((a, b) => b.value! - a.value!)[0];
  const base = rows.find((r) => r.key === "baseline")?.value ?? null;
  const above = base == null ? [] : models.filter((r) => r.value! > base).map((r) => MODELS[r.key as ModelKey].letter);
  return (
    <section aria-labelledby="compare-title" data-tour="compare" className="flex flex-col gap-4 rounded-xl border border-border bg-surface-1 p-5">
      <header>
        <h2 id="compare-title" className="text-[15px] leading-6 font-semibold text-foreground">How do the models compare?</h2>
        <p className="mt-0.5 text-dense text-muted-foreground">
          {best ? (
            <>
              Model {MODELS[best.key as ModelKey].letter} ranks the top 3 best on the unseen days.
              {base != null && <> {above.length === models.length ? "All models" : above.length ? `Model${above.length > 1 ? "s" : ""} ${above.join(", ")}` : "No model"} score{above.length === 1 ? "s" : ""} above the naive baseline.</>}
            </>
          ) : "Scores are not available."}
        </p>
      </header>
      <ul className="grid gap-2.5" aria-label={`Top-3 ranking score (NDCG@3) on ${days} unseen days`}>
        {rows.map((r) => {
          const isModel = r.key !== "baseline" && r.key !== "random";
          return (
            <li key={r.key} className="grid grid-cols-[minmax(0,10.5rem)_1fr_3rem] items-center gap-3">
              <span className="min-w-0 text-dense">
                {isModel ? <ModelTag model={r.key as ModelKey} early={false} size="sm" /> : <span className="text-muted-foreground">{r.label}</span>}
              </span>
              <span className="relative h-2.5 rounded-full bg-surface-2" aria-hidden>
                {r.value != null && (
                  <span
                    className={cn("absolute inset-y-0 left-0 rounded-full", !isModel && "opacity-70")}
                    style={{
                      width: `${Math.max(2, r.value * 100)}%`,
                      backgroundColor: isModel ? MODEL_COLOR[r.key as ModelKey] : BASELINE_COLOR,
                      backgroundImage: r.key === "random" ? "repeating-linear-gradient(135deg, transparent 0 3px, var(--surface-1) 3px 5px)" : undefined,
                    }}
                  />
                )}
              </span>
              <span className="num text-right text-dense font-semibold text-foreground">{num(r.value, 2)}</span>
            </li>
          );
        })}
      </ul>
      <p className="mt-auto text-caption text-muted-foreground">
        <Term term="NDCG@3" text="Top-3 ranking score: 1.00 means the three companies that turned out most volatile were ranked 1, 2 and 3. Random order scores about 0.35." />{" "}
        on the {days} unseen test days, {fmtDate(first)} to {fmtDate(last)}. {unseenNote()}
      </p>
    </section>
  );
}

/** A technical term with its plain-language explanation in a tooltip (keyboard reachable). */
export function Term({ term, text }: { term: string; text: string }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button type="button" className="cursor-help font-medium text-text-2 underline decoration-dotted underline-offset-2">{term}</button>
      </TooltipTrigger>
      <TooltipContent className="max-w-xs text-[12px] leading-relaxed">{text}</TooltipContent>
    </Tooltip>
  );
}

// ── does news help? ──────────────────────────────────────────────────────────

const NEWS_MODELS: ModelKey[] = ["sentiment", "analysis", "newsOnly"];

/** B, C and D minus A on the unseen days, with the main 20-day block-bootstrap interval. */
export function NewsVerdict({ baseline }: { baseline: Baseline }) {
  const rows = NEWS_MODELS.map((k) => {
    const r = baseline.sensitivity.find((s) => s.comparison === `${k}_vs_price` && s.period === "final_test");
    return { key: k, mean: r?.mean ?? null, lo: r?.intervals.block_20?.[0] ?? null, hi: r?.intervals.block_20?.[1] ?? null, days: r?.days ?? 0 };
  });
  const dev = NEWS_MODELS.map((k) => baseline.sensitivity.find((s) => s.comparison === `${k}_vs_price` && s.period === "development"));
  const anyBetter = rows.some((r) => r.lo != null && r.lo > 0);
  const extent = Math.max(0.05, ...rows.flatMap((r) => [Math.abs(r.lo ?? 0), Math.abs(r.hi ?? 0)]));
  const x = (v: number) => 50 + (v / extent) * 46;
  const days = rows[0]?.days ?? 0;
  return (
    <section id="does-news-help" aria-labelledby="news-help-title" data-tour="news" className="scroll-mt-20 rounded-xl border border-border bg-surface-1 p-5">
      <div className="grid gap-5 main-lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] main-lg:items-center">
        <header>
          <p className="text-caption text-muted-foreground">Does news help?</p>
          <h2 id="news-help-title" className="mt-1 text-[22px] leading-7 font-semibold tracking-[-0.01em] text-foreground first-letter:uppercase">
            {anyBetter ? "Some evidence of improvement in this test period" : noEvidence()}
          </h2>
          <p className="mt-2 text-dense text-muted-foreground">
            Each bar is how much a news model&rsquo;s top-3 score differs from model A&rsquo;s on the same {days} unseen days, with its 95% range. A range entirely left of zero means a lower score than prices alone.
          </p>
        </header>
        <div>
          <ul className="grid gap-3" aria-label="News model minus model A, unseen test, 95% range">
            {rows.map((r) => (
              <li key={r.key} className="grid grid-cols-[minmax(0,9.5rem)_1fr] items-center gap-3 main-sm:grid-cols-[minmax(0,11rem)_1fr_9.5rem]">
                <ModelTag model={r.key} early={false} size="sm" className="text-dense" />
                <span className="relative h-4 w-full" aria-hidden>
                  <span className="absolute inset-y-0 left-1/2 w-px bg-[var(--axis)]" />
                  {r.lo != null && r.hi != null && (
                    <span className="ci-reveal absolute top-1/2 h-[3px] -translate-y-1/2 rounded-full" style={{ left: `${x(r.lo)}%`, width: `${x(r.hi) - x(r.lo)}%`, backgroundColor: MODEL_COLOR[r.key] }} />
                  )}
                  {r.mean != null && (
                    <span className="absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-surface-1" style={{ left: `${x(r.mean)}%`, backgroundColor: MODEL_COLOR[r.key] }} />
                  )}
                </span>
                <span className="num col-span-2 text-caption text-muted-foreground main-sm:col-span-1 main-sm:text-right">
                  <span className="font-semibold text-foreground">{num(r.mean, 3, true)}</span> [{num(r.lo, 3, true)}, {num(r.hi, 3, true)}]
                </span>
              </li>
            ))}
          </ul>
          <div className="mt-1 grid grid-cols-[minmax(0,9.5rem)_1fr] gap-3 main-sm:grid-cols-[minmax(0,11rem)_1fr_9.5rem]" aria-hidden>
            <span />
            <span className="flex justify-between text-[11px] text-muted-foreground"><span>lower than A</span><span>0</span><span>higher than A</span></span>
          </div>
        </div>
      </div>
      <details className="group mt-4 border-t border-border pt-3">
        <summary className="cursor-pointer text-dense font-medium text-text-2 hover:text-foreground">Development period and method</summary>
        <div className="mt-2 grid gap-2 text-caption text-muted-foreground">
          <p>
            Development ({dev[0]?.days ?? "—"} days): {dev.map((d, i) => d && `${MODELS[NEWS_MODELS[i]].letter} ${num(d.mean, 3, true)} [${num(d.intervals.block_20?.[0], 3, true)}, ${num(d.intervals.block_20?.[1], 3, true)}]`).filter(Boolean).join("; ")}.
          </p>
          <p>Ranges come from a circular block bootstrap of the daily differences: 20-day blocks, {baseline.samples.toLocaleString("en-US")} resamples. Other block sizes are on the Comparison page.</p>
          <p>{unseenNote()}</p>
        </div>
      </details>
    </section>
  );
}

// ── headlines from the study period ──────────────────────────────────────────

export function Headlines({ items, from, to }: { items: FeedItem[]; from: string; to: string }) {
  return (
    <section aria-labelledby="headlines-title" className="rounded-xl border border-border bg-surface-1 p-5">
      <header className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="headlines-title" className="text-[15px] leading-6 font-semibold text-foreground">Headlines around this day</h2>
        <Link href={`/news?from=${from}&to=${to}`} className="inline-flex items-center gap-1 text-dense font-medium text-link hover:underline">All articles <ArrowRight className="size-3.5" aria-hidden /></Link>
      </header>
      <p className="mt-0.5 text-dense text-muted-foreground">{fmtDate(from)} to {fmtDate(to)}, with the tone the AI read in them. Context only: they do not change model A&rsquo;s ranking.</p>
      {items.length ? (
        <ul className="mt-3 divide-y divide-border">
          {items.slice(0, 4).map((h) => (
            <li key={h.id} className="grid gap-1 py-2.5 first:pt-0 last:pb-0">
              <div className="flex flex-wrap items-center gap-2 text-caption text-muted-foreground">
                {h.tickers.slice(0, 3).map((t) => <Link key={t} href={`/news-analysis/${t}`} className="num font-semibold text-link hover:underline">{t}</Link>)}
                <span>{fmtDate(h.date)}</span>
                <span>{h.source}</span>
                <ArabicSource />
                <PolarityTag polarity={h.sentiment} className="ms-auto" />
              </div>
              <a href={h.url} target="_blank" rel="noopener noreferrer" dir="rtl" lang="ar" className="ar line-clamp-2 text-right text-dense text-foreground hover:text-link">
                {h.title}
                <ArrowUpRight className="ms-1 inline size-3 text-muted-foreground" aria-hidden />
                <span className="sr-only"> (opens the source in a new tab)</span>
              </a>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-3 flex items-center gap-2 text-dense text-muted-foreground"><Minus className="size-4" aria-hidden />No articles about the 15 companies in these two weeks.</p>
      )}
    </section>
  );
}

