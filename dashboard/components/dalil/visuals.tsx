"use client";

/**
 * Cards for Dalil's answers. They only lay out the server's `visual` block: every string was formatted on the server
 * and passed the same number check as the answer text; numbers are used only for bar lengths. Volatility uses the
 * app's sequential scale (never green / red), always with the group's word and icon; raising / lowering a score uses
 * the explainability page's two colours with a + / − sign. Every card's text is readable as text (no chart-only data).
 */
import { ArrowRight, MoveDown, MoveUp, ShieldCheck, TriangleAlert, Waves, type LucideIcon } from "lucide-react";
import { MODEL_COLOR, BASELINE_COLOR } from "@/lib/models";
import { cn } from "@/lib/utils";
import type { DalilVisual, Light } from "./types";

const GROUP: Record<Light, { bar: string; tag: string; icon: LucideIcon }> = {
  red: { bar: "var(--seq-5)", tag: "bg-[var(--seq-5)] text-white dark:text-[#0e0e14]", icon: TriangleAlert },
  yellow: { bar: "var(--seq-3)", tag: "bg-[var(--seq-3)] text-[#14163a] dark:text-white", icon: Waves },
  green: { bar: "var(--seq-2)", tag: "bg-[var(--seq-1)] text-foreground", icon: ShieldCheck },
};
const RISKIER = "var(--div-neg)";
const CALMER = "var(--div-pos)";

export function GroupTag({ light, label }: { light: Light; label: string }) {
  const { tag, icon: Icon } = GROUP[light];
  return (
    <span className={cn("inline-flex h-6 items-center gap-1 rounded-md px-1.5 text-[11.5px] font-semibold whitespace-nowrap", tag)}>
      <Icon className="size-3" aria-hidden />
      {label}
    </span>
  );
}

export function Visual({ v, lang }: { v: DalilVisual; lang: "en" | "ar" }) {
  switch (v.kind) {
    case "ranking": return <RankingCard v={v} lang={lang} />;
    case "why": return <WhyCard v={v} lang={lang} />;
    case "rank_change": return <RankChangeCard v={v} lang={lang} />;
    case "pva": return <PvaCard v={v} lang={lang} />;
    case "companies": return <CompaniesCard v={v} lang={lang} />;
    case "models": return <ModelsCard v={v} lang={lang} />;
    case "news_help": return <NewsHelpCard v={v} lang={lang} />;
  }
}

/** A rank as the server formatted it, read back only to place a marker (never shown as a new number). */
const place = (s: string) => Number.parseInt(s.replace(/\D/g, ""), 10) || 0;

function Card({ title, aside, children }: { title: React.ReactNode; aside?: React.ReactNode; children: React.ReactNode }) {
  return (
    <figure className="@container overflow-hidden rounded-2xl border border-border bg-surface-1">
      <figcaption className="flex items-center justify-between gap-2 border-b border-border bg-surface-2/60 px-3.5 py-2 text-[12px] text-muted-foreground">
        <span className="font-medium text-text-2">{title}</span>
        {aside}
      </figcaption>
      {children}
    </figure>
  );
}

