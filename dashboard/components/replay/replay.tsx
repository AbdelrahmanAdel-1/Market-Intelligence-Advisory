"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, Columns2, Pause, Play, Target, ListOrdered } from "lucide-react";
import { ModelLetter } from "@/components/context/model-tag";
import { date as fmtDate } from "@/lib/format";
import { MODEL_COLOR, MODEL_ORDER, MODEL_PARAM, MODELS, outsideLabel, PERIOD_LABEL, type ModelKey } from "@/lib/models";
import { cn } from "@/lib/utils";
import { useTranslations } from "next-intl";

export type ReplaySeries = {
  dates: string[];
  periods: ("development" | "final_test" | null)[];
  /** [day][ticker] in the order of `tickers` */
  ranks: number[][];
  actual: (number | null)[][];
};

type View = "ranking" | "outcome" | "side";
const SPEEDS = [
  { key: "0.5", label: "0.5×", ms: 1600 },
  { key: "1", label: "1×", ms: 800 },
  { key: "2", label: "2×", ms: 400 },
  { key: "4", label: "4×", ms: 200 },
] as const;
const ROW = 40;
const GAP_DAYS = 10;
const DAY = 86_400_000;
const days = (a: string, b: string) => Math.round((Date.parse(b) - Date.parse(a)) / DAY);

const GROUP = (rank: number) => (rank <= 5 ? { label: "High", cls: "bg-[var(--seq-5)] text-white dark:text-[#0e0e14]" } : rank <= 10 ? { label: "Medium", cls: "bg-[var(--seq-3)] text-[#14163a] dark:text-white" } : { label: "Low", cls: "bg-[var(--seq-1)] text-foreground" });

function nearestIndex(dates: string[], d: string) {
  let best = 0;
  for (let i = 0; i < dates.length; i++) if (Math.abs(Date.parse(dates[i]) - Date.parse(d)) < Math.abs(Date.parse(dates[best]) - Date.parse(d))) best = i;
  return best;
}

/**
 * Replay of one model's volatility ranking, day by day: play / pause, speed, previous / next and a slider over
 * the model's own prediction days. Companies slide to their new place. "What happened next" sets the ranking
 * against the actual ranking 20 sessions later; "Side by side" shows two models on the days they share.
 * Every model's history is loaded with the page, so playback never waits for the network.
 */
