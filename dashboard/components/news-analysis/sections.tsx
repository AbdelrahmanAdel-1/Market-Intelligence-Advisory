import Link from "next/link";
import { ArabicSource } from "@/components/news/arabic-source";
import { ArrowUpRight, Clock, TriangleAlert } from "lucide-react";
import { Panel } from "@/components/data/panel";
import type { NewsAgreement, NewsAnalysis, NewsResearch, NewsCompanyRow, NewsEvent, Provenance } from "@/lib/data/schemas";
import { DASH, date, int, num, pct } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Finding } from "./ux";
import { ForestRow, ForestScale, HORIZON_LABEL, MeterBar, PolarityTag, STATUS_LABEL } from "./parts";

type Research = NewsResearch;

/** Research question F, in plain words first, then the evidence. */
export function ResearchPanel({ research, provenance }: { research: Research; provenance: Provenance }) {
  const { horizons, calmHalfNextDay: calm, nextDayStability: s, smallestHolmP, period } = research;
  const nextDay = horizons.find((h) => h.sessions === 1);
  return (
    <Panel
      id="news-vs-quant"
      title="Does the news tell us what prices miss?"
      description="For every company and day we compare the price model's predicted volatility rank with what actually happened, then ask whether news days differ. Measured in places in the ranking of 15; above 0 means the company turned out riskier than the model said."
      provenance={provenance}
      footnote={`Diagnostic, not a trading result. ${int(period.scoredDates)} ranked days, ${date(period.first)} to ${date(period.last)}. News and no-news days are compared at the same predicted rank, because the model's most volatile pick can only turn out calmer. 95% intervals resample whole dates. Nine tests were planned; after correcting for testing nine things, the smallest adjusted p-value is ${num(smallestHolmP, 2)}.`}
    >
      <div className="mb-5 grid gap-3 main-md:grid-cols-3">
        <Finding tone="neutral" title="News tone: no evidence of improvement">
          Negative news is not followed by more unexpected volatility than other news, at any horizon. A model that learns from news tone does not predict the errors better than a simple rule.
        </Finding>
        <Finding tone="neutral" title="News days and next-day volatility">
          At the same predicted rank, companies with news were {num(nextDay?.newsVsNoNews.difference, 2, true)} places more volatile the next session. Same direction in both halves of the year ({num(s.firstHalf, 2, true)}, {num(s.secondHalf, 2, true)}) and with any one company left out ({num(s.leaveOneCompanyOut[0], 2, true)} to {num(s.leaveOneCompanyOut[1], 2, true)}), but it does not pass the correction for the nine planned tests.
        </Finding>
        <Finding tone="signal" title="Strongest where the model is calm">
          For companies the model ranked calm (8th to 15th), a news day meant {num(calm.difference, 2, true)} places more volatile next session. They ended among the 3 most volatile {pct(calm.riskiest3WithNews, 0)} of the time, against {pct(calm.riskiest3WithoutNews, 0)} without news.
        </Finding>
      </div>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Evidence by horizon">
        <table className="w-full min-w-[760px] border-collapse text-body">
          <thead className="border-b border-border text-left text-caption text-muted-foreground">
            <tr>
              <th scope="col" className="px-3 py-2 font-medium">Outcome window</th>
              <th scope="col" className="px-3 py-2 font-medium">News day vs no news<ForestScale /></th>
              <th scope="col" className="px-3 py-2 font-medium">Negative vs other news<ForestScale /></th>
              <th scope="col" className="px-3 py-2 text-right font-medium">News-tone model, on unseen days</th>
            </tr>
          </thead>
          <tbody>
            {horizons.map((h) => (
              <tr key={h.sessions} className="border-b border-border last:border-0">
                <th scope="row" className="px-3 py-2.5 text-left font-medium text-foreground">{h.label}</th>
                <td className="px-3 py-2.5"><ForestRow value={h.newsVsNoNews} label={`${h.label}, news vs no news`} /></td>
                <td className="px-3 py-2.5"><ForestRow value={h.negativeVsOtherNews} label={`${h.label}, negative vs other news`} /></td>
                <td className="num px-3 py-2.5 text-right">
                  <span className="text-foreground">{num(h.layaBeyondRank.r2 * 100, 1, true)}%</span>
                  <span className="block text-caption text-muted-foreground">of errors explained (below 0 = worse than baseline)</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-caption text-muted-foreground">
        Filled dot: the 95% interval excludes 0. Hollow dot: it does not. A filled dot is a hint, not proof, until it survives the correction for testing several things.
      </p>
    </Panel>
  );
}


/** Laya label (rows) vs LLM polarity (columns) over article-company pairs; diagonal = agreement. */
export function AgreementMatrix({ agreement }: { agreement: NewsAgreement }) {
  const max = Math.max(1, ...agreement.matrix.flat());
  const cap = (s: string) => s[0].toUpperCase() + s.slice(1);
  return (
    <div>
      <table className="w-full border-collapse text-dense">
        <caption className="sr-only">Article tone by event direction, number of article-company pairs</caption>
        <thead>
          <tr className="text-caption text-muted-foreground">
            <th scope="col" className="px-2 py-1.5 text-left font-medium">Tone ↓ · Events →</th>
            {agreement.labels.map((l) => <th key={l} scope="col" className="px-2 py-1.5 text-right font-medium">{cap(l)}</th>)}
          </tr>
        </thead>
        <tbody>
          {agreement.matrix.map((row, i) => (
            <tr key={agreement.labels[i]}>
              <th scope="row" className="px-2 py-1.5 text-left font-medium text-foreground">{cap(agreement.labels[i])}</th>
              {row.map((v, j) => (
                <td key={j} className="p-0.5">
                  <div
                    className={cn("num rounded-[4px] px-2 py-2 text-right", i === j ? "font-semibold text-foreground" : "text-text-2")}
                    style={{ background: `color-mix(in oklab, var(--series-news) ${Math.round((v / max) * 45)}%, transparent)` }}
                    title={`Tone ${agreement.labels[i]}, events ${agreement.labels[j]}: ${v} pairs`}
                  >
                    {int(v)}
                  </div>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-caption text-muted-foreground">
        Agree on {pct(agreement.rate, 0)} of {int(agreement.pairs)} article-company pairs. Disagreements are the articles worth a human look.
      </p>
    </div>
  );
}

/** One extracted event: what, its status, direction and the headline it came from. */
export function EventLine({ event, extra, hideEvidence = false }: { event: NewsEvent; extra?: React.ReactNode; hideEvidence?: boolean }) {
  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-dense">
        <span className="font-medium text-foreground">{event.label}</span>
        <span className="inline-flex items-center gap-1 rounded-sm border border-border px-1.5 text-[12px] text-text-2">
          {event.pending && <Clock className="size-3" aria-hidden />}
          {STATUS_LABEL[event.status] ?? event.status}
        </span>
        <PolarityTag polarity={event.polarity} />
        <span className="num text-caption text-muted-foreground">intensity {num(event.intensity, 2, event.intensity > 0)}</span>
        <span className="text-caption text-muted-foreground">{HORIZON_LABEL[event.horizon] ?? event.horizon}</span>
        {event.riskSignal && (
          <span className="inline-flex items-center gap-1 text-[12px] font-medium text-warn">
            <TriangleAlert className="size-3.5" aria-hidden />
            Risk signal
          </span>
        )}
        {extra}
      </div>
      {!hideEvidence && <p dir="rtl" lang="ar" className="ar line-clamp-2 text-right text-dense text-text-2">{event.evidence}</p>}
    </div>
  );
}

export function PendingList({ pending }: { pending: NewsAnalysis["events"]["pending"] }) {
  if (!pending.length) return <p className="text-dense text-muted-foreground">No pending developments.</p>;
  return (
    <ul className="divide-y divide-border">
      {pending.map((p, i) => (
        <li key={`${p.articleId}-${i}`} className="py-2.5 first:pt-0">
          <EventLine
            event={p}
            extra={
              <span className="ms-auto flex items-center gap-2 text-caption text-muted-foreground">
                <Link href={`/news-analysis/${p.ticker}`} className="num font-medium text-link hover:underline">{p.ticker}</Link>
                {date(p.date)}
                {p.url && (
                  <a href={p.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center hover:text-link" aria-label="Open the source article">
                    <ArrowUpRight className="size-3.5" aria-hidden />
                  </a>
                )}
              </span>
            }
          />
        </li>
      ))}
    </ul>
  );
}

export function EventTypes({ types }: { types: NewsAnalysis["events"]["types"] }) {
  const max = Math.max(1, ...types.map((t) => t.count));
  return (
    <ul className="grid gap-2">
      {types.filter((t) => t.count > 0).map((t) => (
        <li key={t.type} className="grid grid-cols-[minmax(0,10rem)_1fr] items-center gap-3 text-dense">
          <span className="truncate text-foreground">{t.label}</span>
          <MeterBar value={t.count} max={max} label={`${t.label}: ${t.count} events (${t.positive} positive, ${t.neutral} neutral, ${t.negative} negative)`} />
        </li>
      ))}
    </ul>
  );
}

/** All 15 companies, linking to their news profile. */
export function CompanyTable({ companies, negative, events = true }: { companies: NewsCompanyRow[]; negative: Record<string, number>; events?: boolean }) {
  const rows = [...companies].sort((a, b) => a.latestRank - b.latestRank);
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Companies">
      <table className="w-full min-w-[480px] border-collapse text-body">
        <thead className="border-b border-border text-left text-caption text-muted-foreground">
          <tr>
            <th scope="col" className="px-3 py-2 font-medium">Volatility rank</th>
            <th scope="col" className="px-3 py-2 font-medium">Company</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Articles</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Negative share</th>
            {events && <th scope="col" className="px-3 py-2 text-right font-medium">Pending events*</th>}
            {events && <th scope="col" className="px-3 py-2 text-right font-medium">Risk signals*</th>}
          </tr>
        </thead>
        <tbody>
          {rows.map((c) => (
            <tr key={c.ticker} className="border-b border-border last:border-0">
              <td className="num px-3 py-2 text-muted-foreground">#{c.latestRank}</td>
              <td className="px-3 py-2">
                <Link href={`/news-analysis/${c.ticker}`} className="num font-semibold text-link hover:underline">{c.ticker}</Link>
                <span className="ml-2 text-dense text-muted-foreground">{c.nameEn ?? ""}</span>
                {!c.nameEn && c.nameAr && <span dir="rtl" lang="ar" className="ar ml-2 text-dense text-muted-foreground">{c.nameAr}</span>}
              </td>
              <td className="num px-3 py-2 text-right">{int(c.articles)}</td>
              <td className="num px-3 py-2 text-right">{negative[c.ticker] == null ? DASH : pct(negative[c.ticker], 0)}</td>
              {events && <td className="num px-3 py-2 text-right">{int(c.pendingEvents)}</td>}
              {events && <td className="num px-3 py-2 text-right">{int(c.riskSignals)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Articles where Laya and the LLM point in opposite directions: the headline, both readings, the events. */
export function DisagreementList({ items }: { items: NewsAnalysis["disagreements"] }) {
  if (!items.length) return <p className="text-dense text-muted-foreground">No opposite readings in this period.</p>;
  return (
    <ul className="grid gap-3 main-md:grid-cols-2">
      {items.map((d, i) => (
        <li key={`${d.url}-${d.ticker}-${i}`} className="grid gap-2 rounded-md border border-border p-3.5">
          <div className="flex items-center gap-2 text-caption text-muted-foreground">
            <Link href={`/news-analysis/${d.ticker}`} className="num font-semibold text-link hover:underline">{d.ticker}</Link>
            <span>{date(d.date)}</span>
            <ArabicSource />
            <a href={d.url} target="_blank" rel="noopener noreferrer" className="ms-auto inline-flex items-center gap-0.5 hover:text-link">
              Source <ArrowUpRight className="size-3.5" aria-hidden />
            </a>
          </div>
          <p dir="rtl" lang="ar" className="ar text-right text-dense font-medium text-foreground">{d.title}</p>
          <dl className="grid grid-cols-2 gap-2 text-dense">
            <div className="rounded-sm bg-surface-2 px-2.5 py-1.5">
              <dt className="text-caption text-muted-foreground">Tone reads</dt>
              <dd className="flex items-center gap-2"><PolarityTag polarity={d.laya.label} /><span className="num text-caption text-muted-foreground">{pct(d.laya[d.laya.label], 0)} sure</span></dd>
            </div>
            <div className="rounded-sm bg-surface-2 px-2.5 py-1.5">
              <dt className="text-caption text-muted-foreground">Events read*</dt>
              <dd><PolarityTag polarity={d.llmPolarity} /></dd>
            </div>
          </dl>
          {d.events.slice(0, 2).map((e, j) => <EventLine key={j} event={e} hideEvidence />)}
        </li>
      ))}
    </ul>
  );
}
