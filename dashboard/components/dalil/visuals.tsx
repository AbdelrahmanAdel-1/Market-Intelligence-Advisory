"use client";

/**
 * Cards for Dalil's answers. They only lay out the server's `visual` block: every string was formatted on the server
 * and passed the same number check as the answer text; numbers are used only for bar lengths. Volatility uses the
 * app's sequential scale (never green / red), always with the group's word and icon; raising / lowering a score uses
 * the explainability page's two colours with a + / − sign. Every card's text is readable as text (no chart-only data).
 */
import { ShieldCheck, TriangleAlert, Waves, type LucideIcon } from "lucide-react";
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
  return v.kind === "ranking" ? <RankingCard v={v} lang={lang} /> : <WhyCard v={v} lang={lang} />;
}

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
      title={ar ? "ترتيب التذبذب المتوقع" : "Expected volatility ranking"}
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
            <span aria-hidden className="hidden h-2 overflow-hidden rounded-full bg-surface-3 sm:block">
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
  const max = Math.max(...v.bars.map((b) => Math.abs(b.value)), 1e-9);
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
      <ul className="grid gap-2 px-3.5 pt-1 pb-3" aria-label={ar ? "العوامل" : "Factors"}>
        {v.bars.map((b, i) => {
          const up = b.value > 0;
          const w = Math.max(4, (Math.abs(b.value) / max) * 50);
          return (
            <li key={b.label} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 @lg:grid-cols-[minmax(0,13rem)_minmax(0,1fr)_4.5rem]">
              <span className="text-[12.5px] text-text-2 @lg:truncate" title={b.label}>{b.label}</span>
              <span aria-hidden className="relative col-span-2 row-start-2 h-3 @lg:col-span-1 @lg:col-start-2 @lg:row-start-1">
                <span className="absolute inset-y-0 start-1/2 w-px bg-border-strong" />
                <span
                  className="dalil-bar-grow absolute inset-y-0 rounded-full"
                  style={{
                    background: up ? RISKIER : CALMER,
                    width: `${w}%`,
                    insetInlineStart: up ? "50%" : `${50 - w}%`,
                    transformOrigin: up ? (ar ? "right" : "left") : ar ? "left" : "right",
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
    </Card>
  );
}
