"use client";

import { useMemo } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Legend, LineKey, SwatchKey, TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import { AXIS, fromTime, toTime } from "@/components/charts/series";
import { DASH, date, int, monthShort, num, pct, session } from "@/lib/format";
import { ltrNumbers } from "@/i18n/data-ar";
import { bi } from "@/lib/bi";

const POS = "var(--div-pos)";
const NEG = "var(--div-neg)";
const PRED = { color: "var(--series-price)" };
const ACTUAL = { color: "var(--series-bench)", dash: "4 3" };

function monthTicks(times: { t: number; date: string }[]) {
  const seen = new Set<string>();
  return times.filter((p) => {
    const ym = p.date.slice(0, 7);
    if (seen.has(ym)) return false;
    seen.add(ym);
    return true;
  }).map((p) => p.t);
}

function xAxis(data: { t: number }[], ticks: number[]) {
  return (
    <XAxis dataKey="t" type="number" domain={[data[0]?.t ?? 0, data.at(-1)?.t ?? 1]} ticks={ticks} tickFormatter={(t: number) => monthShort(fromTime(t))} tick={AXIS.tick} stroke={AXIS.stroke} tickLine={false} tickMargin={8} />
  );
}

export type WeekPoint = { week: string; positive: number; neutral: number; negative: number };

