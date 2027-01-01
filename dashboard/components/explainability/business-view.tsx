import { ArrowDown, Banknote, CalendarRange, CircleCheck, CircleDot, CircleX, Clock, Target } from "lucide-react";
import { Panel } from "@/components/data/panel";
import { DayScore } from "@/components/models/day-score";
import { RiskLightTag } from "@/components/risk-ranking/risk-light";
import type { RiskDay, RiskExplanation, RiskLight, RiskScorecard } from "@/lib/data";
import { int, pct } from "@/lib/format";
import { fmtMetric, METRICS, metricUnit, type MetricId } from "@/lib/metrics";
import { bi } from "@/lib/bi";
import { PERIOD_LABEL, unseenNote } from "@/lib/models";
import { cn } from "@/lib/utils";

/** The example position the money figures are worked out on. */
export const POSITION_EGP = 100_000;
const HORIZON = 20;
const money = (share: number) => bi(`EGP ${int(share * POSITION_EGP)}`, `${int(share * POSITION_EGP)} جنيه`);

const USE = (light: RiskLight) => ({
  red: bi("Desks typically watch names like this more closely: smaller position sizes, wider stop distances, more frequent review.", "عادةً تراقب مكاتب التداول أسماء كهذه عن قرب أكثر: مراكز أصغر، ومسافات وقف أوسع، ومراجعة أكثر تكرارًا."),
  yellow: bi("A middle-of-the-pack name: usual position sizes and review routine.", "اسم في منتصف المجموعة: أحجام مراكز ومراجعة معتادة."),
  green: bi("Among the calmest names that day. Calm is not safe: it can still fall, only usually by less.", "من أهدأ الأسماء في ذلك اليوم. الهدوء لا يعني الأمان: قد ينخفض السعر، لكن عادةً بقدر أقل."),
})[light];

type DayRow = RiskDay["rows"][number];