function RankingCard({ v, lang }: { v: Extract<DalilVisual, { kind: "ranking" }>; lang: "en" | "ar" }) {
  const ar = lang === "ar";
  const max = Math.max(...v.rows.map((r) => r.value ?? 0), 1e-9);
  return (
    <Card
      title={v.order === "least" ? (ar ? "الأقل تذبذبًا أولًا" : "Least volatile first") : ar ? "ترتيب التذبذب المتوقع" : "Expected volatility ranking"}
      aside={<bdi className="num">{v.date}</bdi>}
    >
      <ol className="divide-y divide-border" aria-label={ar ? "الترتيب" : "Ranking"}>
        {v.rows.map((r, i) => (
          <li key={r.ticker} className="grid grid-cols-[2rem_minmax(0,1fr)_auto] items-center gap-x-3 px-3.5 py-2.5 sm:grid-cols-[2rem_minmax(0,1fr)_7.5rem_auto]">
            <span className="num flex size-8 items-center justify-center rounded-full bg-surface-3 text-[13px] font-semibold text-foreground">
              <span className="sr-only">{ar ? "المركز " : "Rank "}</span><bdi>{r.rank}</bdi>
            </span>
            <span className="min-w-0">
              <span className="flex items-center gap-2">
                <bdi className="num font-semibold text-foreground">{r.ticker}</bdi>
                <GroupTag light={r.light} label={r.group} />
              </span>
              {r.name && <span className="mt-0.5 block truncate text-[12px] text-muted-foreground">{r.name}</span>}
            </span>
            <span aria-hidden dir="ltr" className="hidden h-2 overflow-hidden rounded-full bg-surface-3 sm:block">
              {r.value !== null && (
                <span className="dalil-bar-grow block h-full rounded-full" style={{ width: `${Math.max(6, (r.value / max) * 100)}%`, background: GROUP[r.light].bar, animationDelay: `${i * 60}ms` }} />
              )}
            </span>
            <span className="num text-end text-[12.5px] whitespace-nowrap text-text-2">
              <span className="sr-only">{ar ? "التذبذب اليومي " : "Daily volatility "}</span>
              <bdi>{r.volatility ?? "—"}</bdi>
            </span>
          </li>
        ))}
      </ol>
      <p className="border-t border-border px-3.5 py-1.5 text-[11.5px] text-muted-foreground">
        {ar ? "الشريط: التذبذب اليومي خلال آخر 20 جلسة، مقارنة بأعلى شركة في القائمة." : "Bar: daily volatility over the last 20 sessions, relative to the highest in this list."}
      </p>
    </Card>
  );
}

function WhyCard({ v, lang }: { v: Extract<DalilVisual, { kind: "why" }>; lang: "en" | "ar" }) {
  const ar = lang === "ar";
  return (
    <Card title={ar ? "ما الذي حرّك الدرجة" : "What moved the score"}>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-3.5 pt-3 pb-2">
        <div className="flex items-center gap-2.5">
          <span className="num flex size-11 flex-col items-center justify-center rounded-xl bg-surface-3 leading-none">
            <bdi className="text-[16px] font-bold text-foreground">{v.rank}</bdi>
            <span className="mt-0.5 text-[10px] text-muted-foreground">{ar ? "من " : "of "}<bdi>{v.total}</bdi></span>
          </span>
          <span className="min-w-0">
            <bdi className="num block font-semibold text-foreground">{v.ticker}</bdi>
            {v.name && <span className="block truncate text-[12px] text-muted-foreground">{v.name}</span>}
          </span>
        </div>
        <GroupTag light={v.light} label={v.group} />
        <p className="ms-auto text-[12px] text-muted-foreground">
          {ar ? "مقارنة بمتوسط الشركات: " : "Versus the average company: "}
          <bdi className="num font-semibold text-foreground">{v.from_average}</bdi>
        </p>
      </div>
      <FactorBars bars={v.bars} lang={lang} />
    </Card>
  );
}