/** Weekly article counts by Laya label: positive above the axis, negative below. Neutral is in the tooltip and table. */
export function PulseChart({ weeks }: { weeks: WeekPoint[] }) {
  const data = useMemo(() => weeks.map((w) => ({ ...w, date: w.week, t: toTime(w.week), down: -w.negative })), [weeks]);
  const ticks = useMemo(() => monthTicks(data), [data]);
  const top = Math.max(1, ...weeks.map((w) => Math.max(w.positive, w.negative)));
  const tip = ({ active, payload }: { active?: boolean; payload?: readonly { payload: (typeof data)[number] }[] }) => {
    const p = payload?.[0]?.payload;
    if (!active || !p) return null;
    return (
      <TooltipCard title={bi(`Week of ${date(p.week)}`, `أسبوع ${date(p.week)}`)}>
        <TooltipRow marker={<SwatchKey color={POS} />} label={bi("Positive", "إيجابية")} value={int(p.positive)} />
        <TooltipRow label={bi("Neutral", "محايدة")} value={int(p.neutral)} />
        <TooltipRow marker={<SwatchKey color={NEG} />} label={bi("Negative", "سلبية")} value={int(p.negative)} />
      </TooltipCard>
    );
  };
  return (
    <div className="flex flex-col gap-3">
      <Legend items={[
        { key: "pos", label: bi("Positive articles (above)", "مقالات إيجابية (فوق)"), marker: <SwatchKey color={POS} /> },
        { key: "neg", label: bi("Negative articles (below)", "مقالات سلبية (تحت)"), marker: <SwatchKey color={NEG} /> },
      ]} />
      <div className="h-[240px]" role="img" aria-label={bi("Weekly number of positive articles above the axis and negative articles below it. Use the table view for values.", "العدد الأسبوعي للمقالات الإيجابية فوق المحور والسلبية تحته. استخدم عرض الجدول لرؤية القيم.")}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} stackOffset="sign" margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barCategoryGap={2}>
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            {xAxis(data, ticks)}
            <YAxis domain={[-top, top]} tickFormatter={(v: number) => int(Math.abs(v))} tick={AXIS.tick} stroke="transparent" tickLine={false} width={36} />
            <ReferenceLine y={0} stroke="var(--border-strong)" />
            <Tooltip content={(p) => tip(p as never)} cursor={{ fill: "var(--surface-2)" }} isAnimationActive={false} />
            <Bar dataKey="positive" stackId="s" fill={POS} radius={[4, 4, 0, 0]} isAnimationActive={false} />
            <Bar dataKey="down" stackId="s" fill={NEG} radius={[0, 0, 4, 4]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

export type TimelineDay = {
  date: string;
  rank: number;
  actualRank: number | null;
  articles: number;
  netSentiment: number | null;
  events: number;
  eventSentiment: number | null;
  pending: number;
  riskSignals: number;
};

/** Predicted vs actual volatility rank (1 = most volatile, at the top). Actual is known 20 sessions later. */
export function RankTimeline({ days }: { days: TimelineDay[] }) {
  const data = useMemo(() => days.map((d) => ({ ...d, t: toTime(d.date) })), [days]);
  const ticks = useMemo(() => monthTicks(data), [data]);
  const tip = ({ active, payload }: { active?: boolean; payload?: readonly { payload: (typeof data)[number] }[] }) => {
    const p = payload?.[0]?.payload;
    if (!active || !p) return null;
    return (
      <TooltipCard title={session(p.date)}>
        <TooltipRow marker={<LineKey series={PRED} />} label={bi("Predicted volatility rank", "ترتيب التذبذب المتوقع")} value={`#${p.rank}`} />
        <TooltipRow marker={<LineKey series={ACTUAL} />} label={bi("Actual rank (20 trading days)", "الترتيب الفعلي (20 يوم تداول)")} value={p.actualRank == null ? bi("not known yet", "لم يُعرف بعد") : `#${p.actualRank}`} />
        <TooltipRow label={bi("Articles that day", "مقالات ذلك اليوم")} value={p.articles ? int(p.articles) : DASH} />
      </TooltipCard>
    );
  };
  return (
    <div className="flex flex-col gap-3">
      <Legend items={[
        { key: "pred", label: bi("Predicted volatility rank (price model)", "ترتيب التذبذب المتوقع (نموذج السعر)"), marker: <LineKey series={PRED} /> },
        { key: "act", label: bi("Actual rank, known 20 trading days later", "الترتيب الفعلي، يُعرف بعد 20 يوم تداول"), marker: <LineKey series={ACTUAL} /> },
      ]} />
      <div className="h-[200px]" role="img" aria-label={bi("Predicted and actual volatility rank over time; rank 1 is the most volatile. Use the table view for values.", "ترتيب التذبذب المتوقع والفعلي عبر الزمن؛ المركز 1 هو الأكثر تذبذبًا. استخدم عرض الجدول لرؤية القيم.")}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} syncId="news-company">
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            {xAxis(data, ticks)}
            <YAxis reversed domain={[1, 15]} ticks={[1, 5, 10, 15]} interval={0} tickFormatter={(v: number) => `#${v}`} tick={AXIS.tick} stroke="transparent" tickLine={false} width={36} />
            <ReferenceArea y1={1} y2={3} fill="var(--surface-2)" fillOpacity={0.6} />
            <Tooltip content={(p) => tip(p as never)} cursor={{ stroke: "var(--border-strong)" }} isAnimationActive={false} />
            <Line type="stepAfter" dataKey="actualRank" stroke={ACTUAL.color} strokeDasharray={ACTUAL.dash} strokeWidth={1.5} dot={false} connectNulls={false} isAnimationActive={false} />
            <Line type="stepAfter" dataKey="rank" stroke={PRED.color} strokeWidth={2} dot={false} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="text-caption text-muted-foreground">{bi("Shaded band: the three most volatile places.", "الشريط المظلّل: المراكز الثلاثة الأكثر تذبذبًا.")}</p>
    </div>
  );
}

/**
 * Daily sentiment bars in [−1, 1]; days without news (or without events) are gaps, never 0.
 * `kind` picks the field and the tooltip wording.
 */
export function SentimentBars({ days, kind }: { days: TimelineDay[]; kind: "laya" | "events" }) {
  const key = kind === "laya" ? "netSentiment" : "eventSentiment";
  const data = useMemo(() => days.map((d) => ({ ...d, t: toTime(d.date), v: d[key] })), [days, key]);
  const ticks = useMemo(() => monthTicks(data), [data]);
  const tip = ({ active, payload }: { active?: boolean; payload?: readonly { payload: (typeof data)[number] }[] }) => {
    const p = payload?.[0]?.payload;
    if (!active || !p) return null;
    return (
      <TooltipCard title={session(p.date)}>
        {p.v == null ? (
          <div className="text-muted-foreground">{kind === "laya" ? bi("No news this day (not neutral)", "لا أخبار في هذا اليوم (ليس محايدًا)") : bi("No events this day (not neutral)", "لا أحداث في هذا اليوم (ليس محايدًا)")}</div>
        ) : kind === "laya" ? (
          <>
            <TooltipRow label={bi("Net tone (positive − negative)", "صافي النبرة (الإيجابي − السلبي)")} value={num(p.v, 2, true)} />
            <TooltipRow label={bi("Articles", "المقالات")} value={int(p.articles)} />
          </>
        ) : (
          <>
            <TooltipRow label={bi("Event tone (confidence-weighted)", "نبرة الأحداث (موزونة بالثقة)")} value={num(p.v, 2, true)} />
            <TooltipRow label={bi("Events", "الأحداث")} value={int(p.events)} />
            <TooltipRow label={bi("Pending", "لم تكتمل")} value={int(p.pending)} />
            <TooltipRow label={bi("Risk signals", "إشارات الخطر")} value={int(p.riskSignals)} />
          </>
        )}
      </TooltipCard>
    );
  };
  return (
    <div className="h-[140px]" role="img" aria-label={bi(`${kind === "laya" ? "Net news tone" : "News event tone"} per day, bars above zero are positive and below are negative; gaps are days without ${kind === "laya" ? "news" : "events"}.`, `${kind === "laya" ? "صافي نبرة الأخبار" : "نبرة أحداث الأخبار"} لكل يوم، الأعمدة فوق الصفر إيجابية وتحته سلبية؛ والفراغات أيام بلا ${kind === "laya" ? "أخبار" : "أحداث"}.`)}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: 0 }} syncId="news-company" barCategoryGap={1}>
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          {xAxis(data, ticks)}
          <YAxis domain={[-1, 1]} ticks={[-1, 0, 1]} tickFormatter={(v: number) => num(v, 0, v > 0)} tick={AXIS.tick} stroke="transparent" tickLine={false} width={36} />
          <ReferenceLine y={0} stroke="var(--border-strong)" />
          <Tooltip content={(p) => tip(p as never)} cursor={{ fill: "var(--surface-2)" }} isAnimationActive={false} />
          <Bar dataKey="v" isAnimationActive={false} minPointSize={0}>
            {data.map((d) => (
              <Cell key={d.t} fill={(d.v ?? 0) >= 0 ? POS : NEG} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export type MarketWeek = { week: string; articles: number; volatility: number; negativeShare: number | null };

const NEWS = "var(--series-news)";
const VOL = "var(--series-price)";

/**
 * Weekly news volume and volatility as two charts on one time axis (never two y-scales on one
 * chart). Hovering either shows the same week in both.
 */
export function NewsVolatilityCharts({ weeks }: { weeks: MarketWeek[] }) {
  const data = useMemo(() => weeks.map((w) => ({ ...w, date: w.week, t: toTime(w.week), volPct: w.volatility * 100 })), [weeks]);
  const ticks = useMemo(() => monthTicks(data), [data]);
  const tip = ({ active, payload }: { active?: boolean; payload?: readonly { payload: (typeof data)[number] }[] }) => {
    const p = payload?.[0]?.payload;
    if (!active || !p) return null;
    return (
      <TooltipCard title={bi(`Week of ${date(p.week)}`, `أسبوع ${date(p.week)}`)}>
        <TooltipRow marker={<SwatchKey color={NEWS} />} label={bi("Articles", "المقالات")} value={int(p.articles)} />
        <TooltipRow marker={<LineKey series={{ color: VOL }} />} label={bi("Typical daily move", "التحرك اليومي المعتاد")} value={bi(`±${num(p.volPct, 2)}%`, ltrNumbers(`±${num(p.volPct, 2)}%`))} />
        <TooltipRow label={bi("Negative share", "نسبة السلبي")} value={p.negativeShare == null ? DASH : pct(p.negativeShare, 0)} />
      </TooltipCard>
    );
  };
  const common = { data, margin: { top: 8, right: 8, bottom: 0, left: 0 }, syncId: "news-vol" } as const;
  return (
    <div className="grid gap-4">
      <div>
        <p className="mb-1 flex items-center gap-2 text-caption text-muted-foreground"><SwatchKey color={NEWS} /> {bi("Articles per week, all 15 companies", "المقالات في كل أسبوع، الشركات الخمس عشرة كلها")}</p>
        <div className="h-[150px]" role="img" aria-label={bi("Articles per week. Use the table view for values.", "المقالات في كل أسبوع. استخدم عرض الجدول لرؤية القيم.")}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart {...common} barCategoryGap={2}>
              <CartesianGrid vertical={false} stroke="var(--grid)" />
              {xAxis(data, ticks)}
              <YAxis tick={AXIS.tick} stroke="transparent" tickLine={false} width={40} allowDecimals={false} />
              <Tooltip content={(p) => tip(p as never)} cursor={{ fill: "var(--surface-2)" }} isAnimationActive={false} />
              <Bar dataKey="articles" fill={NEWS} radius={[4, 4, 0, 0]} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
      <div>
        <p className="mb-1 flex items-center gap-2 text-caption text-muted-foreground"><LineKey series={{ color: VOL }} /> {bi("Typical daily price move that week, average of the 15 companies", "الحركة اليومية المعتادة للسعر في ذلك الأسبوع، متوسط الشركات الخمس عشرة")}</p>
        <div className="h-[150px]" role="img" aria-label={bi("Average weekly volatility in percent. Use the table view for values.", "متوسط التذبذب الأسبوعي بالنسبة المئوية. استخدم عرض الجدول لرؤية القيم.")}>
          <ResponsiveContainer width="100%" height="100%">
            <LineChart {...common}>
              <CartesianGrid vertical={false} stroke="var(--grid)" />
              {xAxis(data, ticks)}
              <YAxis tick={AXIS.tick} stroke="transparent" tickLine={false} width={40} tickFormatter={(v: number) => `${num(v, 1)}%`} domain={[0, "auto"]} />
              <Tooltip content={(p) => tip(p as never)} cursor={{ stroke: "var(--border-strong)" }} isAnimationActive={false} />
              <Line type="monotone" dataKey="volPct" stroke={VOL} strokeWidth={2} dot={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}
