import type { RankChange } from "@/lib/data";
import { FEATURE_AR, ltrNumbers } from "@/i18n/data-ar";

/**
 * The "In plain words" sentences of "Why did the rank change?", rebuilt from the structured numbers so they can be
 * shown in Arabic. The rules mirror summarise() in src/egx_mi/api/change.py one for one; in English the output is
 * identical to the API's own summary (checked against real responses), so both languages make the same claims.
 */
const MONTHS_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTHS_AR = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"];

const day = (iso: string, ar: boolean) => {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return `${d} ${(ar ? MONTHS_AR : MONTHS_EN)[m - 1]} ${y}`;
};
/** Python f"{v * 100:.1f}". */
const pts = (v: number) => (v * 100).toFixed(1);
/** Python f"{'+' if v >= 0 else '−'}{abs(v) * 100:.1f}". */
const signed = (v: number) => `${v >= 0 ? "+" : "−"}${(Math.abs(v) * 100).toFixed(1)}`;

const placesEn = (n: number) => `${n} place${n !== 1 ? "s" : ""}`;
/** Digits kept, as everywhere in the Arabic app: "مركزًا واحدًا", "مركزين", "3 مراكز", "11 مركزًا". */
const placesAr = (n: number) => (n === 1 ? "مركزًا واحدًا" : n === 2 ? "مركزين" : n >= 3 && n <= 10 ? `${n} مراكز` : `${n} مركزًا`);

type Part = RankChange["parts"][number];

export function rankSummary(c: RankChange, letter: string, lang: "en" | "ar"): string[] {
  const ar = lang === "ar";
  const { rank, before, after, companies, ticker } = c;
  const d1 = day(before.date, ar);
  const d2 = day(after.date, ar);
  const out: string[] = [];
  const moved = rank.before - rank.after;
  const change = c.scoreChange;
  const name = (p: Part) => (ar ? FEATURE_AR[p.feature] ?? p.label : p.label.toLowerCase());
  const join = (xs: string[]) => xs.join(ar ? " و" : " and ");
  const tidy = (xs: string[]) => (ar ? xs.map(ltrNumbers) : xs);

  if (ar) {
    const where = moved === 0 ? "بلا تغيير" : `${moved > 0 ? "صعودًا" : "هبوطًا"} ${placesAr(Math.abs(moved))}`;
    out.push(`وضع النموذج ${letter} شركة ${ticker} في المركز ${rank.before} من ${companies} يوم ${d1} وفي المركز ${rank.after} من ${companies} يوم ${d2} (${where}؛ المركز 1 = أكبر تحركات متوقعة في السعر).`);
    out.push(change ? `${change > 0 ? "ارتفعت" : "انخفضت"} درجتها بمقدار ${pts(Math.abs(change))} نقطة، من ${pts(before.score)} إلى ${pts(after.score)}.` : "لم تتغير درجتها.");
  } else {
    const where = moved === 0 ? "unchanged" : `${moved > 0 ? "up" : "down"} ${placesEn(Math.abs(moved))}`;
    out.push(`Model ${letter} placed ${ticker} ${rank.before} of ${companies} on ${d1} and ${rank.after} of ${companies} on ${d2} (${where}; place 1 = the largest expected price moves).`);
    const direction = change > 0 ? "rose" : change < 0 ? "fell" : "did not change";
    out.push(change ? `Its score ${direction} by ${pts(Math.abs(change))} points, from ${pts(before.score)} to ${pts(after.score)}.` : "Its score did not change.");
  }

  // Python's sorted() is stable; so is Array.prototype.sort.
  const ups = c.parts.filter((p) => p.total > 0).sort((a, b) => b.total - a.total).slice(0, 2);
  const downs = c.parts.filter((p) => p.total < 0).sort((a, b) => a.total - b.total).slice(0, 2);
  const listed = (ps: Part[]) => join(ps.map((p) => `${name(p)} (${signed(p.total)} ${ar ? "نقطة" : "points"})`));
  if (ups.length) out.push(ar ? `من بين المقاييس المفردة، كان أكثر ما رفع الدرجة: ${listed(ups)}.` : `Of the single measures, the score was raised most by ${listed(ups)}.`);
  if (downs.length) out.push(ar ? `من بين المقاييس المفردة، كان أكثر ما خفضها: ${listed(downs)}.` : `Of the single measures, it was lowered most by ${listed(downs)}.`);

  const news = c.parts.filter((p) => p.kind === "news").reduce((s, p) => s + p.total, 0);
  const price = c.parts.filter((p) => p.kind === "price").reduce((s, p) => s + p.total, 0);
  if (c.parts.some((p) => p.kind === "news") && c.parts.some((p) => p.kind === "price")) {
    out.push(ar
      ? `بحساب قيمها وأوزانها معًا، تضيف مدخلات السعر ${signed(price)} نقطة ومدخلات الأخبار ${signed(news)} نقطة إلى التغيّر.`
      : `Counting both their values and their weights, price inputs add ${signed(price)} points and news inputs ${signed(news)} points to the change.`);
  }
  const refit = c.weightTotal + c.interceptPart;
  if (c.refitted) {
    out.push(ar
      ? `أُعيد تدريب النموذج بين اليومين (دُرّب على بيانات حتى ${day(before.trainedThrough, true)}، ثم حتى ${day(after.trainedThrough, true)})؛ وتفسّر الأوزان الجديدة والثابت الجديد ${signed(refit)} نقطة من التغيّر.`
      : `The model was refitted between the two days (trained on data up to ${day(before.trainedThrough, false)}, then up to ${day(after.trainedThrough, false)}); the new weights and intercept account for ${signed(refit)} points of the change.`);
  } else {
    out.push(ar ? "يستخدم اليومان التدريب نفسه للنموذج، لذا يأتي التغيّر كله من المدخلات." : "Both days use the same fit of the model, so the whole change comes from the inputs.");
  }
  if (rank.mainly === "others") {
    out.push(ar
      ? `تحرّك المركز أساسًا لأن درجات الشركات الأخرى تغيّرت: بدرجتها الجديدة مقابل درجات الشركات الأخرى السابقة كانت ستحتل المركز ${rank.counterfactual} من ${companies}.`
      : `The rank moved mainly because other companies' scores changed: with its new score against the others' earlier scores it would have been ${rank.counterfactual} of ${companies}.`);
  } else if (rank.mainly === "own" && moved) {
    out.push(ar ? "تحرّك المركز أساسًا بسبب تغيّر درجتها هي." : "The rank moved mainly because of its own score change.");
  } else if (rank.mainly === "both" && moved) {
    out.push(ar ? "حرّك تغيّر درجتها وتغيّرات الشركات الأخرى المركز بقدر متقارب." : "Its own score change and the other companies' changes moved the rank by about the same amount.");
  }
  out.push(ar ? "تصف هذه الأرقام حساب النموذج، لا أسبابًا في الواقع." : "These figures describe the model's arithmetic, not real-world causes.");
  return tidy(out);
}