function FactorBars({ bars, lang }: { bars: { label: string; display: string; value: number }[]; lang: "en" | "ar" }) {
  const ar = lang === "ar";
  const max = Math.max(...bars.map((b) => Math.abs(b.value)), 1e-9);
  return (
    <>
        <ul className="grid gap-2 px-3.5 pt-1 pb-3" aria-label={ar ? "العوامل" : "Factors"}>
          {bars.map((b, i) => {
            const up = b.value > 0;
            const w = Math.max(4, (Math.abs(b.value) / max) * 50);
            return (
              <li key={b.label} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 @lg:grid-cols-[minmax(0,13rem)_minmax(0,1fr)_4.5rem]">
                <span className="text-[12.5px] text-text-2 @lg:truncate" title={b.label}>{b.label}</span>
                <span aria-hidden dir="ltr" className="relative col-span-2 row-start-2 h-3 @lg:col-span-1 @lg:col-start-2 @lg:row-start-1">
                  <span className="absolute inset-y-0 start-1/2 w-px bg-border-strong" />
                  <span
                    className="dalil-bar-grow absolute inset-y-0 rounded-full"
                    style={{
                      background: up ? RISKIER : CALMER,
                      width: `${w}%`,
                      insetInlineStart: up ? "50%" : `${50 - w}%`,
                      transformOrigin: up ? "left" : "right",
                      animationDelay: `${i * 70}ms`,
                    }}
                  />
                </span>
                <span className="num text-end text-[12.5px] font-semibold whitespace-nowrap text-foreground">
                  <span className="sr-only">{up ? (ar ? "يرفع " : "raises ") : ar ? "يخفض " : "lowers "}</span>
                  <bdi>{b.display}</bdi>
                </span>
              </li>
            );
          })}
        </ul>
        <p className="flex flex-wrap gap-x-4 gap-y-1 border-t border-border px-3.5 py-1.5 text-[11.5px] text-muted-foreground">
          <span className="inline-flex items-center gap-1.5"><span aria-hidden className="size-2 rounded-full" style={{ background: RISKIER }} />{ar ? "يرفع الدرجة (+)" : "Raises the score (+)"}</span>
          <span className="inline-flex items-center gap-1.5"><span aria-hidden className="size-2 rounded-full" style={{ background: CALMER }} />{ar ? "يخفض الدرجة (−)" : "Lowers the score (−)"}</span>
        </p>
    </>
  );
}

function RankBox({ rank, total, caption, lang, strong }: { rank: string; total: string; caption: string; lang: "en" | "ar"; strong?: boolean }) {
  return (
    <span className="flex flex-col items-center gap-1">
      <span className={cn("num flex size-12 flex-col items-center justify-center rounded-xl leading-none", strong ? "bg-primary/15 ring-1 ring-primary/40" : "bg-surface-3")}>
        <bdi className="text-[17px] font-bold text-foreground">{rank}</bdi>
        <span className="mt-0.5 text-[10px] text-muted-foreground">{lang === "ar" ? "من " : "of "}<bdi>{total}</bdi></span>
      </span>
      <span className="max-w-[7rem] text-center text-[11px] leading-4 text-muted-foreground"><bdi>{caption}</bdi></span>
    </span>
  );
}

function RankChangeCard({ v, lang }: { v: Extract<DalilVisual, { kind: "rank_change" }>; lang: "en" | "ar" }) {
  const ar = lang === "ar";
  const Move = v.moved === "up" ? MoveUp : v.moved === "down" ? MoveDown : null;
  return (
    <Card title={ar ? "كيف تغيّر الترتيب" : "How the rank changed"}>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-3 px-3.5 pt-3 pb-2">
        <span className="min-w-0">
          <bdi className="num block font-semibold text-foreground">{v.ticker}</bdi>
          {v.name && <span className="block max-w-[14rem] truncate text-[12px] text-muted-foreground">{v.name}</span>}
        </span>
        {/* Time runs left to right in both languages: the earlier day is always on the left. */}
        <span dir="ltr" className="flex items-start gap-2">
          <RankBox rank={v.rank_from} total={v.total} caption={v.from_date} lang={lang} />
          <ArrowRight className="mt-4 size-4 shrink-0 text-muted-foreground" aria-hidden />
          <RankBox rank={v.rank_to} total={v.total} caption={v.to_date} lang={lang} strong />
        </span>
        <span className="inline-flex items-center gap-1 rounded-full border border-border bg-surface-2 px-2.5 py-1 text-[12px] font-medium text-foreground">
          {Move && <Move className="size-3.5" aria-hidden />}
          <bdi>{v.moved_label}</bdi>
        </span>
      </div>
      {v.bars.length > 0 && (
        <>
          <p className="px-3.5 pt-1 pb-1.5 text-[12px] font-medium text-text-2">{ar ? "ما الذي غيّر الدرجة بين اليومين" : "What changed the score between the two days"}</p>
          <FactorBars bars={v.bars} lang={lang} />
        </>
      )}
    </Card>
  );
}