export function Replay({ model, series, tickers, names, initialDate, initialView, initialOther, company }: {
  model: ModelKey;
  series: Record<ModelKey, ReplaySeries | null>;
  tickers: string[];
  names: Record<string, string>;
  initialDate: string;
  initialView: View;
  initialOther: ModelKey;
  company: string | null;
}) {
  const own = series[model]!;
  const [view, setView] = useState<View>(initialView);
  const [other, setOther] = useState<ModelKey>(initialOther === model ? (MODEL_ORDER.find((k) => k !== model && series[k]) ?? model) : initialOther);
  const [selected, setSelected] = useState<string | null>(company);
  const otherSeries = series[other];

  // Day list: the model's own days, or in side-by-side the days both models have.
  const shared = useMemo(() => {
    if (view !== "side" || !otherSeries) return own.dates;
    const set = new Set(otherSeries.dates);
    return own.dates.filter((d) => set.has(d));
  }, [view, own.dates, otherSeries]);
  const [current, setCurrent] = useState(initialDate);
  const index = Math.max(0, shared.indexOf(current) >= 0 ? shared.indexOf(current) : nearestIndex(shared, current));
  const date = shared[index];
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<(typeof SPEEDS)[number]["key"]>("1");
  const [moved, setMoved] = useState<string | null>(() =>
    shared.includes(initialDate) ? null : `Model ${MODELS[other].letter} has no prediction for ${fmtDate(initialDate)}, so the nearest day both models share, ${fmtDate(shared[nearestIndex(shared, initialDate)])}, is shown.`,
  );

  const at = useCallback((s: ReplaySeries, d: string) => s.dates.indexOf(d), []);
  const ownAt = at(own, date);
  const ranks = own.ranks[ownAt];
  const actual = own.actual[ownAt];
  const prevRanks = index > 0 ? own.ranks[at(own, shared[index - 1])] : null;
  const period = own.periods[ownAt];

  // Keep ?date, ?view, ?vs and ?company in the URL. While playing only the address changes; once paused, the
  // page's server parts (the day's details below) catch up with the shown day.
  const router = useRouter();
  const synced = useRef<string | null>(null);
  useEffect(() => {
    const url = new URL(window.location.href);
    url.searchParams.set("date", date);
    if (view === "ranking") url.searchParams.delete("view");
    else url.searchParams.set("view", view);
    if (view === "side") url.searchParams.set("vs", MODEL_PARAM[other] ?? "price");
    else url.searchParams.delete("vs");
    if (selected) url.searchParams.set("company", selected);
    else url.searchParams.delete("company");
    const target = `${url.pathname}${url.search}`;
    // The server already rendered this first day (snapped to a valid one if needed), so the first state counts as
    // synced: re-fetching would only drop the "moved to the nearest day" notice.
    if (synced.current === null) synced.current = target;
    if (url.href !== window.location.href) window.history.replaceState(window.history.state, "", url);
    if (playing || synced.current === target) return;
    const t = setTimeout(() => {
      synced.current = target;
      router.replace(target, { scroll: false });
    }, 350);
    return () => clearTimeout(t);
  }, [date, view, other, selected, playing, router]);

  // Playback.
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  useEffect(() => {
    if (!playing) return;
    const ms = SPEEDS.find((s) => s.key === speed)!.ms;
    timer.current = setInterval(() => {
      setCurrent((c) => {
        const i = shared.indexOf(c);
        if (i < 0 || i >= shared.length - 1) {
          setPlaying(false);
          return c;
        }
        return shared[i + 1];
      });
    }, ms);
    return () => {
      if (timer.current) clearInterval(timer.current);
    };
  }, [playing, speed, shared]);

  const go = (i: number) => setCurrent(shared[Math.min(shared.length - 1, Math.max(0, i))]);
  const gapBefore = index > 0 && days(shared[index - 1], date) > GAP_DAYS ? shared[index - 1] : null;

  const switchView = (v: View) => {
    setView(v);
    if (v === "side" && otherSeries) {
      const set = new Set(otherSeries.dates);
      if (!set.has(date)) {
        const both = own.dates.filter((d) => set.has(d));
        const to = both[nearestIndex(both, date)];
        setMoved(`Model ${MODELS[other].letter} has no prediction for ${fmtDate(date)}, so the nearest shared day, ${fmtDate(to)}, is shown.`);
        setCurrent(to);
      }
    } else setMoved(null);
  };

  const order = (r: number[]) => tickers.map((t, i) => ({ t, rank: r[i], i })).sort((a, b) => a.rank - b.rank);

  return (
    <section aria-labelledby="replay-title" data-tour="replay" className="rounded-xl border border-border bg-surface-1">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-5 py-4">
        <div className="min-w-0">
          <h2 id="replay-title" className="text-[15px] leading-6 font-semibold text-foreground">Ranking replay</h2>
          <p className="mt-0.5 text-dense text-muted-foreground">Play the ranking through time. Each company slides to its new place; the highest place is the largest expected price moves.</p>
        </div>
        <div role="tablist" aria-label="Replay view" className="inline-flex rounded-lg border border-border bg-surface-2 p-0.5">
          {([
            ["ranking", "Ranking", ListOrdered],
            ["outcome", "What happened next", Target],
            ["side", "Side by side", Columns2],
          ] as const).map(([k, label, Icon]) => (
            <button key={k} type="button" role="tab" aria-selected={view === k} onClick={() => switchView(k)}
              className={cn("inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-[13px] font-medium transition-colors", view === k ? "bg-surface-1 text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground")}>
              <Icon className="size-3.5" aria-hidden />{label}
            </button>
          ))}
        </div>
      </header>

      {/* controls */}
      <div className="grid gap-3 border-b border-border px-5 py-4">
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" onClick={() => { if (!playing && index >= shared.length - 1) setCurrent(shared[0]); setPlaying((p) => !p); }}
            className="inline-flex h-9 items-center gap-1.5 rounded-md bg-primary px-3.5 text-dense font-semibold text-primary-foreground transition-colors hover:bg-primary-hover disabled:opacity-50"
            aria-label={playing ? "Pause the replay" : index >= shared.length - 1 ? "Play the replay from the first day" : "Play the replay"}>
            {playing ? <Pause className="size-4" aria-hidden /> : <Play className="size-4" aria-hidden />}
            {playing ? "Pause" : index >= shared.length - 1 ? "Play from start" : "Play"}
          </button>
          <button type="button" onClick={() => { setPlaying(false); go(index - 1); }} disabled={index === 0} className="inline-flex size-9 items-center justify-center rounded-md border border-border hover:border-border-strong disabled:opacity-40" aria-label="Previous prediction day">
            <ChevronLeft className="size-4" aria-hidden />
          </button>
          <button type="button" onClick={() => { setPlaying(false); go(index + 1); }} disabled={index >= shared.length - 1} className="inline-flex size-9 items-center justify-center rounded-md border border-border hover:border-border-strong disabled:opacity-40" aria-label="Next prediction day">
            <ChevronRight className="size-4" aria-hidden />
          </button>
          <label className="ms-1 inline-flex items-center gap-1.5 text-caption text-muted-foreground">
            Speed
            <select value={speed} onChange={(e) => setSpeed(e.target.value as typeof speed)} className="h-9 rounded-md border border-border bg-surface-1 px-2 text-[13px] text-foreground">
              {SPEEDS.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
            </select>
          </label>
          {view === "side" && (
            <label className="ms-1 inline-flex items-center gap-1.5 text-caption text-muted-foreground">
              Compare with
              <select value={other} onChange={(e) => { setOther(e.target.value as ModelKey); setMoved(null); }} className="h-9 rounded-md border border-border bg-surface-1 px-2 text-[13px] text-foreground">
                {MODEL_ORDER.filter((k) => k !== model && series[k]).map((k) => <option key={k} value={k}>Model {MODELS[k].letter}: {MODELS[k].label}</option>)}
              </select>
            </label>
          )}
          <p className="ms-auto text-right" aria-live="polite">
            <span className="num block text-[15px] font-semibold text-foreground">{fmtDate(date)}</span>
            <span className="block text-caption text-muted-foreground">
              {period ? `${PERIOD_LABEL[period]} period` : outsideLabel()} · day {index + 1} of {shared.length}
            </span>
          </p>
        </div>
        <Timeline dates={shared} periods={shared.map((d) => own.periods[own.dates.indexOf(d)])} index={index} onChange={(i) => { setPlaying(false); go(i); }} />
        {gapBefore && (
          <p className="text-caption text-muted-foreground" role="status">
            Gap: no prediction days between {fmtDate(gapBefore)} and {fmtDate(date)} ({days(gapBefore, date)} calendar days{own.periods[own.dates.indexOf(gapBefore)] === "development" && period === "final_test" ? ", between the development and unseen test periods" : ""}).
          </p>
        )}
        {moved && <p role="status" className="text-caption text-text-2">{moved}</p>}
      </div>

      <div className="px-5 py-4">
        {view === "ranking" && (
          <RankColumn model={model} rows={order(ranks)} prev={prevRanks} actual={actual} names={names} selected={selected} onSelect={setSelected} wide />
        )}
        {view === "side" && otherSeries && (
          <div className="grid gap-6 main-md:grid-cols-2">
            <RankColumn model={model} rows={order(ranks)} prev={prevRanks} actual={null} names={names} selected={selected} onSelect={setSelected} />
            <RankColumn model={other} rows={order(otherSeries.ranks[otherSeries.dates.indexOf(date)])} prev={index > 0 ? otherSeries.ranks[otherSeries.dates.indexOf(shared[index - 1])] : null} actual={null} names={names} selected={selected} onSelect={setSelected} />
            <p className="text-caption text-muted-foreground main-md:col-span-2">Both models on the {shared.length} days they share. Select a company to follow it in both columns.</p>
          </div>
        )}
        {view === "outcome" && <Outcome model={model} tickers={tickers} ranks={ranks} actual={actual} selected={selected} onSelect={setSelected} />}
      </div>

      {selected && (
        <footer className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-border px-5 py-3 text-dense">
          <span className="font-semibold text-foreground">{selected}</span>
          <span className="text-muted-foreground">{names[selected]}</span>
          <span className="num text-text-2">Model {MODELS[model].letter}: rank {ranks[tickers.indexOf(selected)]}{actual[tickers.indexOf(selected)] != null ? `, actually ${actual[tickers.indexOf(selected)]}` : ""}</span>
          <span className="ms-auto flex flex-wrap gap-3">
            <Link href={`/explainability?${new URLSearchParams({ ...(MODEL_PARAM[model] ? { model: MODEL_PARAM[model]! } : {}), date, company: selected })}#change`} className="font-medium text-link hover:underline">Why did the rank change?</Link>
            <Link href={compareWith(model, date, selected, tickers, ranks)} className="font-medium text-link hover:underline">Compare</Link>
            <Link href={`/companies/${selected}`} className="font-medium text-link hover:underline">Company page</Link>
            <button type="button" onClick={() => setSelected(null)} className="text-muted-foreground hover:text-foreground">Clear</button>
          </span>
        </footer>
      )}
    </section>
  );
}

/** Slider over the prediction days, with the periods shaded and long gaps marked. */
function Timeline({ dates, periods, index, onChange }: { dates: string[]; periods: ("development" | "final_test" | null)[]; index: number; onChange: (i: number) => void }) {
  const n = Math.max(1, dates.length - 1);
  const segments: { from: number; to: number; period: string | null }[] = [];
  periods.forEach((p, i) => {
    const last = segments.at(-1);
    if (last && last.period === p) last.to = i;
    else segments.push({ from: i, to: i, period: p });
  });
  const gaps = dates.flatMap((d, i) => (i > 0 && days(dates[i - 1], d) > GAP_DAYS ? [i] : []));
  const t = useTranslations("replay");
  // Time runs left to right in both languages: the bar, the slider and the dates are never mirrored.
  return (
    <div dir="ltr" className="grid gap-1">
      <div className="relative h-2 overflow-hidden rounded-full bg-surface-2" aria-hidden>
        {segments.map((s) => (
          <span key={s.from} className={cn("absolute inset-y-0", s.period === "final_test" ? "bg-[var(--seq-4)]" : s.period === "development" ? "bg-[var(--seq-2)]" : "hatch")}
            style={{ left: `${(s.from / n) * 100}%`, width: `${(Math.max(0.5, s.to - s.from) / n) * 100}%` }} />
        ))}
        {gaps.map((g) => <span key={g} className="absolute inset-y-0 w-[3px] -translate-x-1/2 bg-background" style={{ left: `${((g - 0.5) / n) * 100}%` }} />)}
      </div>
      <input type="range" min={0} max={dates.length - 1} step={1} value={index} onChange={(e) => onChange(Number(e.target.value))}
        aria-label={t("day")} aria-valuetext={`${fmtDate(dates[index])}, ${periods[index] ? PERIOD_LABEL[periods[index]!] : outsideLabel()}`}
        className="w-full accent-[var(--primary)]" />
      <div className="flex flex-wrap justify-between gap-2 text-[11px] text-muted-foreground">
        <span className="num">{fmtDate(dates[0])}</span>
        <span className="flex flex-wrap gap-3">
          <span className="inline-flex items-center gap-1"><span className="inline-block h-2 w-3 rounded-sm bg-[var(--seq-2)]" aria-hidden />{PERIOD_LABEL.development}</span>
          <span className="inline-flex items-center gap-1"><span className="inline-block h-2 w-3 rounded-sm bg-[var(--seq-4)]" aria-hidden />{PERIOD_LABEL.final_test}</span>
          <span className="inline-flex items-center gap-1"><span className="hatch inline-block h-2 w-3 rounded-sm" aria-hidden />{outsideLabel()}</span>
          {gaps.length > 0 && <span className="inline-flex items-center gap-1"><span className="inline-block h-2 w-[3px] bg-foreground/50" aria-hidden />{t("gap")}</span>}
        </span>
        <span className="num">{fmtDate(dates[dates.length - 1])}</span>
      </div>
    </div>
  );
}

/** 15 rows; each company keeps its element and slides to its rank (no motion when reduced motion is on). */
function RankColumn({ model, rows, prev, actual, names, selected, onSelect, wide = false }: {
  model: ModelKey;
  rows: { t: string; rank: number; i: number }[];
  prev: number[] | null;
  actual: (number | null)[] | null;
  names: Record<string, string>;
  selected: string | null;
  onSelect: (t: string | null) => void;
  wide?: boolean;
}) {
  const byTicker = [...rows].sort((a, b) => a.t.localeCompare(b.t));
  return (
    <div>
      <p className="mb-2 flex items-center gap-1.5 text-dense font-semibold text-foreground">
        <ModelLetter model={model} /> Model {MODELS[model].letter}: {MODELS[model].label}
      </p>
      <ol className="relative" style={{ height: rows.length * ROW }} aria-label={`Model ${MODELS[model].letter} ranking`}>
        {byTicker.map((r) => {
          const change = prev ? prev[r.i] - r.rank : 0;
          const g = GROUP(r.rank);
          const isSel = selected === r.t;
          return (
            <li key={r.t} className="absolute inset-x-0 motion-safe:transition-transform motion-safe:duration-500 motion-safe:ease-out" style={{ transform: `translateY(${(r.rank - 1) * ROW}px)`, height: ROW - 4 }}>
              <button type="button" onClick={() => onSelect(isSel ? null : r.t)} aria-pressed={isSel}
                className={cn("flex h-full w-full items-center gap-3 rounded-md border px-3 text-left transition-colors", isSel ? "border-[var(--primary)] bg-surface-3" : "border-transparent bg-surface-2 hover:border-border-strong")}
                style={isSel ? { boxShadow: `inset 3px 0 0 ${MODEL_COLOR[model]}` } : undefined}>
                <span className="num w-6 shrink-0 text-right text-[15px] font-semibold text-foreground">{r.rank}</span>
                <span className="num w-12 shrink-0 font-semibold text-foreground">{r.t}</span>
                {wide && <span className="hidden min-w-0 flex-1 truncate text-dense text-muted-foreground main-sm:block">{names[r.t]}</span>}
                <span className={cn("ms-auto inline-flex h-5 shrink-0 items-center rounded-sm px-1.5 text-[11px] font-semibold", g.cls)}>{g.label}</span>
                <span className="num w-12 shrink-0 text-right text-caption text-muted-foreground" aria-label={change ? `${change > 0 ? "up" : "down"} ${Math.abs(change)} since the previous day` : "no change"}>
                  {change > 0 ? <><ArrowUp className="inline size-3" aria-hidden />{change}</> : change < 0 ? <><ArrowDown className="inline size-3" aria-hidden />{-change}</> : "·"}
                </span>
                {actual && wide && (
                  <span className="num hidden w-24 shrink-0 text-right text-caption text-muted-foreground main-md:block">{actual[r.i] != null ? `actual ${actual[r.i]}` : "actual —"}</span>
                )}
              </button>
            </li>
          );
        })}
      </ol>
      {actual && wide && <p className="mt-2 text-caption text-muted-foreground">Arrows: change since the previous prediction day. &ldquo;Actual&rdquo; is what happened next, known only 20 sessions later; the model never saw it.</p>}
    </div>
  );
}

/** Predicted rank (left) against the actual rank 20 sessions later (right); the biggest misses are drawn strongest. */
function Outcome({ model, tickers, ranks, actual, selected, onSelect }: { model: ModelKey; tickers: string[]; ranks: number[]; actual: (number | null)[]; selected: string | null; onSelect: (t: string | null) => void }) {
  if (actual.every((a) => a == null)) {
    return <p className="rounded-md bg-surface-2 px-4 py-6 text-center text-dense text-muted-foreground">What happened next is not available for this day: the 20 sessions after it run past the end of the study&rsquo;s price data.</p>;
  }
  const rows = tickers.map((t, i) => ({ t, p: ranks[i], a: actual[i], miss: actual[i] == null ? 0 : Math.abs(ranks[i] - actual[i]!) }));
  const misses = [...rows].sort((x, y) => y.miss - x.miss).filter((r) => r.miss >= 3).slice(0, 3).map((r) => r.t);
  const avg = rows.reduce((s, r) => s + r.miss, 0) / rows.length;
  const top3 = rows.filter((r) => r.p <= 3 && r.a != null && r.a <= 3).length;
  const H = 15 * 28;
  const y = (r: number) => (r - 0.5) * 28;
  return (
    <div className="grid gap-4 main-lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <figure className="min-w-0 max-w-[520px]">
        <div className="flex justify-between text-caption font-medium text-muted-foreground"><span>Model {MODELS[model].letter}&rsquo;s rank</span><span>What happened next</span></div>
        <svg viewBox={`0 0 400 ${H}`} className="mt-1 w-full" role="img" aria-label={`Predicted against actual rank. Average miss ${avg.toFixed(1)} places. Biggest misses: ${misses.join(", ") || "none of 3 places or more"}.`}>
          {rows.map((r) => {
            if (r.a == null) return null;
            const strong = misses.includes(r.t) || selected === r.t;
            return (
              <g key={r.t} className="cursor-pointer" onClick={() => onSelect(selected === r.t ? null : r.t)}>
                <line x1={70} x2={330} y1={y(r.p)} y2={y(r.a)} stroke={strong ? MODEL_COLOR[model] : "var(--border-strong)"} strokeWidth={strong ? 2.5 : 1.25} />
                <text x={62} y={y(r.p) + 4} textAnchor="end" className="num fill-[var(--foreground)] text-[11px]" fontWeight={strong ? 700 : 500}>{r.p} {r.t}</text>
                <text x={338} y={y(r.a) + 4} className="num fill-[var(--foreground)] text-[11px]" fontWeight={strong ? 700 : 500}>{r.t} {r.a}</text>
              </g>
            );
          })}
        </svg>
      </figure>
      <div className="grid content-start gap-3">
        <div className="rounded-lg bg-surface-2 p-4">
          <p className="text-caption text-muted-foreground">Average miss</p>
          <p className="num text-[28px] leading-8 font-semibold text-foreground">{avg.toFixed(1)} <span className="text-dense font-normal text-muted-foreground">places</span></p>
          <p className="mt-1 text-caption text-muted-foreground">{top3} of the predicted top 3 were among the 3 most volatile.</p>
        </div>
        <div>
          <p className="text-dense font-semibold text-foreground">Biggest misses</p>
          {misses.length ? (
            <ul className="mt-1 grid gap-1 text-dense">
              {rows.filter((r) => misses.includes(r.t)).sort((a, b) => b.miss - a.miss).map((r) => (
                <li key={r.t} className="num text-text-2"><span className="font-semibold text-foreground">{r.t}</span>: ranked {r.p}, was actually {r.a} ({r.miss} places {r.a! < r.p ? "more volatile" : "calmer"} than expected)</li>
              ))}
            </ul>
          ) : <p className="mt-1 text-dense text-muted-foreground">No company was off by 3 places or more.</p>}
        </div>
        <p className="text-caption text-muted-foreground">Known only 20 sessions after the prediction day; the model never saw these outcomes.</p>
      </div>
    </div>
  );
}

/** Compare page with the selected company and its neighbour in this day's ranking. */
function compareWith(model: ModelKey, date: string, ticker: string, tickers: string[], ranks: number[]) {
  const mine = ranks[tickers.indexOf(ticker)];
  const next = tickers[ranks.indexOf(mine + 1)] ?? tickers[ranks.indexOf(mine - 1)];
  const list = next ? `${ticker},${next}` : ticker;
  return `/companies/compare?${new URLSearchParams({ ...(MODEL_PARAM[model] ? { model: MODEL_PARAM[model]! } : {}), date, companies: list, company: ticker })}`;
}
