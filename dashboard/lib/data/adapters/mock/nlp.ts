/**
 * ILLUSTRATIVE Level-1 NLP records (stand-in for Laya sentiment + Qwen events + G1–G8).
 *
 * One record per REAL article–company link, generated deterministically from
 * (article id, ticker). Simple Arabic keyword cues in the real title nudge the fake
 * tone/event so the UI reads plausibly — this is NOT model output and is always badged.
 */
import type { Article, EventType, GateId, MatchCode, NlpRecord, Route } from "../../schemas";
import { clamp, rng, round } from "./rng";
import { normalizeText } from "./store";

/** Internal record: adds the latent "true" tone used by the price generator. */
export interface GenRecord extends NlpRecord {
  /** Latent true effect on the company, in tone units (hidden from the UI). */
  latent: number;
  /** Whether the label would agree with human gold (for risk–coverage curves). */
  correct: boolean;
  /** Calibrated confidence (after temperature scaling). */
  calibrated: number;
}

const POS_CUES = ["ارتفاع", "ارتفع", "نمو", "زياده", "ارباح", "يرتفع", "قفز", "صعود", "توسع", "يوافق", "موافقه", "توزيع"];
const NEG_CUES = ["تراجع", "انخفاض", "خسائر", "خساره", "هبوط", "يتراجع", "تخفيض", "غرامه", "ايقاف", "تعثر", "انكماش"];
const EVENT_CUES: [EventType, string[]][] = [
  ["dividend", ["توزيع", "كوبون", "كوبونا"]],
  ["earnings", ["ارباح", "خسائر", "نتائج", "ايرادات", "مبيعات", "صافي"]],
  ["financing", ["قرض", "تمويل", "سندات", "زياده راس المال", "صكوك", "اكتتاب"]],
  ["transaction", ["استحواذ", "صفقه", "بيع حصه", "شراء", "اندماج"]],
  ["contract", ["عقد", "تعاقد", "مشروع", "اتفاقيه", "مذكره تفاهم"]],
  ["regulatory", ["الرقابه الماليه", "البورصه", "هيئه", "قرار", "ترخيص"]],
  ["management", ["رئيس", "تعيين", "مجلس اداره", "العضو المنتدب"]],
];

const ROUTE_BASE: Record<MatchCode, [number, number, number]> = {
  verified: [0.86, 0.1, 0.04],
  title: [0.82, 0.13, 0.05],
  title_review: [0.7, 0.21, 0.09],
  body_review: [0.6, 0.28, 0.12],
  alias: [0.55, 0.32, 0.13],
};
const REVIEW_GATES: GateId[] = ["G2", "G3", "G4", "G6"];
const REJECT_GATES: GateId[] = ["G1", "G5", "G7", "G8"];

/** Confidence threshold τ used by G6 (illustrative, calibrated offline). */
export const TAU = 0.6;

function cueTone(title: string): number {
  let t = 0;
  for (const c of POS_CUES) if (title.includes(c)) t += 0.6;
  for (const c of NEG_CUES) if (title.includes(c)) t -= 0.7;
  return clamp(t, -1.4, 1.4);
}

function cueEvent(title: string): EventType | null {
  for (const [type, cues] of EVENT_CUES) if (cues.some((c) => title.includes(c))) return type;
  return null;
}

export function generateRecords(article: Article): GenRecord[] {
  if (article.companies.length === 0) return [];
  const title = normalizeText(article.title);
  const tone = cueTone(title);
  const cueEvt = cueEvent(title);
  const multi = article.companies.length > 1;

  return article.companies.map((company, i) => {
    const r = rng("nlp", article.id, company.ticker);
    // Per-company tone: the first company carries the headline tone; others can differ
    // (rule 04: sentiment belongs to a company).
    const latent = (i === 0 ? tone : tone * r.range(-0.6, 0.8)) + r.normal() * 0.75;

    const observed = latent + r.normal() * 0.35;
    const k = 1.7;
    const ePos = Math.exp(k * observed);
    const eNeu = Math.exp(0.9);
    const eNeg = Math.exp(-k * observed);
    const sum = ePos + eNeu + eNeg;
    const probs = { positive: ePos / sum, neutral: eNeu / sum, negative: eNeg / sum };
    const label =
      probs.positive >= probs.neutral && probs.positive >= probs.negative
        ? "positive"
        : probs.negative >= probs.neutral
          ? "negative"
          : "neutral";
    const top = Math.max(probs.positive, probs.neutral, probs.negative);
    const calibrated = clamp(0.2 + 0.85 * top + r.normal() * 0.06, 0.34, 0.99);

    const eventType: EventType =
      cueEvt && r.next() < 0.75 ? cueEvt : r.weighted(
        ["earnings", "financing", "transaction", "contract", "regulatory", "dividend", "management", "other"] as const,
        [0.22, 0.12, 0.1, 0.16, 0.1, 0.08, 0.07, 0.15],
      );
    const direction = Math.abs(observed) < 0.25 ? (r.next() < 0.5 ? "mixed" : "unclear") : observed > 0 ? "positive" : "negative";

    // Route: depends on how the company was linked, the extraction flags and confidence.
    const base = ROUTE_BASE[company.match];
    const shortBody = article.flags.includes("under_100_words") ? 0.1 : 0;
    let route: Route = r.weighted(["PASS", "REVIEW", "REJECT"] as const, [
      base[0] - shortBody - (multi ? 0.05 : 0),
      base[1] + shortBody,
      base[2] + (multi ? 0.05 : 0),
    ]);
    const failedGates: GateId[] = [];
    if (route === "PASS" && calibrated < TAU) route = "REVIEW";
    if (route === "REVIEW") {
      if (calibrated < TAU) failedGates.push("G6");
      if (failedGates.length === 0 || r.next() < 0.3) {
        const g = r.pick(REVIEW_GATES.filter((x) => !failedGates.includes(x)));
        failedGates.push(g);
      }
    } else if (route === "REJECT") {
      failedGates.push(r.pick(REJECT_GATES));
      if (r.next() < 0.25) failedGates.push(r.pick(REVIEW_GATES));
    }

    return {
      articleId: article.id,
      ticker: company.ticker,
      sessionDate: article.sessionDate,
      probs: { positive: round(probs.positive, 3), neutral: round(probs.neutral, 3), negative: round(probs.negative, 3) },
      label,
      score: round(probs.positive - probs.negative, 3),
      confidence: round(calibrated, 3),
      event: {
        type: eventType,
        scope: i === 0 ? "firm" : r.weighted(["firm", "competitor", "sector"] as const, [0.5, 0.3, 0.2]),
        direction,
        horizon: r.weighted(["short", "medium", "long"] as const, [0.55, 0.3, 0.15]),
      },
      route,
      failedGates: [...new Set(failedGates)].sort(),
      latent,
      correct: r.next() < (route === "PASS" ? 0.93 : route === "REVIEW" ? 0.72 : 0.5) * (0.75 + 0.25 * calibrated),
      calibrated,
    };
  });
}

/** Strip internal fields before sending a record to the UI. */
export function publicRecord(rec: GenRecord): NlpRecord {
  const { latent: _l, correct: _c, calibrated: _k, ...pub } = rec;
  void _l;
  void _c;
  void _k;
  return pub;
}