/** Predicted vs actual: the two ranks side by side, and a strip of every position with both marked. */
function PvaCard({ v, lang }: { v: Extract<DalilVisual, { kind: "pva" }>; lang: "en" | "ar" }) {
  const ar = lang === "ar";
  const total = Math.max(place(v.total), 1);
  const pos = (s: string) => `${((place(s) - 0.5) / total) * 100}%`;
  return (
    <Card title={ar ? "المتوقع مقابل ما حدث" : "Predicted vs what happened"} aside={<bdi className="num">{v.date}</bdi>}>
      <ul className="divide-y divide-border" aria-label={ar ? "الشركات" : "Companies"}>
        {v.rows.map((r) => (
          <li key={r.ticker} className="grid gap-x-4 gap-y-2 px-3.5 py-3 @md:grid-cols-[minmax(0,11rem)_15rem_minmax(0,1fr)] @md:items-center">
            <span className="min-w-0">
              <bdi className="num block font-semibold text-foreground">{r.ticker}</bdi>
              {r.name && <span className="block truncate text-[12px] text-muted-foreground">{r.name}</span>}
            </span>
            <span className="flex items-start gap-3">
              <RankBox rank={r.predicted} total={v.total} caption={ar ? "المتوقع" : "Predicted"} lang={lang} strong />
              <RankBox rank={r.actual} total={v.total} caption={ar ? "الفعلي" : "Actual"} lang={lang} />
              <span className="mt-3 text-[12px] whitespace-nowrap text-text-2">
                {r.off_value === 0 ? (ar ? "مطابق تمامًا" : "Exact match") : <>{ar ? "الفرق " : "Off by "}<bdi className="num font-semibold text-foreground">{r.off}</bdi></>}
              </span>
            </span>
            <span aria-hidden dir="ltr" className="relative h-6">
              <span className="absolute inset-x-0 top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-surface-3" />
              <span className="absolute top-1/2 size-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-foreground bg-background " style={{ insetInlineStart: pos(r.actual) }} />
              <span className="absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-primary " style={{ insetInlineStart: pos(r.predicted) }} />
            </span>
          </li>
        ))}
      </ul>
      <p className="flex flex-wrap gap-x-4 gap-y-1 border-t border-border px-3.5 py-1.5 text-[11.5px] text-muted-foreground">
        <span className="inline-flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-full bg-primary" />{ar ? "المتوقع" : "Predicted"}</span>
        <span className="inline-flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-full border-2 border-foreground" />{ar ? "الفعلي" : "Actual"}</span>
        <span>{ar ? "الشريط: المراكز من الأعلى تذبذبًا إلى الأقل." : "Strip: positions from most to least volatile."}</span>
      </p>
    </Card>
  );
}