/** One company in money terms: what a typical day and the next 20 sessions could mean, then what happened. */
export function BusinessView({ ticker, rank, total, light, row, provenance }: {
  ticker: string; rank: number; total: number; light: RiskLight; row: DayRow | undefined; provenance?: React.ComponentProps<typeof Panel>["provenance"];
}) {
  const daily = row?.dailyMove20 ?? null;
  const range = daily == null ? null : daily * Math.sqrt(HORIZON);
  const known = row?.actualRank != null;
  const off = known ? Math.abs(row!.actualRank! - rank) : null;
  const call = off == null ? null : off <= 2 ? "right" : off <= 4 ? "close" : "off";
  const CallIcon = call === "right" ? CircleCheck : call === "close" ? CircleDot : CircleX;

  return (
    <Panel
      id="business"
      className="col-span-12 scroll-mt-20"
      title={bi(`${ticker} in business terms`, `${ticker} بلغة الأعمال`)}
      description={bi(`What the ranking means for a position of EGP ${int(POSITION_EGP)} in ${ticker}, and what really happened next.`, `ماذا يعني الترتيب لمركز قيمته ${int(POSITION_EGP)} جنيه في ${ticker}، وماذا حدث فعلًا بعد ذلك.`)}
      provenance={provenance}
      footnote={bi(
        `Worked out on an example position of EGP ${int(POSITION_EGP)}. Typical daily move: the standard deviation of daily price changes over the last 20 sessions. Likely range: the same scaled to ${HORIZON} sessions (√${HORIZON}); about two times in three the price ends inside it. Largest fall: the biggest drop from a peak within the ${HORIZON} sessions. This is not investment advice.`,
        `محسوب على مركز مثال قيمته ${int(POSITION_EGP)} جنيه. التحرك اليومي المعتاد: الانحراف المعياري لتغيّرات السعر اليومية في آخر 20 يوم تداول. النطاق المرجّح: الرقم نفسه محسوبًا على ${HORIZON} يوم تداول (√${HORIZON})؛ وفي نحو مرتين من كل ثلاث ينتهي السعر داخله. أكبر هبوط: أكبر انخفاض من قمة خلال أيام التداول الـ${HORIZON}. هذه ليست نصيحة استثمارية.`,
      )}
    >
      <div className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-2">
        <RiskLightTag light={light} />
        <p className="text-dense text-text-2">{bi("Ranked ", "في المرتبة ")}<span className="font-semibold text-foreground">{bi(`${rank} of ${total}`, `${rank} من ${total}`)}</span>{bi(" for expected price swings. ", " في تقلبات السعر المتوقعة. ")}{USE(light)}</p>
      </div>
      <dl className="grid gap-3 main-sm:grid-cols-2 main-xl:grid-cols-4">
        <Fact icon={Banknote} label={bi("Typical daily move", "التحرك اليومي المعتاد")} value={daily == null ? "—" : `±${pct(daily)}`}
          sub={daily == null ? bi("No recent prices", "لا أسعار حديثة") : <>{bi("about ", "نحو ")}<span className="num font-medium text-foreground">{money(daily)}</span>{bi(" up or down on a normal day", " صعودًا أو هبوطًا في يوم عادي")}</>} />
        <Fact icon={CalendarRange} label={bi(`Likely range, next ${HORIZON} sessions`, `النطاق المرجّح، أيام التداول الـ${HORIZON} القادمة`)} value={range == null ? "—" : `±${pct(range)}`}
          sub={range == null ? bi("No recent prices", "لا أسعار حديثة") : <>{bi("about ", "نحو ")}<span className="num font-medium text-foreground">{money(range)}</span>{bi(" either way, two times in three", " في أي اتجاه، مرتين من كل ثلاث")}</>} />
        <Fact icon={Target} label={bi("Actual rank, 20 sessions later", "المرتبة الفعلية، بعد 20 يوم تداول")} value={known ? bi(`${row!.actualRank} of ${total}`, `${row!.actualRank} من ${total}`) : bi("Not known yet", "غير معروفة بعد")}
          sub={known ? (
            <span className="inline-flex items-center gap-1.5">
              <CallIcon className={cn("size-3.5", call === "off" ? "text-[var(--div-neg)]" : "text-muted-foreground")} aria-hidden />
              {call === "right"
                ? bi(`The call was right: ${off === 0 ? "exact rank" : `${off} place${off === 1 ? "" : "s"} away`}`, `كان التوقع صحيحًا: ${off === 0 ? "المرتبة نفسها بالضبط" : `على بعد ${off} مرتبة`}`)
                : call === "close" ? bi(`The call was close: ${off} places away`, `كان التوقع قريبًا: على بعد ${off} مراتب`) : bi(`The call was off by ${off} places`, `ابتعد التوقع بـ${off} مراتب`)}
            </span>
          ) : <span className="inline-flex items-center gap-1.5"><Clock className="size-3.5" aria-hidden />{bi(`Known ${HORIZON} sessions after this day`, `تُعرف بعد ${HORIZON} يوم تداول من هذا اليوم`)}</span>} />
        <Fact icon={ArrowDown} label={bi("Largest fall that followed", "أكبر هبوط تلا ذلك")} value={row?.largestFall == null ? "—" : pct(-row.largestFall)}
          sub={row?.largestFall == null ? bi(`Known ${HORIZON} sessions after this day`, `يُعرف بعد ${HORIZON} يوم تداول من هذا اليوم`) : <>{bi("at worst ", "في أسوأ الأحوال ")}<span className="num font-medium text-foreground">{money(row.largestFall)}</span>{bi(" below its peak", " تحت قمته")}</>} />
      </dl>
    </Panel>
  );
}

function Fact({ icon: Icon, label, value, sub }: { icon: typeof Banknote; label: string; value: string; sub: React.ReactNode }) {
  return (
    <div className="rounded-md border border-border p-4">
      <dt className="flex items-center gap-1.5 text-caption text-muted-foreground"><Icon className="size-3.5" aria-hidden />{label}</dt>
      <dd className="num mt-1 text-[22px] font-semibold text-foreground">{value}</dd>
      <dd className="mt-0.5 text-caption text-muted-foreground">{sub}</dd>
    </div>
  );
}

/**
 * How right the whole day's ranking was, on the chosen metric, and the plainest check of all:
 * the companies flagged most volatile beside those that really moved most.
 */
