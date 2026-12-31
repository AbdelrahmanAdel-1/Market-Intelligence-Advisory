import Link from "next/link";
import { Hourglass } from "lucide-react";
import { Panel } from "@/components/data/panel";
import { InputChips } from "@/components/models/model-parts";
import { MODELS, type ModelKey } from "@/lib/models";

/** The factors each waiting model will be explained by, in the same terms as the live ones. */
const FACTORS: Partial<Record<ModelKey, { label: string; about: string; news: boolean }[]>> = {
  analysis: [
    { label: "Long-run volatility", about: "Daily price changes and high-low ranges over 60 sessions and the full history", news: false },
    { label: "Short-term volatility (1 week)", about: "Daily price changes and high-low ranges over the last 5 sessions", news: false },
    { label: "Medium-term volatility (1 month)", about: "Daily volatility, downside volatility and the largest one-day move over 10 to 20 sessions", news: false },
    { label: "Trading activity", about: "Average daily trading value (EGP) over 20 sessions", news: false },
    { label: "News events (LLM)", about: "What the news reports: event type, status, direction, time horizon and the LLM's confidence", news: true },
  ],
  newsOnly: [
    { label: "News events (LLM)", about: "What the news reports: event type, status, direction, time horizon and the LLM's confidence", news: true },
    { label: "News tone (Laya)", about: "Tone of the day's articles: net tone, negative probability, number of articles, disagreement, change and surprise", news: true },
  ],
};

function Waiting({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-[140px] place-items-center rounded-md border border-dashed border-border-strong bg-surface-2/40 px-6 py-8 text-center">
      <p className="max-w-lg text-dense text-muted-foreground">{children}</p>
    </div>
  );
}

/**
 * The explanation page of a model that is not trained yet: the same panels as the live
 * models, each saying what it will show. No number is drawn until the model exists.
 */
export function PendingExplain({ model }: { model: ModelKey }) {
  const m = MODELS[model];
  const factors = FACTORS[model] ?? [];
  return (
    <div className="grid grid-cols-12 gap-6">
      <div className="col-span-12 flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <p className="inline-flex items-center gap-2 text-body text-text-2">
          <Hourglass className="size-4 text-muted-foreground" aria-hidden />
          The {m.label.toLowerCase()} is not trained yet. Its news events are loaded; its explanation appears here after the experiment, in the same form as the other models.
        </p>
        <InputChips inputs={m.inputs} />
      </div>

      <Panel id="why" className="col-span-12" title="A company in financial terms" description="What the model saw on the chosen day, compared with the other companies, and how much each factor moved the risk score.">
        <Waiting>For any day and company: its risk light, a plain verdict, and one card per factor with the figures behind it, including what the news reported that day.</Waiting>
      </Panel>

      <Panel id="breakdown" className="col-span-12 lg:col-span-7" title="How the risk score adds up" description="Each factor's push on the score, compared with that day's average company, with every measure inside it.">
        <Waiting>Bars to the right raise the risk score, bars to the left lower it. The pushes add up exactly to the company&rsquo;s score.</Waiting>
      </Panel>

      <Panel id="drivers" className="col-span-12 lg:col-span-5" title="What drives the model overall" description="Share of the total effect per factor, averaged over all days.">
        <ul className="flex flex-col gap-4">
          {factors.map((f) => (
            <li key={f.label}>
              <div className="mb-1.5 flex items-baseline justify-between gap-3 text-body">
                <span className="font-medium text-foreground">{f.label}</span>
                <span className="text-caption text-muted-foreground">Waiting</span>
              </div>
              <div className="h-3 rounded-[4px] border border-dashed border-border-strong" style={{ background: f.news ? "color-mix(in oklab, var(--series-news) 10%, transparent)" : "transparent" }} aria-hidden />
              <p className="mt-1 text-caption text-muted-foreground">{f.about}</p>
            </li>
          ))}
        </ul>
      </Panel>

      <Panel id="all-companies" className="col-span-12" title="All companies on this day" description="How many points each factor added to or took off the risk score, compared with the average company.">
        <Waiting>
          One row per company with its rank, risk light and the push of each factor.{" "}
          <Link href="/news-analysis?view=events" className="font-medium text-link hover:underline">
            See the news events
          </Link>{" "}
          the JAIS LLM extracted, which this model will learn from.
        </Waiting>
      </Panel>
    </div>
  );
}