function CompaniesCard({ v, lang }: { v: Extract<DalilVisual, { kind: "companies" }>; lang: "en" | "ar" }) {
  const ar = lang === "ar";
  const max = Math.max(...v.cards.map((c) => c.value ?? 0), 1e-9);
  return (
    <Card title={ar ? "مقارنة الشركات" : "Companies side by side"} aside={<bdi className="num">{v.date}</bdi>}>
      <ul className="grid gap-2 p-2.5 @md:grid-cols-2 @3xl:grid-cols-3" aria-label={ar ? "الشركات" : "Companies"}>
        {v.cards.map((c, i) => (
          <li key={c.ticker} className="flex min-w-0 flex-col gap-2 rounded-xl border border-border bg-surface-2/50 p-3">
            <span className="flex items-start justify-between gap-2">
              <span className="min-w-0">
                <bdi className="num block font-semibold text-foreground">{c.ticker}</bdi>
                {c.name && <span className="block truncate text-[12px] text-muted-foreground" title={c.name}>{c.name}</span>}
              </span>
              <span className="num shrink-0 rounded-lg bg-surface-3 px-2 py-1 text-[12px] text-text-2">
                {ar ? "المركز " : "Rank "}<bdi className="font-bold text-foreground">{c.rank}</bdi>
                <span className="text-muted-foreground">{ar ? " من " : " of "}<bdi>{v.total}</bdi></span>
              </span>
            </span>
            <span className="self-start"><GroupTag light={c.light} label={c.group} /></span>
            <span className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-2">
              <span aria-hidden dir="ltr" className="h-2 overflow-hidden rounded-full bg-surface-3">
                {c.value !== null && <span className="dalil-bar-grow block h-full rounded-full" style={{ width: `${Math.max(6, (c.value / max) * 100)}%`, background: GROUP[c.light].bar, animationDelay: `${i * 60}ms` }} />}
              </span>
              <span className="num text-[12.5px] whitespace-nowrap text-text-2">
                <span className="sr-only">{ar ? "التذبذب اليومي " : "Daily volatility "}</span><bdi>{c.volatility ?? "—"}</bdi>
              </span>
            </span>
            {c.actual !== null && (
              <span className="text-[12px] text-muted-foreground">
                {ar ? "المركز الفعلي: " : "Actual rank: "}<bdi className="num font-semibold text-foreground">{c.actual}</bdi>
              </span>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** Top-3 score per model on the unseen days, on a fixed 0 to 1 scale, with the naive baseline and random order marked. */
function ModelsCard({ v, lang }: { v: Extract<DalilVisual, { kind: "models" }>; lang: "en" | "ar" }) {
  const ar = lang === "ar";
  const x = (n: number) => `${Math.min(Math.max(n, 0), 1) * 100}%`;
  const refs = (
    <>
      <span className="absolute inset-y-[-4px] w-0 border-s-2 border-dashed" style={{ insetInlineStart: x(v.baseline.value), borderColor: BASELINE_COLOR }} />
      <span className="absolute inset-y-[-4px] w-0 border-s-2 border-dotted border-muted-foreground" style={{ insetInlineStart: x(v.random.value) }} />
    </>
  );
  return (
    <Card title={ar ? "درجة أعلى 3 لكل نموذج" : "Top-3 score by model"} aside={<bdi>{v.period}</bdi>}>
      <ul className="grid gap-2.5 px-3.5 pt-3 pb-3" aria-label={ar ? "النماذج" : "Models"}>
        {v.bars.map((b, i) => (
          <li key={b.key} className="grid grid-cols-[minmax(0,1fr)_3rem] items-center gap-x-3 gap-y-1 @lg:grid-cols-[minmax(0,18rem)_minmax(0,1fr)_3rem]">
            <span className="flex min-w-0 items-center gap-2 text-[12.5px] text-text-2">
              <span aria-hidden className="size-2.5 shrink-0 rounded-sm" style={{ background: MODEL_COLOR[b.key] }} />
              <span className="truncate" title={b.label}>{b.label}</span>
              {b.early && <span className="shrink-0 rounded border border-border px-1 text-[10px] text-muted-foreground">{ar ? "بحث أولي" : "Early"}</span>}
            </span>
            <span aria-hidden dir="ltr" className="relative col-span-2 row-start-2 h-3 @lg:col-span-1 @lg:col-start-2 @lg:row-start-1">
              <span className="absolute inset-0 rounded-full bg-surface-3" />
              <span className="dalil-bar-grow absolute inset-y-0 start-0 rounded-full" style={{ width: x(b.value), background: MODEL_COLOR[b.key], transformOrigin: "left", animationDelay: `${i * 70}ms` }} />
              {refs}
            </span>
            <span className="num text-end text-[12.5px] font-semibold text-foreground"><bdi>{b.display}</bdi></span>
          </li>
        ))}
      </ul>
      <p className="flex flex-wrap gap-x-4 gap-y-1 border-t border-border px-3.5 py-1.5 text-[11.5px] text-muted-foreground">
        <span className="inline-flex items-center gap-1.5"><span aria-hidden className="h-3 w-0 border-s-2 border-dashed" style={{ borderColor: BASELINE_COLOR }} />{v.baseline.label}: <bdi className="num text-foreground">{v.baseline.display}</bdi></span>
        <span className="inline-flex items-center gap-1.5"><span aria-hidden className="h-3 w-0 border-s-2 border-dotted border-muted-foreground" />{v.random.label}: <bdi className="num text-foreground">{v.random.display}</bdi></span>
        <span>{ar ? "المقياس من 0 إلى 1." : "Scale 0 to 1."}</span>
      </p>
    </Card>
  );
}

/** Each news model's difference from model A, with its 95% range, around a zero line. */
function NewsHelpCard({ v, lang }: { v: Extract<DalilVisual, { kind: "news_help" }>; lang: "en" | "ar" }) {
  const ar = lang === "ar";
  // The scale runs from the lowest range end to the highest, always including zero, with a little room each side.
  const lo = Math.min(0, ...v.rows.map((r) => r.low));
  const hi = Math.max(0, ...v.rows.map((r) => r.high));
  const pad = Math.max(hi - lo, 1e-9) * 0.08;
  const x = (n: number) => `${((n - lo + pad) / (hi - lo + 2 * pad)) * 100}%`;
  const width = (a: number, b: number) => `${((b - a) / (hi - lo + 2 * pad)) * 100}%`;
  return (
    <Card title={ar ? "الفرق عن النموذج A (السعر فقط)" : "Difference from model A (prices only)"}>
      <ul className="grid gap-3 px-3.5 pt-3 pb-3" aria-label={ar ? "نماذج الأخبار" : "News models"}>
        <li aria-hidden dir="ltr" className="hidden h-3 @lg:grid @lg:grid-cols-[minmax(0,16rem)_minmax(0,1fr)_8.5rem] @lg:gap-x-3">
          <span className="relative col-start-2"><span className="num absolute -translate-x-1/2 text-[10.5px] leading-3 text-muted-foreground " style={{ insetInlineStart: x(0) }}>0</span></span>
        </li>
        {v.rows.map((r) => (
          <li key={r.key} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1.5 @lg:grid-cols-[minmax(0,16rem)_minmax(0,1fr)_8.5rem]">
            <span className="flex min-w-0 items-center gap-2 text-[12.5px] text-text-2">
              <span aria-hidden className="size-2.5 shrink-0 rounded-full" style={{ background: MODEL_COLOR[r.key] }} />
              <span className="truncate" title={r.label}>{r.label}</span>
            </span>
            <span aria-hidden dir="ltr" className="relative col-span-2 row-start-2 h-5 @lg:col-span-1 @lg:col-start-2 @lg:row-start-1">
              <span className="absolute inset-y-0 w-px bg-border-strong" style={{ insetInlineStart: x(0) }} />
              <span className="absolute top-1/2 h-0.5 -translate-y-1/2 rounded-full bg-muted-foreground/70" style={{ insetInlineStart: x(r.low), width: width(r.low, r.high) }} />
              <span className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-surface-1 " style={{ insetInlineStart: x(r.mean), background: MODEL_COLOR[r.key] }} />
            </span>
            <span className="num text-end text-[12px] whitespace-nowrap text-text-2">
              <bdi className="font-semibold text-foreground">{r.display}</bdi> <bdi className="text-muted-foreground">{r.range}</bdi>
            </span>
          </li>
        ))}
      </ul>
      <p className="flex flex-wrap gap-x-4 gap-y-1 border-t border-border px-3.5 py-1.5 text-[11.5px] text-muted-foreground">
        <span>{ar ? "النقطة: الفرق. الخط: نطاق 95%. يسار الصفر (−): أقل من السعر وحده." : "Dot: difference. Line: 95% range. Left of zero (−): lower than prices alone."}</span>
      </p>
    </Card>
  );
}