export function RankingCheck({ ex, rows, scorecard, metric, modelLabel, provenance }: {
  ex: RiskExplanation; rows: DayRow[]; scorecard: RiskScorecard | null; metric: MetricId; modelLabel: string;
  provenance?: React.ComponentProps<typeof Panel>["provenance"];
}) {
  const m = METRICS[metric];
  const k = metric === "hits_5" || metric === "ndcg_5" ? 5 : 3;
  const actual = new Map(rows.map((r) => [r.ticker, r.actualRank]));
  const modelRank = new Map(ex.companies.map((c) => [c.ticker, c.rank]));
  const known = rows.length > 0 && rows.every((r) => r.actualRank != null);
  const flagged = ex.companies.slice().sort((a, b) => a.rank - b.rank).slice(0, k);
  const really = rows.filter((r) => r.actualRank != null && r.actualRank <= k).sort((a, b) => a.actualRank! - b.actualRank!);
  const hits = flagged.filter((c) => (actual.get(c.ticker) ?? 99) <= k).length;
  const periods = scorecard?.periods ?? [];

  return (
    <Panel
      id="check"
      className="col-span-12 scroll-mt-20"
      title={bi("How right was this ranking?", "ما مدى صحة هذا الترتيب؟")}
      description={bi(
        `The ${modelLabel.toLowerCase()}'s ranking of this day against what really happened over the next ${HORIZON} sessions, measured by ${m.name.toLowerCase()} (${m.label}).`,
        `ترتيب نموذج ${modelLabel} لهذا اليوم مقابل ما حدث فعلًا خلال أيام التداول الـ${HORIZON} التالية، مقيسًا بـ${m.name} (${m.label}).`,
      )}
      provenance={provenance}
    >
      <div className="grid gap-4">
        <DayScore scorecard={scorecard} date={ex.date} metric={metric} />
        {known && (
          <div className="grid gap-3 main-md:grid-cols-2">
            <TopList title={bi(`Flagged most volatile (top ${k})`, `المصنّفة الأكثر تذبذبًا (أول ${k})`)} note={bi(`${hits} of ${k} really were among the ${k} most volatile`, `${hits} من ${k} كانت فعلًا بين الـ${k} الأكثر تذبذبًا`)}
              items={flagged.map((c) => ({ ticker: c.ticker, rank: c.rank, hit: (actual.get(c.ticker) ?? 99) <= k, detail: bi(`actual rank ${actual.get(c.ticker)}`, `المرتبة الفعلية ${actual.get(c.ticker)}`) }))} />
            <TopList title={bi(`Really moved most (top ${k})`, `الأكثر تحركًا فعلًا (أول ${k})`)} note={bi("Known 20 sessions later; the model never saw it", "عُرفت بعد 20 يوم تداول؛ ولم يرها النموذج قط")}
              items={really.map((r) => ({ ticker: r.ticker, rank: r.actualRank!, hit: (modelRank.get(r.ticker) ?? 99) <= k, detail: bi(`model ranked it ${modelRank.get(r.ticker) ?? "—"}`, `رتّبها النموذج ${modelRank.get(r.ticker) ?? "—"}`) }))} />
          </div>
        )}
        {periods.length > 0 && (
          <dl className="grid gap-2 main-sm:grid-cols-2">
            {periods.map((p) => (
              <div key={p.key} className="rounded-md bg-surface-2 px-3 py-2">
                <dt className="text-caption text-muted-foreground">{bi(`${p.key === "final_test" ? PERIOD_LABEL.final_test : PERIOD_LABEL.development}: average over ${p.dates} days`, `${p.key === "final_test" ? PERIOD_LABEL.final_test : PERIOD_LABEL.development}: المتوسط على ${p.dates} يوم`)}</dt>
                <dd className="mt-0.5 text-dense">
                  <span className="num font-semibold text-foreground">{fmtMetric(metric, p.scores[metric])}{metricUnit(metric)}</span>
                  <span className="text-muted-foreground">{bi(" · random ", " · العشوائي ")}{fmtMetric(metric, p.random[metric])}{metricUnit(metric)}</span>
                </dd>
              </div>
            ))}
          </dl>
        )}
        {periods.some((p) => p.key === "final_test") && <p className="text-caption text-muted-foreground">{unseenNote()}</p>}
      </div>
    </Panel>
  );
}

function TopList({ title, note, items }: { title: string; note: string; items: { ticker: string; rank: number; hit: boolean; detail: string }[] }) {
  return (
    <div className="rounded-md border border-border p-4">
      <h3 className="text-dense font-semibold text-foreground">{title}</h3>
      <p className="text-caption text-muted-foreground">{note}</p>
      <ol className="mt-2 grid gap-1">
        {items.map((it) => (
          <li key={it.ticker} className="flex items-center gap-2 text-dense">
            <span className="num w-5 text-end text-muted-foreground">{it.rank}</span>
            {it.hit ? <CircleCheck className="size-4 text-[var(--div-pos)]" aria-label={bi("in both lists", "في القائمتين")} /> : <CircleX className="size-4 text-[var(--div-neg)]" aria-label={bi("not in both lists", "ليست في القائمتين")} />}
            <span className="font-semibold text-foreground">{it.ticker}</span>
            <span className="text-caption text-muted-foreground">{it.detail}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}
