"use client";

import { useMemo } from "react";
import { Area, AreaChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { LineKey, SwatchKey, TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import { AXIS } from "@/components/charts/series";
import { date, int, monthShort } from "@/lib/format";
import { compareMetric, fmtMetric, METRICS, type MetricId } from "@/lib/metrics";
import { bi } from "@/lib/bi";
import { MODELS, PERIOD_LABEL } from "@/lib/models";

export type DailyScore = { date: string; period: string; price: number; news: number };

const PRICE = "var(--series-price)";
const SENT = "var(--series-news)";
const SAME = "var(--surface-3)";
/** Read when used (not at import), so it follows the app language. */
const priceLabel = () => MODELS.price.label;

/** "sentiment" stands for whichever tested model is compared with the price model. */
type Winner = "price" | "sentiment" | "same";
const winner = (m: MetricId, d: DailyScore): Winner => {
  const c = compareMetric(m, d.price, d.news);
  return c > 0 ? "price" : c < 0 ? "sentiment" : "same";
};
const winnerText = (S: string): Record<Winner, string> => ({
  price: bi(`${priceLabel().toLowerCase()} better`, `${priceLabel()} أفضل`),
  sentiment: bi(`${S.toLowerCase()} better`, `${S} أفضل`),
  same: bi("same score", "الدرجة نفسها"),
});

/** Running lead, win counts and month ticks; a plain function so the render stays pure. */
function summarise(daily: DailyScore[], metric: MetricId) {
  const wins = { price: 0, sentiment: 0, same: 0 };
  const ticks: string[] = [];
  const seen = new Set<string>();
  const data: (DailyScore & { i: number; w: Winner; lead: number; split: boolean })[] = [];
  let lead = 0;
  for (let i = 0; i < daily.length; i++) {
    const d = daily[i];
    const w = winner(metric, d);
    wins[w] += 1;
    lead += w === "price" ? 1 : w === "sentiment" ? -1 : 0;
    const m = d.date.slice(0, 7);
    if (!seen.has(m) && Number(d.date.slice(8)) <= 12) ticks.push(d.date);
    seen.add(m);
    data.push({ ...d, i, w, lead, split: i > 0 && daily[i - 1].period !== d.period });
  }
  return { data, wins, ticks };
}

/**
 * Which model ranked better on the chosen metric, day by day. The line is a running count: +1 on a
 * day the price model did better, −1 when the compared model did, unchanged on a tie.
 * One series, one axis; the strip below shows every single day.
 */
export function ScoreChart({ daily, metric, label = MODELS.sentiment.label }: { daily: DailyScore[]; metric: MetricId; label?: string }) {
  const S = label;
  const WINNER_TEXT = winnerText(S);
  const { data, wins, ticks } = useMemo(() => summarise(daily, metric), [daily, metric]);
  const splitDay = data.find((d) => d.split)?.date;
  const final = data.at(-1)?.lead ?? 0;

  const tip = ({ active, payload }: { active?: boolean; payload?: readonly { payload: (typeof data)[number] }[] }) => {
    const p = payload?.[0]?.payload;
    if (!active || !p) return null;
    return (
      <TooltipCard title={`${date(p.date)} · ${bi(PERIOD_NAME(p.period).toLowerCase(), PERIOD_NAME(p.period))}`}>
        <TooltipRow marker={<SwatchKey color={PRICE} />} label={priceLabel()} value={fmtMetric(metric, p.price)} />
        <TooltipRow marker={<SwatchKey color={SENT} />} label={S} value={fmtMetric(metric, p.news)} />
        <TooltipRow label={bi("That day", "ذلك اليوم")} value={WINNER_TEXT[p.w]} />
        <TooltipRow label={bi(`${priceLabel()} ahead by`, `تقدّم ${priceLabel()} بـ`)} value={bi(`${p.lead} days`, `${p.lead} يوم`)} />
      </TooltipCard>
    );
  };

  return (
    <div className="grid gap-4">
      <dl className="grid grid-cols-3 gap-2">
        {([
          ["price", bi(`${priceLabel()} better`, `${priceLabel()} أفضل`), PRICE],
          ["same", bi("Both the same", "متساويان"), SAME],
          ["sentiment", bi(`${S} better`, `${S} أفضل`), SENT],
        ] as const).map(([k, label, color]) => (
          <div key={k} className="rounded-md bg-surface-2 px-3 py-2">
            <dt className="flex items-center gap-1.5 text-caption text-muted-foreground"><SwatchKey color={color} />{label}</dt>
            <dd className="num text-[20px] font-semibold text-foreground">{int(wins[k])} <span className="text-caption font-normal text-muted-foreground">{bi("days", "يوم")}</span></dd>
          </div>
        ))}
      </dl>

      <div>
        <p className="mb-1 flex items-center gap-2 text-caption text-muted-foreground">
          <LineKey series={{ color: PRICE }} />{" "}
          {bi(
            `Days ahead for the ${priceLabel().toLowerCase()} (wins minus losses, running total). Up = ${priceLabel().toLowerCase()} winning${METRICS[metric].lowerIsBetter ? "; lower rank error counts as a win" : ""}.`,
            `أيام تقدّم ${priceLabel()} (أيام الفوز ناقص أيام الخسارة، مجموع متراكم). للأعلى = ${priceLabel()} يفوز${METRICS[metric].lowerIsBetter ? "؛ خطأ الترتيب الأقل يُحتسب فوزًا" : ""}.`,
          )}
        </p>
        <div className="h-[220px]" role="img" aria-label={bi(
          `Running count of days won on ${METRICS[metric].name}: the ${priceLabel().toLowerCase()} ends ${final} days ahead. Use the table view for daily scores.`,
          `العدد المتراكم للأيام التي فاز بها كل نموذج في ${METRICS[metric].name}: ينتهي ${priceLabel()} متقدّمًا بـ${final} يوم. استخدم عرض الجدول للدرجات اليومية.`,
        )}>
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data} margin={{ top: 12, right: 12, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke="var(--grid)" />
              <XAxis dataKey="date" type="category" ticks={ticks} interval={0} tickFormatter={(d: string) => monthShort(d)} tick={AXIS.tick} stroke={AXIS.stroke} tickLine={false} tickMargin={8} />
              <YAxis allowDecimals={false} tick={AXIS.tick} stroke="transparent" tickLine={false} width={36} tickFormatter={(v: number) => (v > 0 ? `+${v}` : `${v}`)} />
              <ReferenceLine y={0} stroke="var(--border-strong)" />
              {splitDay && <ReferenceLine x={splitDay} stroke="var(--border-strong)" strokeDasharray="4 3" label={{ value: bi("unseen test starts", "بداية الاختبار النهائي"), position: "insideTopLeft", fill: "var(--axis)", fontSize: 11 }} />}
              <Tooltip content={(p) => tip(p as never)} cursor={{ stroke: "var(--border-strong)" }} isAnimationActive={false} />
              <Area type="stepAfter" dataKey="lead" stroke={PRICE} strokeWidth={2} fill={PRICE} fillOpacity={0.12} isAnimationActive={false} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div>
        <p className="mb-1.5 text-caption text-muted-foreground">{bi("Every day, in order: which model did better", "كل يوم بالترتيب: أي نموذج كان أفضل")}</p>
        <div className="flex h-4 gap-px overflow-hidden rounded-sm" role="img" aria-label={bi(
          `${wins.price} days ${WINNER_TEXT.price}, ${wins.same} days the same, ${wins.sentiment} days ${WINNER_TEXT.sentiment}`,
          `${wins.price} يوم ${WINNER_TEXT.price}، و${wins.same} يوم متساويان، و${wins.sentiment} يوم ${WINNER_TEXT.sentiment}`,
        )}>
          {data.map((d) => (
            <div key={d.date} title={`${date(d.date)}: ${WINNER_TEXT[d.w]}`}
              className={d.split ? "ml-1.5" : undefined} style={{ flex: 1, background: d.w === "price" ? PRICE : d.w === "sentiment" ? SENT : SAME }} />
          ))}
        </div>
        <div className="mt-1 flex justify-between text-caption text-muted-foreground"><span>{date(data[0]?.date)}</span><span>{date(data.at(-1)?.date)}</span></div>
      </div>
    </div>
  );
}

const AVG_FROM = 5;

type AvgRow = { date: string; period: string; price: number | null; news: number | null; dayPrice: number | null; dayNews: number | null; n: number };

/** Running mean within each period (reset when the unseen test starts); a null row keeps the gap. */
function runningAverage(daily: DailyScore[]) {
  const rows: AvgRow[] = [];
  const ends: { period: string; price: number; news: number; days: number }[] = [];
  let sp = 0, sn = 0, n = 0;
  for (let i = 0; i < daily.length; i++) {
    const d = daily[i];
    if (i > 0 && daily[i - 1].period !== d.period) {
      ends.push({ period: daily[i - 1].period, price: sp / n, news: sn / n, days: n });
      rows.push({ date: `gap-${d.date}`, period: "gap", price: null, news: null, dayPrice: null, dayNews: null, n: 0 });
      sp = sn = n = 0;
    }
    sp += d.price; sn += d.news; n += 1;
    const ready = n >= AVG_FROM; // every day counts; the first few points are not drawn because they swing
    rows.push({ date: d.date, period: d.period, price: ready ? sp / n : null, news: ready ? sn / n : null, dayPrice: d.price, dayNews: d.news, n });
  }
  if (n) ends.push({ period: daily.at(-1)!.period, price: sp / n, news: sn / n, days: n });
  return { rows, ends };
}

const PERIOD_NAME = (p: string) => (p === "final_test" ? PERIOD_LABEL.final_test : PERIOD_LABEL.development);

/**
 * The overall score as it builds up: each point is the average of every day so far in its period,
 * so the last point of each line is the score reported for that period.
 */
export function AverageChart({ daily, metric, label = MODELS.sentiment.label }: { daily: DailyScore[]; metric: MetricId; label?: string }) {
  const S = label;
  const { rows, ends } = useMemo(() => runningAverage(daily), [daily]);
  const ticks = useMemo(() => {
    const seen = new Set<string>();
    const out: string[] = [];
    for (const r of rows) {
      const m = r.date.slice(0, 7);
      if (r.period !== "gap" && !seen.has(m) && Number(r.date.slice(8)) <= 12) out.push(r.date);
      seen.add(m);
    }
    return out;
  }, [rows]);
  const values = rows.flatMap((r) => (r.price == null || r.news == null ? [] : [r.price, r.news]));
  const span = Math.max(...values) - Math.min(...values) || 0.1;
  const step = metric === "rank_error" ? 0.25 : 0.05;
  const lo = Math.floor((Math.min(...values) - span * 0.15) / step) * step;
  const hi = Math.ceil((Math.max(...values) + span * 0.15) / step) * step;
  const f = (v: number | null | undefined) => fmtMetric(metric, v);
  const split = rows.find((r) => r.period === "final_test")?.date;

  const tip = ({ active, payload }: { active?: boolean; payload?: readonly { payload: AvgRow }[] }) => {
    const p = payload?.[0]?.payload;
    if (!active || !p || p.price == null) return null;
    return (
      <TooltipCard title={bi(`${date(p.date)} · ${PERIOD_NAME(p.period).toLowerCase()}, day ${p.n}`, `${date(p.date)} · ${PERIOD_NAME(p.period)}، اليوم ${p.n}`)}>
        <TooltipRow marker={<LineKey series={{ color: PRICE }} />} label={bi(`${priceLabel()}, average so far`, `${priceLabel()}، المتوسط حتى الآن`)} value={f(p.price)} />
        <TooltipRow marker={<LineKey series={{ color: SENT, dash: "5 3" }} />} label={bi(`${S}, average so far`, `${S}، المتوسط حتى الآن`)} value={f(p.news)} />
        <TooltipRow label={bi("That day", "ذلك اليوم")} value={bi(`${f(p.dayPrice)} vs ${f(p.dayNews)}`, `${f(p.dayPrice)} مقابل ${f(p.dayNews)}`)} />
      </TooltipCard>
    );
  };

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap gap-x-5 gap-y-1 text-caption text-muted-foreground">
        <span className="inline-flex items-center gap-2"><LineKey series={{ color: PRICE }} /> {priceLabel()}</span>
        <span className="inline-flex items-center gap-2"><LineKey series={{ color: SENT, dash: "5 3" }} /> {S}</span>
        {METRICS[metric].lowerIsBetter && <span>{bi("Lower is better", "الأقل أفضل")}</span>}
      </div>
      <div className="h-[240px]" role="img" aria-label={bi(
        `Running average ${METRICS[metric].name} of both models. ${ends.map((e) => `${PERIOD_NAME(e.period)}: ${priceLabel().toLowerCase()} ${f(e.price)}, ${S.toLowerCase()} ${f(e.news)}`).join(". ")}. Use the table view for values.`,
        `المتوسط المتراكم لـ${METRICS[metric].name} للنموذجين. ${ends.map((e) => `${PERIOD_NAME(e.period)}: ${priceLabel()} ${f(e.price)}، و${S} ${f(e.news)}`).join(". ")}. استخدم عرض الجدول للقيم.`,
      )}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={rows} margin={{ top: 12, right: 12, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            <XAxis dataKey="date" type="category" ticks={ticks} interval={0} tickFormatter={(d: string) => monthShort(d)} tick={AXIS.tick} stroke={AXIS.stroke} tickLine={false} tickMargin={8} />
            <YAxis domain={[lo, hi]} tickCount={5} tickFormatter={(v: number) => f(v)} tick={AXIS.tick} stroke="transparent" tickLine={false} width={44} />
            {split && <ReferenceLine x={split} stroke="var(--border-strong)" strokeDasharray="4 3" label={{ value: bi("unseen test starts", "بداية الاختبار النهائي"), position: "insideTopLeft", fill: "var(--axis)", fontSize: 11 }} />}
            <Tooltip content={(p) => tip(p as never)} cursor={{ stroke: "var(--border-strong)" }} isAnimationActive={false} />
            <Line type="monotone" dataKey="news" stroke={SENT} strokeWidth={2} strokeDasharray="5 3" dot={false} connectNulls={false} isAnimationActive={false} />
            <Line type="monotone" dataKey="price" stroke={PRICE} strokeWidth={2.5} dot={false} connectNulls={false} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <dl className="grid gap-2 main-sm:grid-cols-2">
        {ends.map((e) => (
          <div key={e.period} className="rounded-md bg-surface-2 px-3 py-2">
            <dt className="text-caption text-muted-foreground">{bi(`${PERIOD_NAME(e.period)}: final average over ${e.days} days`, `${PERIOD_NAME(e.period)}: المتوسط النهائي على ${e.days} يوم`)}</dt>
            <dd className="mt-0.5 flex flex-wrap items-baseline gap-x-4 text-dense">
              <span className="inline-flex items-center gap-1.5"><LineKey series={{ color: PRICE }} />{priceLabel()} <span className="num font-semibold text-foreground">{f(e.price)}</span></span>
              <span className="inline-flex items-center gap-1.5"><LineKey series={{ color: SENT, dash: "5 3" }} />{S} <span className="num font-semibold text-foreground">{f(e.news)}</span></span>
            </dd>
          </div>
        ))}
      </dl>
      <p className="text-caption text-muted-foreground">
        {bi(
          `Lines start on the ${AVG_FROM}th day of each period: an average of just a few days swings a lot, so those points are left out of the drawing but still count in the score. The line restarts when the unseen test begins, because those days are scored separately.`,
          `تبدأ الخطوط في اليوم الـ${AVG_FROM} من كل فترة: متوسط أيام قليلة يتأرجح كثيرًا، لذا تُترك تلك النقاط خارج الرسم لكنها تُحتسب في الدرجة. ويبدأ الخط من جديد مع بداية الاختبار النهائي، لأن تلك الأيام تُقيَّم على حدة.`,
        )}
      </p>
    </div>
  );
}
