import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/data/page-header";
import { Panel } from "@/components/data/panel";
import { ILLUSTRATIVE } from "@/components/data/provenance";
import { PanelSkeleton } from "@/components/data/states";
import { ChartPanel, DataTable } from "@/components/charts/chart-panel";
import { Legend, LineKey } from "@/components/charts/chart-parts";
import { GateBars, GaugeRow, RouteLegend, RouteSplit, StatusChip, statusOf, type QualityMetric } from "@/components/nlp/gauges";
import { MonthlyRoutes, Reliability, RiskCoverage } from "@/components/nlp/quality-charts";
import { getNlpQuality } from "@/lib/data";
import { int, month, num, pct } from "@/lib/format";

export const metadata: Metadata = { title: "NLP quality" };

export default function NlpQualityPage() {
  return (
    <>
      <PageHeader
        title="NLP quality"
        description="Can the sentiment and event outputs be trusted? Each metric against its pass condition, with 95% confidence intervals."
        provenance={ILLUSTRATIVE}
      />
      <Suspense fallback={<PanelSkeleton height={520} />}>
        <Quality />
      </Suspense>
    </>
  );
}

async function Quality() {
  const { data: q, provenance } = await getNlpQuality();
  const conditions: QualityMetric[] = [...q.laya, q.evidence, q.calibration.eceMetric, q.riskCoverage.precisionMetric];
  const statuses = conditions.map((m) => statusOf(m.value, m.threshold, m.comparator));
  const count = (s: string) => statuses.filter((x) => x === s).length;
  const routesTotal = q.routes.total.PASS + q.routes.total.REVIEW + q.routes.total.REJECT;
  const precisionTarget = q.riskCoverage.precisionMetric.threshold;

  const gauge = (m: QualityMetric) => <GaugeRow key={m.id} label={m.label} value={m.value} threshold={m.threshold} comparator={m.comparator} format={m.format} condition={m.conditionText} />;

  return (
    <div className="grid grid-cols-12 gap-6">
      <section aria-labelledby="cert-title" className="col-span-12 rounded-lg border border-border bg-surface-1 p-5">
        <h2 id="cert-title" className="sr-only">
          Certification summary
        </h2>
        <p className="max-w-[80ch] text-lead text-text-2">
          <span className="font-semibold text-foreground">
            {count("meets")} of {conditions.length}
          </span>{" "}
          pass conditions are met with the whole 95% CI on the right side.
          {count("borderline") > 0 && ` ${count("borderline")} ${count("borderline") === 1 ? "is" : "are"} borderline (the CI straddles the threshold)`}
          {count("below") > 0 && `${count("borderline") > 0 ? " and" : ""} ${count("below")} ${count("below") === 1 ? "is" : "are"} below`}
          {count("borderline") + count("below") > 0 ? ". Only PASS records feed the features, so these gates decide what the ranking sees." : " Only PASS records feed the features."}
        </p>
        <ul className="mt-3 flex flex-wrap gap-2">
          {conditions.map((m, i) => (
            <li key={m.id} className="inline-flex items-center gap-2 rounded-md border border-border px-2 py-1 text-caption text-text-2">
              {m.label}
              <StatusChip status={statuses[i]} />
            </li>
          ))}
        </ul>
      </section>

      <Panel id="laya" className="col-span-12 xl:col-span-7" title="Sentiment (Laya) and evidence" description="On the 500-pair gold test set. The dashed marker is the pass condition; the tinted side of the track passes." provenance={provenance}>
        {q.laya.map(gauge)}
        {gauge(q.evidence)}
      </Panel>

      <Panel id="qwen" className="col-span-12 xl:col-span-5" title="Event extraction (Qwen), per field" description="Agreement with gold labels against human parity (agreement between two annotators)." provenance={provenance}>
        <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label="Qwen per-field table, scrollable">
          <table className="w-full min-w-[340px] text-dense">
            <caption className="sr-only">Qwen per-field agreement with 95% CI and human parity</caption>
            <thead>
              <tr className="border-b border-border text-left text-[12px] text-muted-foreground">
                <th scope="col" className="py-2 pr-3 font-medium">Field</th>
                <th scope="col" className="py-2 pr-3 text-right font-medium">Score, 95% CI</th>
                <th scope="col" className="py-2 pr-3 text-right font-medium">Human</th>
                <th scope="col" className="py-2 text-right font-medium">Status</th>
              </tr>
            </thead>
            <tbody>
              {q.qwenFields.map((f) => (
                <tr key={f.field} className="border-b border-border/60 last:border-0">
                  <th scope="row" className="py-2.5 pr-3 text-left font-medium text-text-2">
                    {f.field}
                    <span className="ml-1.5 text-caption font-normal text-subtle">{f.metric}</span>
                  </th>
                  <td className="num py-2.5 pr-3 text-right">
                    <div className="font-semibold text-foreground">{num(f.value.value, 3)}</div>
                    <div className="text-[11px] whitespace-nowrap text-muted-foreground">
                      {num(f.value.lo, 3)} – {num(f.value.hi, 3)}
                    </div>
                  </td>
                  <td className="num py-2.5 pr-3 text-right text-muted-foreground">{num(f.humanParity, 2)}</td>
                  <td className="py-2.5 text-right">
                    <StatusChip status={statusOf(f.value, f.humanParity, ">=")} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      <ChartPanel
        id="calibration"
        className="col-span-12 lg:col-span-6"
        title="Calibration"
        description={`Expected calibration error ${num(q.calibration.ece.before, 3)} before, ${num(q.calibration.ece.after, 3)} after; Brier ${num(q.calibration.brier.before, 3)} → ${num(q.calibration.brier.after, 3)}.`}
        provenance={provenance}
        legend={
          <Legend
            items={[
              { key: "b", label: "Before calibration", marker: <LineKey series={{ color: "var(--series-bench)", dash: "4 3" }} /> },
              { key: "a", label: "After calibration", marker: <LineKey series={{ color: "var(--series-news)" }} /> },
            ]}
          />
        }
        table={
          <DataTable
            caption="Accuracy per confidence bin"
            head={["Confidence bin", "Before", "After", "Records"]}
            rows={q.calibration.bins.map((b) => [`${num(b.confidence - 0.05, 1)}–${num(b.confidence + 0.05, 1)}`, b.count ? pct(b.before, 0) : "—", b.count ? pct(b.after, 0) : "—", int(b.count)])}
          />
        }
      >
        <Reliability bins={q.calibration.bins} />
        <div className="mt-2">{gauge(q.calibration.eceMetric)}</div>
      </ChartPanel>

      <ChartPanel
        id="risk-coverage"
        className="col-span-12 lg:col-span-6"
        title="Risk–coverage and τ"
        description="The confidence gate (G6) alone: raising τ keeps fewer records but makes them more precise. The full PASS route adds the other seven gates, so its precision (the gauge below) is higher."
        provenance={provenance}
        table={
          <DataTable
            caption="Coverage, precision and risk by τ"
            head={["τ", "Coverage", "Precision (G6 only)", "Risk"]}
            rows={q.riskCoverage.curve.map((p) => [num(p.tau, 3), pct(p.coverage, 1), num(p.precision, 3), pct(p.risk, 1)])}
          />
        }
      >
        <RiskCoverage curve={q.riskCoverage.curve} tau={q.riskCoverage.tau} target={precisionTarget} />
        <div className="mt-2">{gauge(q.riskCoverage.precisionMetric)}</div>
      </ChartPanel>

      <ChartPanel
        id="gates"
        className="col-span-12 lg:col-span-6"
        title="Guardrails G1–G8"
        description="Share of article–company records passing each gate. A record is PASS only if it clears every gate; the weakest gate is highlighted."
        provenance={provenance}
        table={<DataTable caption="Gate pass rates" head={["Gate", "Checks", "Pass rate"]} rows={q.gates.map((g) => [`${g.id} ${g.label}`, g.description, pct(g.passRate, 1)])} />}
      >
        <GateBars gates={q.gates} />
      </ChartPanel>

      <ChartPanel
        id="routes"
        className="col-span-12 lg:col-span-6"
        title="Routes"
        description={`${int(routesTotal)} article–company records. REVIEW and REJECT never feed the features.`}
        provenance={provenance}
        legend={<RouteLegend />}
        table={
          <DataTable
            caption="Records per month by route"
            head={["Month", "PASS", "REVIEW", "REJECT"]}
            rows={[["All months", int(q.routes.total.PASS), int(q.routes.total.REVIEW), int(q.routes.total.REJECT)], ...q.routes.monthly.map((m) => [month(m.month), int(m.PASS), int(m.REVIEW), int(m.REJECT)])]}
          />
        }
      >
        <RouteSplit total={q.routes.total} />
        <div className="mt-4 text-caption text-muted-foreground">Per month</div>
        <MonthlyRoutes monthly={q.routes.monthly} />
      </ChartPanel>
    </div>
  );
}

