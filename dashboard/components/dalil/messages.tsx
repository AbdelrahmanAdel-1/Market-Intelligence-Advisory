"use client";

/**
 * Dalil's conversation: Dalil as a chat participant (avatar, name, time), the user's bubbles, the typing bubble with
 * the real current step, and the welcome screen. Every answer text comes from the server's templates; this file only
 * lays it out. Arabic answers are fully right-to-left; the mascot is never mirrored.
 */
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, Check, CloudOff, Copy, ExternalLink, HelpCircle, Info, ListOrdered, Loader2, Newspaper, RotateCcw, Scale, SearchX, Timer } from "lucide-react";
import { cn } from "@/lib/utils";
import { DalilMascot, type MascotState } from "./mascot";
import { Visual } from "./visuals";
import { WIDE_VISUALS, type DalilAction, type DalilAnswer, type DalilUser } from "./types";

export const ARABIC = /[\u0600-\u06FF]/;
/** A table cell that is a number (rank, %, points, EGP): kept on one line. */
const NUMERIC = /^[\u2066]?(?:EGP |[±+\u2212[]|\d)/;

const TIME = {
  en: new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit" }),
  ar: new Intl.DateTimeFormat("ar-EG-u-nu-latn", { hour: "2-digit", minute: "2-digit" }),
};
const timeOf = (at: number, lang: "en" | "ar") => TIME[lang].format(new Date(at));
export const NAME = { en: "Dalil", ar: "دليل" } as const;

// ── the real steps ────────────────────────────────────────────────────────────────────────────────────────
export type Step = { step: string; via?: string };
type Label = { en: string; ar: string };
const STEP: Record<string, Label> = {
  send: { en: "Sending your question", ar: "أرسل سؤالك" },
  // Reading a typed question (on our server or with the language model) shows the same word.
  "understand:local": { en: "Thinking", ar: "أفكّر" },
  "understand:gemini": { en: "Thinking", ar: "أفكّر" },
  "understand:button": { en: "Using the question you picked", ar: "أستخدم السؤال الذي اخترته" },
  check: { en: "Checking what I understood", ar: "أتحقق مما فهمته" },
  data: { en: "Reading our data", ar: "أقرأ بياناتنا" },
  verify: { en: "Checking every number and link", ar: "أتحقق من كل رقم ورابط" },
  cache: { en: "Found this answered earlier", ar: "وجدتُ إجابة هذا السؤال من قبل" },
};
/** The data step names the answer being prepared (the server sends it). */
const DATA: Record<string, Label> = {
  ranking: { en: "Finding the ranking", ar: "أجد الترتيب" },
  company_rank: { en: "Finding the company's rank", ar: "أجد ترتيب الشركة" },
  why_rank: { en: "Finding the reasons", ar: "أجد الأسباب" },
  rank_change: { en: "Comparing the two days", ar: "أقارن بين اليومين" },
  predicted_vs_actual: { en: "Finding what actually happened", ar: "أجد ما حدث فعلًا" },
  compare_companies: { en: "Comparing the companies", ar: "أقارن بين الشركات" },
  compare_models: { en: "Comparing the models", ar: "أقارن بين النماذج" },
  news_help: { en: "Checking whether news helps", ar: "أتحقق مما إذا كانت الأخبار تساعد" },
  company_summary: { en: "Gathering the company summary", ar: "أجمع ملخص الشركة" },
  news: { en: "Finding the news", ar: "أجد الأخبار" },
  available_data: { en: "Checking what data we hold", ar: "أتحقق من البيانات المتاحة" },
  glossary: { en: "Looking up the term", ar: "أبحث عن المصطلح" },
  capabilities: { en: "Listing what I can do", ar: "أعرض ما أستطيع فعله" },
};
export function stepLabel(s: Step, lang: "en" | "ar"): string {
  if (s.step === "data" && s.via && DATA[s.via]) return DATA[s.via][lang];
  const key = s.via && s.step === "understand" ? `understand:${s.via}` : s.step;
  return (STEP[key] ?? STEP.data)[lang];
}
export const knownStep = (s: Step) => s.step === "data" || !!STEP[s.via && s.step === "understand" ? `understand:${s.via}` : s.step];

// ── pieces ────────────────────────────────────────────────────────────────────────────────────────────────
function Avatar({ state, still, hidden }: { state: MascotState; still: boolean; hidden?: boolean }) {
  if (hidden) return <span aria-hidden className="w-9 shrink-0" />;
  return (
    <span aria-hidden className="flex size-9 shrink-0 items-center justify-center overflow-hidden rounded-full border border-border bg-gradient-to-br from-surface-3 to-tint-violet">
      <DalilMascot state={state} size={24} still={still} />
    </span>
  );
}

function Byline({ lang, at, extra }: { lang: "en" | "ar"; at?: number; extra?: React.ReactNode }) {
  return (
    <p className={cn("mb-1 flex items-center gap-2 text-[12px]", lang === "ar" && "font-arabic")}>
      <span className="font-semibold text-foreground">{NAME[lang]}</span>
      {at !== undefined && <time className="num text-muted-foreground" dateTime={new Date(at).toISOString()}>{timeOf(at, lang)}</time>}
      {extra}
    </p>
  );
}

export function UserMessage({ text, at, user }: { text: string; at: number; user: DalilUser }) {
  const ar = ARABIC.test(text);
  const initial = (user.name?.trim()?.[0] ?? "Y").toUpperCase();
  return (
    <div dir={ar ? "rtl" : "ltr"} className="dalil-rise flex items-end justify-end gap-2">
      <div className="flex max-w-[82%] flex-col items-end">
        <p lang={ar ? "ar" : "en"} className={cn("rounded-2xl rounded-ee-md bg-primary-hover px-3.5 py-2 text-dense whitespace-pre-wrap [overflow-wrap:anywhere] text-primary-foreground shadow-sm", ar && "font-arabic")}>
          <span className="sr-only">{ar ? "أنت: " : "You: "}</span>{text}
        </p>
        <time className="num mt-1 text-[11px] text-muted-foreground" dateTime={new Date(at).toISOString()}>{timeOf(at, ar ? "ar" : "en")}</time>
      </div>
      {user.image ? (
        // eslint-disable-next-line @next/next/no-img-element -- the account picture comes from the sign-in provider
        <img src={user.image} alt="" referrerPolicy="no-referrer" className="size-8 shrink-0 rounded-full border border-border object-cover" />
      ) : (
        <span aria-hidden className="flex size-8 shrink-0 items-center justify-center rounded-full bg-surface-3 text-[13px] font-semibold text-accent-ink">{initial}</span>
      )}
    </div>
  );
}

export function TypingBubble({ steps, lang }: { steps: Step[]; lang: "en" | "ar" }) {
  const current = steps.length ? steps[steps.length - 1] : { step: "send" };
  return (
    <div dir={lang === "ar" ? "rtl" : "ltr"} lang={lang} data-dalil-steps className="dalil-rise flex items-start gap-2.5">
      <Avatar state="thinking" still={false} />
      <div className="min-w-0">
        <Byline lang={lang} />
        <p className={cn("inline-flex items-center gap-2.5 rounded-2xl rounded-ss-md border border-border bg-surface-1 px-3.5 py-2.5 text-[13px] text-text-2", lang === "ar" && "font-arabic")}>
          <span aria-hidden className="flex gap-1">
            <span className="dalil-dot size-1.5 rounded-full bg-accent-ink" />
            <span className="dalil-dot size-1.5 rounded-full bg-accent-ink" />
            <span className="dalil-dot size-1.5 rounded-full bg-accent-ink" />
          </span>
          <span data-dalil-step>{stepLabel(current, lang)}</span>
        </p>
      </div>
    </div>
  );
}

export function DalilMessage({
  answer: a,
  at,
  first,
  latest,
  mood,
  disabled,
  onAction,
  onEvidence,
  opening,
  onRetry,
  full = false,
  chosen,
}: {
  full?: boolean;
  chosen?: string;
  answer: DalilAnswer;
  at: number;
  first: boolean;
  latest: boolean;
  mood: MascotState;
  disabled: boolean;
  onAction: (a: DalilAction, label: string) => void;
  /** A plain click on an evidence link: Dalil makes room and the page opens at the evidence. */
  onEvidence?: (href: string) => void;
  /** The evidence link being opened, if any (shown busy; other clicks are ignored). */
  opening?: string | null;
  onRetry?: () => void;
}) {
  const ar = a.language === "ar";
  const lang = a.language;
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    const v = a.visual;
    const rows = v?.kind === "ranking" ? v.rows.map((r) => `${r.rank}. ${r.ticker}${r.name ? ` · ${r.name}` : ""} · ${r.group} · ${r.volatility ?? "—"}`) : v?.kind === "why" || v?.kind === "rank_change" ? v.bars.map((b) => `${b.label}: ${b.display}`) : v?.kind === "pva" && !a.table ? v.rows.map((r) => `${r.ticker}: ${r.predicted} / ${r.actual}`) : [];
    const parts = [a.text, ...rows, ...a.points.map((p) => `- ${p}`), ...(a.table && !rows.length ? [a.table.head.join(" | "), ...a.table.rows.map((r) => r.join(" | "))] : []), ...a.stories.map((s) => `${s.date} · ${s.source} · ${s.title} ${s.url}`), ...a.notes, ...a.sources.map((s) => `${s.label}: ${location.origin}${s.href}`)];
    try {
      await navigator.clipboard.writeText(parts.join("\n").replace(/[\u2066-\u2069\u200f]/g, ""));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard refused: nothing to do */
    }
  };
  // Small talk: a plain bubble that fits its text; no question icon, understood chips or evidence link.
  const talk = a.status === "smalltalk";
  const calm = a.status !== "answer" && !talk;
  const avatarState: MascotState = latest ? mood : a.status === "unavailable" || a.status === "limited" ? "unavailable" : "idle";

  return (
    <article dir={ar ? "rtl" : "ltr"} lang={lang} className={cn("dalil-msg dalil-rise flex items-start gap-2.5", ar && "font-arabic", !first && "-mt-2")}>
      <Avatar state={avatarState} still={!latest} hidden={!first} />
      <div className="min-w-0 flex-1">
        <h3 className="sr-only">{ar ? "إجابة دليل" : "Dalil's answer"}</h3>
        {first && (
          <Byline
            lang={lang}
            at={at}
            extra={
              <span className="dalil-hover-tools ms-auto flex items-center">
                {a.status === "answer" && (
                  <button type="button" onClick={copy} aria-label={ar ? "انسخ الإجابة" : "Copy the answer"} title={ar ? "انسخ" : "Copy"} className="inline-flex size-9 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none pointer-coarse:size-11">
                    {copied ? <Check className="size-4" aria-hidden /> : <Copy className="size-4" aria-hidden />}
                  </button>
                )}
                {onRetry && (
                  <button type="button" onClick={onRetry} aria-label={ar ? "أعد المحاولة" : "Retry"} title={ar ? "أعد المحاولة" : "Retry"} className="inline-flex size-9 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none pointer-coarse:size-11">
                    <RotateCcw className="size-4" aria-hidden />
                  </button>
                )}
              </span>
            }
          />
        )}

        {a.understood.length > 0 && (
          <ul className="mb-2 flex flex-wrap gap-1" aria-label={ar ? "ما فهمته" : "What I understood"}>
            {a.understood.map((u) => (
              <li key={u} className="inline-flex items-center gap-1 rounded-full border border-border bg-surface-2 px-2 py-0.5 text-[11.5px] text-text-2">
                <Check className="size-3 text-accent-ink" aria-hidden /><bdi>{u}</bdi>
              </li>
            ))}
          </ul>
        )}

        {talk ? (
          <p data-talk className="w-fit max-w-full rounded-2xl rounded-ss-md bg-surface-2 px-3.5 py-2 text-[14.5px] leading-6 text-foreground">{a.text}</p>
        ) : calm ? (
          <div className="flex gap-3 rounded-2xl border border-border bg-surface-1 px-3.5 py-3">
            <CalmIcon status={a.status} />
            <div className="min-w-0">
              <p className="text-dense leading-6 text-foreground">{a.text}</p>
              {a.points.length > 0 && <ul className="mt-1.5 grid list-disc gap-1 ps-5 text-[13px] text-text-2">{a.points.map((p) => <li key={p}>{p}</li>)}</ul>}
            </div>
          </div>
        ) : (
          <p className="text-[15px] leading-6 font-medium text-foreground">{a.text}</p>
        )}

        {/* In full screen, charts and side-by-side cards widen past the text column (up to 1100 px, centred). */}
        {a.visual && <div className={cn("mt-3", full && WIDE_VISUALS.has(a.visual.kind) && "dalil-wide")}><Visual v={a.visual} lang={lang} /></div>}

        {/* The "why" card already shows each factor and its points, so its sentences would only repeat it. */}
        {!calm && a.points.length > 0 && a.visual?.kind !== "why" && (
          <ul className={cn("mt-2 grid gap-1 text-[13px] text-text-2", a.visual ? "text-[12.5px] text-muted-foreground" : "list-disc ps-5")}>
            {a.points.map((p) => <li key={p}>{p}</li>)}
          </ul>
        )}

        {a.table && !a.visual && (
          <div className="mt-3 overflow-x-auto rounded-2xl border border-border bg-surface-1">
            <table className="w-full text-[12.5px]">
              <thead className="bg-surface-2/60 text-muted-foreground"><tr>{a.table.head.map((h) => <th key={h} scope="col" className="px-3 py-2 text-start font-medium">{h}</th>)}</tr></thead>
              <tbody>{a.table.rows.map((r, i) => <tr key={i} className="border-t border-border">{r.map((c, j) => <td key={j} className={cn("px-3 py-2", NUMERIC.test(c) && "num whitespace-nowrap")}><bdi>{c}</bdi></td>)}</tr>)}</tbody>
            </table>
          </div>
        )}

        {a.stories.length > 0 && (
          <ul className="mt-3 grid gap-2" aria-label={ar ? "العناوين" : "Headlines"}>
            {a.stories.map((s) => (
              <li key={s.url} className="group relative rounded-2xl border border-border bg-surface-1 p-3 transition-colors hover:border-primary/40 has-[a:focus-visible]:ring-3 has-[a:focus-visible]:ring-ring/50">
                <p className="mb-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11.5px] text-muted-foreground">
                  <span className="inline-flex items-center gap-1 rounded-md bg-surface-3 px-1.5 py-0.5 font-medium text-text-2"><Newspaper className="size-3" aria-hidden />{s.source}</span>
                  <bdi className="num">{s.date}</bdi>
                </p>
                <p dir="rtl" lang="ar" className="font-arabic leading-6 font-medium text-foreground">
                  <a href={s.url} target="_blank" rel="noopener noreferrer nofollow" className="after:absolute after:inset-0 after:rounded-2xl focus-visible:outline-none">
                    {s.title}
                    <span className="sr-only">{ar ? " (يفتح المصدر في نافذة جديدة)" : " (opens the source in a new tab)"}</span>
                  </a>
                </p>
                <p dir="rtl" lang="ar" className="font-arabic mt-0.5 line-clamp-2 text-[12px] leading-5 text-muted-foreground">{s.excerpt}</p>
                <p className="mt-1.5 inline-flex items-center gap-1 text-[12px] text-link group-hover:underline">
                  {ar ? "اقرأ في المصدر" : "Read at the source"} <ExternalLink className="size-3" aria-hidden />
                </p>
              </li>
            ))}
          </ul>
        )}

        {a.sources.length > 0 && (
          <p className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12.5px]">
            <span className="text-muted-foreground">{ar ? "الدليل في التطبيق:" : "Evidence:"}</span>
            {a.sources.map((s) => (
              <Link
                key={s.href}
                href={s.href}
                aria-busy={opening === s.href || undefined}
                onClick={(e) => {
                  // Ctrl/Cmd/Shift-click and middle-click keep the browser's own behaviour (a new tab or window).
                  if (!onEvidence || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
                  e.preventDefault();
                  onEvidence(s.href);
                }}
                className="inline-flex min-h-8 items-center gap-1 font-medium text-link underline-offset-2 hover:underline aria-busy:opacity-70"
              >
                {s.label}
                {opening === s.href ? <Loader2 className="size-3.5 animate-spin motion-reduce:animate-none" aria-hidden /> : <ArrowRight className="size-3.5 rtl:-scale-x-100" aria-hidden />}
              </Link>
            ))}
          </p>
        )}

        {a.notes.length > 0 && (
          <ul className="mt-2 grid gap-0.5 text-[11.5px] leading-5 text-muted-foreground">{a.notes.map((n) => <li key={n}>{n}</li>)}</ul>
        )}

        {/* Follow-ups and options under the latest answer. Earlier options stay visible but inactive, the picked one
            marked, so the conversation still shows what was asked; earlier related questions are hidden. */}
        {a.buttons.length > 0 && (latest || a.status !== "answer" || chosen) && (
          <div className="mt-3">
            <p id={`related-${at}`} className="mb-1.5 text-[12px] font-medium text-muted-foreground">
              {a.status === "answer" ? (ar ? "أسئلة ذات صلة" : "Related questions") : a.status === "clarify" ? (ar ? "اختر واحدًا" : "Pick one") : ar ? "جرّب أحد هذه" : "Try one of these"}
            </p>
            <ul aria-labelledby={`related-${at}`} className="flex flex-wrap gap-1.5">
              {a.buttons.map((b) => {
                const picked = !latest && chosen === b.label;
                const off = disabled || !latest;
                return (
                  <li key={b.label}>
                    <button
                      type="button"
                      disabled={off}
                      aria-pressed={picked || undefined}
                      onClick={() => onAction(b.action, b.label)}
                      className={cn(
                        "inline-flex min-h-9 items-center gap-1.5 rounded-full border px-3 py-1 text-start text-[12.5px] font-medium transition-colors focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none pointer-coarse:min-h-11",
                        picked
                          ? "border-primary/50 bg-primary/10 text-foreground"
                          : "border-border bg-surface-1 text-foreground hover:border-primary/40 hover:bg-surface-2 disabled:opacity-50 disabled:hover:border-border disabled:hover:bg-surface-1",
                      )}
                    >
                      {picked && <Check className="size-3.5 text-accent-ink" aria-hidden />}
                      <bdi>{b.label}</bdi>
                      {picked && <span className="sr-only">{ar ? " (اخترته)" : " (chosen)"}</span>}
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        )}
      </div>
    </article>
  );
}

/** A quiet icon for answers that are not results: never red, never alarming. */
function CalmIcon({ status }: { status: DalilAnswer["status"] }) {
  const Icon = status === "not_found" ? SearchX : status === "clarify" ? HelpCircle : status === "unavailable" ? CloudOff : status === "limited" ? Timer : Info;
  return (
    <span aria-hidden className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full bg-surface-3 text-accent-ink">
      <Icon className="size-3.5" />
    </span>
  );
}

// ── welcome ───────────────────────────────────────────────────────────────────────────────────────────────
export type WelcomeCard = { kind: "ranking" | "why" | "compare" | "news"; title: string; text: string; action: DalilAction };
const ICON = { ranking: ListOrdered, why: HelpCircle, compare: Scale, news: Newspaper };

export function Welcome({ cards, mood, onPick, wide, lang = "en" }: { cards: WelcomeCard[]; mood: MascotState; onPick: (c: WelcomeCard) => void; wide: boolean; lang?: "en" | "ar" }) {
  const ar = lang === "ar";
  return (
    <div dir={ar ? "rtl" : "ltr"} lang={lang} className={cn("dalil-rise flex flex-col items-center px-1 pt-6 pb-2 text-center", ar && "font-arabic")}>
      <span className="relative">
        <span aria-hidden className="absolute inset-0 -z-10 scale-150 rounded-full bg-[radial-gradient(closest-side,color-mix(in_oklab,var(--glow-from)_45%,transparent),transparent)] blur-xl" />
        <DalilMascot state={mood} size={96} />
      </span>
      <h3 className="mt-4 text-[20px] font-semibold tracking-tight text-foreground">{ar ? "أهلًا، أنا دليل." : "Hi, I’m Dalil."}</h3>
      <p className="mt-1 text-dense text-text-2">{ar ? "كل إجابة ومعها دليلها." : "Every answer comes with its evidence."}</p>
      <ul className={cn("mt-6 grid w-full gap-2 text-start", wide ? "grid-cols-2" : "grid-cols-1 min-[400px]:grid-cols-2")} aria-label={ar ? "أسئلة مقترحة" : "Suggested questions"}>
        {cards.map((c) => {
          const Icon = ICON[c.kind];
          return (
            <li key={c.kind}>
              <button
                type="button"
                onClick={() => onPick(c)}
                className="group flex h-full min-h-[5.5rem] w-full flex-col gap-2 rounded-2xl border border-border bg-surface-1 p-3 text-start transition-colors hover:border-primary/40 hover:bg-surface-2 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
              >
                <span className="flex items-center justify-between">
                  <span className="flex size-8 items-center justify-center rounded-xl bg-surface-3 text-accent-ink"><Icon className="size-4" aria-hidden /></span>
                  <ArrowRight className="size-4 text-muted-foreground transition-transform group-hover:translate-x-0.5 rtl:group-hover:-translate-x-0.5" aria-hidden />
                </span>
                <span className="text-[12px] font-semibold tracking-wide text-muted-foreground uppercase">{c.title}</span>
                <span className="text-[13px] leading-5 font-medium text-foreground">{c.text}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
