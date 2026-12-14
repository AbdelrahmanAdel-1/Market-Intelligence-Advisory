import type { Metadata } from "next";
import Link from "next/link";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { RouteChip } from "@/components/data/route-chip";
import { ArchitectureDiagram, ArchitectureLegend } from "@/components/methodology/architecture-diagram";
import { CHOICES, EXAMPLE, LEVELS, RULES, STEPS, type StepLayer } from "@/components/methodology/content";
import type { Provenance } from "@/lib/data/schemas";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Methodology" };

const INVENTED: Provenance = {
  kind: "illustrative",
  note: "Invented example with fictional companies. All values were written by hand and were not produced by any model.",
  sources: [],
};

const LAYER_LABEL: Record<StepLayer, string> = { data: "Data layer", nlp: "NLP layer", research: "Research" };

export default function MethodologyPage() {
  return (
    <>
      <PageHeader
        title="Methodology"
        description="How an Arabic news article becomes a ranked EGX portfolio, the rules that keep the comparison honest, and what counts as an answer."
      />
      <div className="grid grid-cols-12 gap-6">
        <Panel
          id="architecture"
          className="col-span-12"
          title="System architecture"
          description="Prices and news are prepared by separate components. They meet at one point only, a shared company × trading-session key, and from there flow into ranking and backtesting."
          actions={<ArchitectureLegend />}
        >
          <ArchitectureDiagram />
        </Panel>

        <section aria-labelledby="levels-title" className="col-span-12">
          <h2 id="levels-title" className="mb-3 text-[15px] leading-6 font-semibold text-foreground">
            Three questions, measured separately
          </h2>
          <ul className="grid gap-4 md:grid-cols-3">
            {LEVELS.map((l) => (
              <li key={l.level} className="flex flex-col rounded-lg border border-border bg-surface-1 p-5">
                <span className="text-caption font-medium text-muted-foreground">
                  {l.level}, {l.name.toLowerCase()}
                </span>
                <span className="mt-1 text-lead font-semibold text-foreground">{l.question}</span>
                <p className="mt-2 flex-1 text-dense text-muted-foreground">{l.how}</p>
                <Link href={l.href} className="mt-3 text-dense font-medium text-link hover:underline">
                  See {l.link}
                </Link>
              </li>
            ))}
          </ul>
          <p className="mt-3 max-w-[90ch] text-dense text-muted-foreground">Correct labels alone do not prove that news is useful, so usefulness is tested on its own, and a clear “no” is also a valid result.</p>
        </section>

        <section aria-labelledby="rules-title" className="col-span-12">
          <h2 id="rules-title" className="text-[15px] leading-6 font-semibold text-foreground">
            The rules we build by
          </h2>
          <p className="mt-0.5 mb-3 text-dense text-muted-foreground">Each rule protects the final comparison from one specific way it could go wrong.</p>
          <ol className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {RULES.map((r) => (
              <li key={r.n} className="flex flex-col rounded-lg border border-border bg-surface-1">
                <div className="flex-1 p-5 pb-4">
                  <span className="num text-[13px] font-semibold text-link" aria-hidden>
                    {r.n}
                  </span>
                  <h3 className="mt-1 text-body font-semibold text-foreground">
                    <span className="sr-only">Rule {Number(r.n)}: </span>
                    {r.title}
                  </h3>
                  <p className="mt-1.5 text-dense text-muted-foreground">{r.body}</p>
                </div>
                <p className="border-t border-border px-5 py-3 text-caption text-muted-foreground">
                  Protects against <span className="font-medium text-text-2">{r.protects}</span>
                </p>
              </li>
            ))}
          </ol>
        </section>

        <Panel
          id="example"
          className="col-span-12 xl:col-span-8"
          title="Following one article through the system"
          description="The same eight stages run for every article, every period."
          provenance={INVENTED}
        >
          <figure className="mb-6 rounded-md border border-border bg-surface-2 p-4">
            <blockquote>
              <p dir="rtl" lang="ar" className="ar text-[17px] leading-8 text-foreground">
                {EXAMPLE.ar}
              </p>
              <p className="mt-2 text-dense text-text-2">{EXAMPLE.en}</p>
            </blockquote>
            <figcaption className="mt-2 text-caption text-muted-foreground">Fictional companies. Published {EXAMPLE.published}.</figcaption>
          </figure>

          <ol className="relative">
            {STEPS.map((s, i) => (
              <li key={s.stage} className="relative grid grid-cols-[32px_1fr] gap-x-4 pb-6 last:pb-0">
                {i < STEPS.length - 1 && <span aria-hidden className="absolute top-8 bottom-0 left-[15px] w-px bg-border" />}
                <span aria-hidden className="num relative flex size-8 items-center justify-center rounded-full border border-border-strong bg-surface-1 text-[13px] font-semibold text-foreground">
                  {i + 1}
                </span>
                <div className="grid gap-3 pt-1 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
                  <div>
                    <h3 className="text-body font-semibold text-foreground">
                      <span className="sr-only">Step {i + 1}: </span>
                      {s.stage}
                    </h3>
                    <span className="text-caption text-subtle">{LAYER_LABEL[s.layer]}</span>
                    <p className="mt-1 text-dense text-muted-foreground">{s.what}</p>
                  </div>
                  <div className={cn("self-start rounded-md border border-border bg-surface-2 px-3 py-2.5 text-dense text-text-2", s.route && "flex flex-wrap items-center gap-2")}>
                    <span className="sr-only">Example result: </span>
                    {s.result}
                    {s.route && <RouteChip route={s.route} />}
                  </div>
                </div>
              </li>
            ))}
          </ol>
        </Panel>

        <Panel id="answer" className="col-span-12 xl:col-span-4 xl:self-start" title="What counts as an answer" description="Both outcomes are research findings. The pass conditions were fixed before any test data was read.">
          <div className="grid gap-4">
            <Outcome title="If news adds value">
              Price + news beats price-only on the same unseen periods, and the portfolio beats the EGX30. Arabic news improves EGX stock selection, and the explainability view shows which features drive it.
            </Outcome>
            <Outcome title="If it does not">
              A documented negative result: with a certified NLP layer and a clean universe, news as measured adds no value beyond prices.
            </Outcome>
            <div className="border-t border-border pt-4">
              <h3 className="text-dense font-semibold text-foreground">What is handed over</h3>
              <ul className="mt-1.5 grid list-disc gap-1 pl-4 text-dense text-muted-foreground marker:text-subtle">
                <li>A validated point-in-time EGX dataset</li>
                <li>A certified Arabic NLP layer with frozen model versions, codebook and guardrails</li>
                <li>500 gold-labelled pairs and a silver-labelled corpus</li>
                <li>A company-level news feature set</li>
                <li>A backtest report that answers the question with confidence intervals</li>
              </ul>
            </div>
            <Link href="/model-comparison" className="text-dense font-medium text-link hover:underline">
              See the current verdict (illustrative)
            </Link>
          </div>
        </Panel>

        <Panel id="choices" className="col-span-12" title="Key choices" description="What was chosen for each part of the system, and why.">
          <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label="Key choices table, scrollable">
            <table className="w-full min-w-[640px] text-dense">
              <caption className="sr-only">Design decisions, the choice made and the reason</caption>
              <thead>
                <tr className="border-b border-border text-left text-[12px] text-muted-foreground">
                  <th scope="col" className="w-[18%] py-2 pr-4 font-medium">Decision</th>
                  <th scope="col" className="w-[30%] py-2 pr-4 font-medium">Choice</th>
                  <th scope="col" className="py-2 font-medium">Why</th>
                </tr>
              </thead>
              <tbody>
                {CHOICES.map((c) => (
                  <tr key={c.decision} className="border-b border-border/60 align-top last:border-0">
                    <th scope="row" className="py-2.5 pr-4 text-left font-medium text-text-2">
                      {c.decision}
                    </th>
                    <td className="py-2.5 pr-4 text-foreground">{c.choice}</td>
                    <td className="py-2.5 text-muted-foreground">{c.why}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>

        <Panel id="about" className="col-span-12" title="About this project" description="Who built this app and the context it was built in.">
          <dl className="grid gap-4 text-dense sm:grid-cols-3">
            <Credit term="Built by">NexaForge team</Credit>
            <Credit term="Co-supervised by">Finaira</Credit>
            <Credit term="Context">Graduation research project</Credit>
          </dl>
        </Panel>
      </div>
    </>
  );
}

function Credit({ term, children }: { term: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-[12px] text-muted-foreground">{term}</dt>
      <dd className="mt-0.5 font-medium text-foreground">{children}</dd>
    </div>
  );
}

function Outcome({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-md border border-border bg-surface-2 p-4">
      <h3 className="text-body font-semibold text-foreground">{title}</h3>
      <p className="mt-1 text-dense text-muted-foreground">{children}</p>
    </div>
  );
}
