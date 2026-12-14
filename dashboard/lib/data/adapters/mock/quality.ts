/**
 * ILLUSTRATIVE NLP certification metrics, shown against the pass conditions fixed in the
 * project overview (§ "How the NLP layer is certified"). Gate pass rates, route mix and the
 * risk–coverage curve are derived from the generated records, so they agree with the
 * News and Company pages. Headline scores (F1, κ, ECE) are seeded placeholders.
 */
import "server-only";
import type { GateId, NlpQualityResult, QualityMetric } from "../../schemas";
import { TAU } from "./nlp";
import { clamp, rng, round } from "./rng";
import type { World } from "./world";

export const GATES: { id: GateId; label: string; description: string }[] = [
  { id: "G1", label: "Schema", description: "Output parses and every required field is present" },
  { id: "G2", label: "Target", description: "The company is the subject of the claim, resolved to one ISIN" },
  { id: "G3", label: "Evidence", description: "Quoted evidence is found verbatim in the article" },
  { id: "G4", label: "Model conflict", description: "Laya tone and Qwen direction do not contradict" },
  { id: "G5", label: "Financial logic", description: "Event, direction and horizon are a valid combination" },
  { id: "G6", label: "Confidence", description: `Calibrated confidence is at least τ = ${TAU}` },
  { id: "G7", label: "Timing", description: "Publication time and session mapping are consistent" },
  { id: "G8", label: "Duplicates", description: "Not a re-publication of an already-counted article" },
];

const iv = (value: number, half: number) => ({ value: round(value, 3), lo: round(value - half, 3), hi: round(value + half, 3) });

export function nlpQuality(world: World): NlpQualityResult {
  const r = rng("quality");
  const records = world.records;

  const laya: QualityMetric[] = [
    { id: "laya_f1", label: "Laya macro-F1", value: iv(0.74 + 0.02 * r.normal(), 0.035), threshold: 0.7, comparator: ">=", conditionText: "Reported with 95% CI on the 500-pair gold test", format: "ratio" },
    { id: "laya_kappa", label: "Cohen's κ vs gold", value: iv(0.66 + 0.02 * r.normal(), 0.04), threshold: 0.63, comparator: ">=", conditionText: "κ vs gold ≥ κ between annotators (0.63)", format: "kappa" },
    { id: "laya_flips", label: "Severe-flip rate", value: iv(0.024 + 0.004 * r.normal(), 0.008), threshold: 0.03, comparator: "<=", conditionText: "Positive↔negative flips ≤ 3%", format: "percent" },
  ];
  const qwenFields = [
    { field: "Event type", metric: "macro-F1" as const, value: iv(0.71 + 0.02 * r.normal(), 0.04), humanParity: 0.74 },
    { field: "Scope", metric: "κ" as const, value: iv(0.68 + 0.02 * r.normal(), 0.045), humanParity: 0.66 },
    { field: "Direction", metric: "macro-F1" as const, value: iv(0.77 + 0.02 * r.normal(), 0.035), humanParity: 0.79 },
    { field: "Horizon", metric: "κ" as const, value: iv(0.55 + 0.03 * r.normal(), 0.05), humanParity: 0.58 },
    { field: "Affected subject", metric: "macro-F1" as const, value: iv(0.83 + 0.02 * r.normal(), 0.03), humanParity: 0.85 },
  ];
  const evidence: QualityMetric = {
    id: "evidence",
    label: "Evidence found verbatim",
    value: iv(0.976 + 0.004 * r.normal(), 0.006),
    threshold: 0.98,
    comparator: ">=",
    conditionText: "≥ 98% of evidence spans found verbatim",
    format: "percent",
  };

  // Calibration: overconfident before temperature scaling, near-diagonal after.
  const bins = Array.from({ length: 10 }, (_, i) => {
    const c = 0.05 + i * 0.1;
    const count = records.filter((x) => x.confidence >= c - 0.05 && x.confidence < c + 0.05).length;
    return {
      confidence: round(c, 2),
      before: round(clamp(c - 0.12 * Math.sin(Math.PI * c) - 0.03 + 0.015 * r.normal(), 0, 1), 3),
      after: round(clamp(c - 0.02 * Math.sin(Math.PI * c) + 0.012 * r.normal(), 0, 1), 3),
      count,
    };
  });
  const ece = (key: "before" | "after") => {
    const total = bins.reduce((s, b) => s + b.count, 0) || 1;
    return round(bins.reduce((s, b) => s + (b.count / total) * Math.abs(b[key] - b.confidence), 0), 3);
  };
  const eceAfter = ece("after");

  // Risk–coverage from generated records (correctness flag simulated per record).
  const sorted = [...records].sort((a, b) => b.calibrated - a.calibrated);
  const curve = Array.from({ length: 23 }, (_, i) => {
    const tau = round(0.4 + i * 0.025, 3);
    const kept = sorted.filter((x) => x.calibrated >= tau);
    const correct = kept.filter((x) => x.correct).length;
    const precision = kept.length ? correct / kept.length : 1;
    return { tau, coverage: round(kept.length / records.length, 4), risk: round(1 - precision, 4), precision: round(precision, 4) };
  });
  const atTau = curve.reduce((best, p) => (Math.abs(p.tau - TAU) < Math.abs(best.tau - TAU) ? p : best), curve[0]);
  const passRecs = records.filter((x) => x.route === "PASS");
  const passPrecision = passRecs.filter((x) => x.correct).length / (passRecs.length || 1);

  const gates = GATES.map((g) => ({
    ...g,
    passRate: round(1 - records.filter((x) => x.failedGates.includes(g.id)).length / (records.length || 1), 4),
  }));

  const monthlyMap = new Map<string, { PASS: number; REVIEW: number; REJECT: number }>();
  for (const x of records) {
    const m = x.sessionDate.slice(0, 7);
    const row = monthlyMap.get(m) ?? { PASS: 0, REVIEW: 0, REJECT: 0 };
    row[x.route]++;
    monthlyMap.set(m, row);
  }
  const monthly = [...monthlyMap.entries()].sort(([a], [b]) => (a < b ? -1 : 1)).map(([month, v]) => ({ month, ...v }));
  const total = { PASS: 0, REVIEW: 0, REJECT: 0 };
  for (const x of records) total[x.route]++;

  return {
    laya,
    qwenFields,
    evidence,
    calibration: {
      ece: { before: ece("before"), after: eceAfter },
      brier: { before: round(0.21 + 0.01 * r.normal(), 3), after: round(0.17 + 0.01 * r.normal(), 3) },
      bins,
      eceMetric: { id: "ece", label: "ECE after calibration", value: iv(eceAfter, 0.012), threshold: 0.1, comparator: "<=", conditionText: "ECE ≤ 0.10 after calibration", format: "ratio" },
    },
    riskCoverage: {
      tau: TAU,
      curve,
      precisionMetric: {
        id: "pass_precision",
        label: "PASS precision at τ",
        value: iv(passPrecision, 0.025),
        threshold: 0.9,
        comparator: ">=",
        conditionText: `PASS precision ≥ 0.90 (coverage at τ ${round(atTau.coverage * 100, 1)}%)`,
        format: "ratio",
      },
    },
    gates,
    routes: { total, monthly },
  };
}
