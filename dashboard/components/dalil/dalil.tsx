"use client";

/**
 * Dalil (دليل): the launcher and the panel. Every answer text comes from our server templates; this file
 * only lays them out. Never opens by itself. Hidden during the guided demo.
 *
 * Where the launcher sits, so it never covers data or controls:
 * - large screens: floating bottom-right inside the page's right gutter (main and footer keep it empty);
 * - phones and tablets: a compact button in the header (#dalil-slot), and the first-visit note in the page flow
 *   (#dalil-note), where it pushes content down instead of covering it.
 * Progress shows only the steps the server reports as they really start (streamed), nothing invented.
 */
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useId, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { Check, Copy, CornerDownRight, ExternalLink, Eraser, Loader2, RotateCcw, SendHorizontal, Square, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { DalilMascot, type MascotState } from "./mascot";
import { suggestionsFor } from "./suggestions";
import type { DalilAction, DalilAnswer, DalilContext, DalilReply, Message } from "./types";

type Company = { ticker: string; nameEn: string; nameAr: string | null };

const ARABIC = /[\u0600-\u06FF]/;
/** A table cell that is a number (rank, %, points, EGP): kept on one line. */
const NUMERIC = /^[\u2066]?(?:EGP |[±+\u2212[]|\d)/;
const STUDY = { first: "2021-08-01", last: "2022-07-31" };
const MODELS = [
  { value: "", label: "Page model" },
  { value: "a", label: "A · Price" },
  { value: "sentiment", label: "B · + sentiment" },
  { value: "analysis", label: "C · + news analysis" },
  { value: "news-only", label: "D · News only" },
];
const NOTICE_EN = "Dalil answers only from this app's data. It may misunderstand a question, so check what it understood.";
const NOTICE_AR = "يجيب دليل فقط من بيانات هذا التطبيق. قد يسيء فهم السؤال، لذا تحقق مما فهمه.";
const UNAVAILABLE: DalilAnswer = {
  status: "unavailable", language: "en", intent: "none", text: "Dalil is unavailable right now. The rest of the dashboard still works.",
  understood: [], points: [], table: null, stories: [], notes: [], sources: [], buttons: [], mascot: "error",
};
const SEEN_BUBBLE = "dalil:bubble-dismissed";
const HOPPED = "dalil:hopped";

type Step = { step: string; via?: string };
/** The server's real steps, in the question's language. "send" is the request on its way, before any step. */
const STEP_LABEL: Record<string, { en: string; ar: string }> = {
  send: { en: "Sending your question", ar: "أرسل سؤالك" },
  // Both ways of reading a typed question (on our server or with the language model) show the same word.
  "understand:local": { en: "Thinking", ar: "أفكّر" },
  "understand:gemini": { en: "Thinking", ar: "أفكّر" },
  "understand:button": { en: "Using the question you picked", ar: "أستخدم السؤال الذي اخترته" },
  check: { en: "Checking what I understood against our data", ar: "أتحقق مما فهمته مقابل بياناتنا" },
  data: { en: "Reading our data", ar: "أقرأ بياناتنا" },
  verify: { en: "Checking every number and link", ar: "أتحقق من كل رقم ورابط" },
  cache: { en: "Found this question answered earlier", ar: "وجدتُ إجابة هذا السؤال من قبل" },
};
const stepKey = (s: Step) => (s.via ? `${s.step}:${s.via}` : s.step);

/** Reads the NDJSON stream: a line per real step, then the result. */
async function readStream(body: ReadableStream<Uint8Array>, onStep: (s: Step) => void): Promise<DalilReply | null> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let result: DalilReply | null = null;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let i: number;
    while ((i = buffer.indexOf("\n")) >= 0) {
      const line = buffer.slice(0, i).trim();
      buffer = buffer.slice(i + 1);
      if (!line) continue;
      let event: { step?: string; via?: string; result?: DalilReply; error?: string };
      try {
        event = JSON.parse(line);
      } catch {
        continue;
      }
      if (event.step && STEP_LABEL[stepKey({ step: event.step, via: event.via })]) onStep({ step: event.step, via: event.via });
      else if (event.result?.answer) result = event.result;
      else if (event.error) result = null;
    }
  }
  return result;
}

function pageContext(pathname: string, params: URLSearchParams | null): DalilContext {
  const fromPath = pathname.startsWith("/companies/") && pathname !== "/companies/compare" ? pathname.split("/")[2]?.toUpperCase() : null;
  const company = fromPath ?? params?.get("company")?.toUpperCase() ?? params?.get("ticker")?.toUpperCase() ?? null;
  return { page: pathname, model: params?.get("model") ?? null, date: params?.get("date") ?? null, company };
}

const noop = () => () => {};

export function Dalil({ companies }: { companies: Company[] }) {
  const pathname = usePathname() ?? "/";
  const params = useSearchParams();
  const touring = !!params?.get("tour");
  const urlCtx = useMemo(() => pageContext(pathname, params), [pathname, params]);
  const urlKey = `${urlCtx.page}|${urlCtx.model}|${urlCtx.date}|${urlCtx.company}`;

  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [mascot, setMascot] = useState<MascotState>("idle");
  const [edited, setEdited] = useState<{ key: string; ctx: DalilContext } | null>(null);
  const [previous, setPrevious] = useState<DalilAction | null>(null);
  const [lastRequest, setLastRequest] = useState<{ question?: string; action?: DalilAction; shown: string } | null>(null);
  const [failed, setFailed] = useState(false);
  const [bubble, setBubble] = useState(false);
  const [hop, setHop] = useState(0);
  const [announce, setAnnounce] = useState("");
  const [steps, setSteps] = useState<Step[]>([]);
  const [stepLang, setStepLang] = useState<"en" | "ar">("en");
  const abort = useRef<AbortController | null>(null);
  const launcherDesk = useRef<HTMLButtonElement>(null);
  const launcherMob = useRef<HTMLButtonElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const lastHop = useRef(0);
  const nextId = useRef(1);
  const panelId = useId();
  const hydrated = useSyncExternalStore(noop, () => true, () => false);
  const headerSlot = useSyncExternalStore(noop, () => document.getElementById("dalil-slot"), () => null);
  const noteSlot = useSyncExternalStore(noop, () => document.getElementById("dalil-note"), () => null);

  // The context chip follows the page until the user edits it on this page.
  const ctx = edited && edited.key === urlKey ? edited.ctx : urlCtx;
  const setCtx = (patch: Partial<DalilContext>) => setEdited({ key: urlKey, ctx: { ...ctx, ...patch } });

  // First visit: one hop per session, and a small bubble until dismissed.
  useEffect(() => {
    if (touring) return;
    const t = window.setTimeout(() => {
      if (!sessionStorage.getItem(HOPPED)) {
        sessionStorage.setItem(HOPPED, "1");
        lastHop.current = Date.now();
        setHop((h) => h + 1);
      }
      if (!localStorage.getItem(SEEN_BUBBLE)) setBubble(true);
    }, 600);
    return () => window.clearTimeout(t);
  }, [touring]);

  const hopOnHover = () => {
    if (Date.now() - lastHop.current < 3000) return;
    lastHop.current = Date.now();
    setHop((h) => h + 1);
  };
  const dismissBubble = () => {
    setBubble(false);
    localStorage.setItem(SEEN_BUBBLE, "1");
  };

  const openPanel = () => {
    setOpen(true);
    if (bubble) dismissBubble();
    window.setTimeout(() => field.current?.focus(), 30);
  };
  const close = useCallback(() => {
    setOpen(false);
    abort.current?.abort();
    // Focus returns to whichever launcher is shown at this screen size.
    window.setTimeout(() => [launcherDesk.current, launcherMob.current].find((el) => el && el.getClientRects().length > 0)?.focus(), 30);
  }, []);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        close();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, close]);

  useEffect(() => {
    log.current?.scrollTo({ top: log.current.scrollHeight });
  }, [messages, busy]);

  const send = async (req: { question?: string; action?: DalilAction; shown: string }) => {
    if (busy) return;
    const id = nextId.current++;
    setMessages((m) => [...m, { id, role: "user", text: req.shown }]);
    setLastRequest(req);
    setFailed(false);
    setBusy(true);
    setSteps([]);
    setStepLang(ARABIC.test(req.shown) ? "ar" : "en");
    setMascot("thinking");
    setAnnounce("Dalil is looking up the answer.");
    const controller = new AbortController();
    abort.current = controller;
    let reply: DalilReply | null = null;
    try {
      const res = await fetch("/api/dalil", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ question: req.question, action: req.action, context: ctx, previous, stream: true }),
        signal: controller.signal,
      });
      if (res.status === 401) {
        reply = { answer: { ...UNAVAILABLE, status: "unavailable", text: "Your session has ended. Sign in again to use Dalil.", mascot: "idle" }, query: null };
      } else if ((res.headers.get("content-type") ?? "").includes("ndjson") && res.body) {
        reply = (await readStream(res.body, (st) => {
          setSteps((x) => [...x, st]);
        })) ?? { answer: UNAVAILABLE, query: null };
      } else {
        const body = (await res.json()) as Partial<DalilReply>;
        reply = body.answer ? (body as DalilReply) : { answer: UNAVAILABLE, query: null };
      }
    } catch (e) {
      if ((e as Error).name === "AbortError") {
        setMessages((m) => m.filter((x) => x.id !== id));
        if (req.question) setInput(req.question); // stopped by the user: the question was taken back, so return it
        setBusy(false);
        setMascot("idle");
        setAnnounce("Stopped.");
        return;
      }
      reply = { answer: UNAVAILABLE, query: null };
    } finally {
      abort.current = null;
    }
    const answer = reply.answer;
    const lost = answer.status === "unavailable" || answer.status === "limited";
    setMessages((m) => [...m, { id: nextId.current++, role: "dalil", answer }]);
    if (reply.query) setPrevious(reply.query);
    setBusy(false);
    setFailed(lost);
    setMascot(answer.mascot === "happy" ? "happy" : answer.mascot === "error" ? "error" : "idle");
    setAnnounce(`Dalil: ${answer.text}`);
  };

  const submit = () => {
    const q = input.trim();
    if (!q || busy) return;
    setInput("");
    void send({ question: q, shown: q });
  };

  const clear = () => {
    abort.current?.abort();
    setMessages([]);
    setPrevious(null);
    setFailed(false);
    setMascot("idle");
    setAnnounce("Conversation cleared.");
    field.current?.focus();
  };

  const suggestions = suggestionsFor(ctx);

  if (!hydrated || touring) return null;

  return (
    <>
      <p className="sr-only" aria-live="polite" role="status">{announce}</p>

      {/* Large screens: bottom-right inside the right gutter (main and footer keep it empty). Hidden while open. */}
      {!open && (
        <div data-dalil-launcher className="fixed right-4 bottom-5 z-40 hidden w-16 flex-col items-center gap-2 lg:flex">
          {bubble && (
            <div role="note" data-dalil-bubble className="w-[4.75rem] rounded-xl border border-border bg-surface-1 p-1.5 text-center text-[12px] leading-4 text-foreground shadow-lg">
              <p className="px-0.5 pt-0.5">Hi, I&rsquo;m Dalil. Ask me about the rankings.</p>
              <button type="button" onClick={dismissBubble} className="mt-1 inline-flex min-h-11 w-full items-center justify-center rounded-md text-[12px] font-medium text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none">
                Got it
              </button>
            </div>
          )}
          <span className="group relative">
            <button
              ref={launcherDesk}
              type="button"
              onClick={openPanel}
              onMouseEnter={hopOnHover}
              onFocus={hopOnHover}
              aria-label="Open Dalil"
              aria-haspopup="dialog"
              aria-controls={panelId}
              className="flex size-16 items-center justify-center rounded-full border border-border bg-surface-1 shadow-lg transition-colors hover:bg-surface-2 focus-visible:ring-4 focus-visible:ring-ring/60 focus-visible:outline-none"
            >
              <DalilMascot state="idle" size={34} hop={hop} />
            </button>
            <span role="tooltip" className="pointer-events-none absolute right-0 bottom-full mb-2 hidden rounded-md bg-foreground px-2 py-1 text-[12px] whitespace-nowrap text-background group-hover:block group-focus-within:block">
              Open Dalil
            </span>
          </span>
        </div>
      )}

      {/* Phones and tablets: a compact button in the header. */}
      {headerSlot && !open && createPortal(
        <button
          ref={launcherMob}
          type="button"
          onClick={openPanel}
          aria-label="Open Dalil"
          aria-haspopup="dialog"
          aria-controls={panelId}
          title="Open Dalil"
          data-dalil-launcher
          className="inline-flex size-11 items-center justify-center rounded-full border border-border bg-surface-1 transition-colors hover:bg-surface-2 focus-visible:ring-4 focus-visible:ring-ring/60 focus-visible:outline-none"
        >
          <DalilMascot state="idle" size={28} hop={hop} />
        </button>,
        headerSlot,
      )}

      {/* Phones and tablets: the first-visit note sits in the page flow and pushes content down. */}
      {noteSlot && bubble && !open && createPortal(
        <div role="note" data-dalil-bubble className="mb-4 flex items-center gap-2 rounded-xl border border-border bg-surface-1 py-1 ps-3 pe-1 text-dense text-foreground">
          <p className="min-w-0 flex-1">Hi, I&rsquo;m Dalil. Ask me about the rankings.</p>
          <button type="button" onClick={openPanel} className="inline-flex min-h-11 items-center rounded-md px-3 font-medium text-link hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none">
            Ask Dalil
          </button>
          <button type="button" onClick={dismissBubble} aria-label="Dismiss" className="inline-flex size-11 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none">
            <X className="size-4" aria-hidden />
          </button>
        </div>,
        noteSlot,
      )}

      {open && (
        <section
          id={panelId}
          role="dialog"
          aria-modal="false"
          aria-labelledby={`${panelId}-title`}
          className="fixed inset-0 z-50 flex flex-col bg-surface-1 sm:inset-y-0 sm:right-0 sm:left-auto sm:w-[420px] sm:border-l sm:border-border sm:shadow-2xl"
          style={{ height: "100dvh" }}
        >
          <header className="flex items-center gap-2 border-b border-border px-3 py-2">
            <DalilMascot state={mascot} size={32} />
            <h2 id={`${panelId}-title`} className="flex min-w-0 items-center gap-2 text-[15px] font-semibold text-foreground">
              Dalil <span aria-hidden className="text-muted-foreground">|</span> <span lang="ar" className="font-arabic">دليل</span>
              <span className="rounded-full bg-surface-3 px-2 py-0.5 text-[11px] font-medium text-text-2">Beta</span>
            </h2>
            <span className="ml-auto flex items-center">
              <IconButton label="Clear the conversation" onClick={clear} disabled={!messages.length && !busy}><Eraser className="size-4" aria-hidden /></IconButton>
              <IconButton label="Close Dalil" onClick={close}><X className="size-5" aria-hidden /></IconButton>
            </span>
          </header>

          <ContextChip ctx={ctx} companies={companies} onChange={setCtx} />

          <div ref={log} role="log" aria-label="Conversation with Dalil" aria-live="off" className="min-h-0 flex-1 overflow-y-auto px-3 py-3">
            {messages.length === 0 && (
              <div className="flex flex-col items-center px-2 pt-4 text-center">
                <DalilMascot state="idle" size={64} />
                <p className="mt-3 text-[15px] font-semibold text-foreground">Every answer comes with its evidence.</p>
                <p lang="ar" dir="rtl" className="font-arabic mt-1 text-dense text-text-2">كل إجابة ومعها دليلها.</p>
                <ul className="mt-5 grid w-full gap-2" aria-label="Suggested questions">
                  {suggestions.map((sug) => (
                    <li key={sug.text}>
                      <button
                        type="button"
                        dir={sug.lang === "ar" ? "rtl" : "ltr"}
                        lang={sug.lang}
                        onClick={() => void send({ action: sug.action, shown: sug.text })}
                        className={cn("min-h-11 w-full rounded-lg border border-border bg-background px-3 py-2 text-start text-dense text-foreground hover:bg-surface-2 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none", sug.lang === "ar" && "font-arabic")}
                      >
                        {sug.text}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <ol className="grid gap-3">
              {messages.map((m, i) => (
                <li key={m.id}>
                  {m.role === "user" ? (
                    <p dir="auto" lang={ARABIC.test(m.text) ? "ar" : "en"} className={cn("ml-auto w-fit max-w-[85%] rounded-xl rounded-br-sm bg-primary-hover px-3 py-2 text-dense whitespace-pre-wrap text-primary-foreground", ARABIC.test(m.text) && "font-arabic")}>
                      <span className="sr-only">You: </span>{m.text}
                    </p>
                  ) : (
                    <AnswerCard answer={m.answer} latest={i === messages.length - 1} disabled={busy} onAction={(a, label) => void send({ action: a, shown: label })} />
                  )}
                </li>
              ))}
            </ol>
            {busy && <ProgressSteps steps={steps} lang={stepLang} />}
            {failed && lastRequest && !busy && (
              <button type="button" onClick={() => { setInput(""); setMessages((m) => m.slice(0, -2)); void send(lastRequest); }} className="mt-2 inline-flex min-h-11 items-center gap-1.5 rounded-lg border border-border px-3 text-dense font-medium text-foreground hover:bg-surface-2 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none">
                <RotateCcw className="size-4" aria-hidden /> Retry
              </button>
            )}
          </div>

          <div className="border-t border-border px-3 pt-2 pb-[max(0.5rem,env(safe-area-inset-bottom))]">
            <form
              className="flex items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                submit();
              }}
            >
              <label htmlFor={`${panelId}-q`} className="sr-only">Ask Dalil about the data in this app</label>
              <textarea
                id={`${panelId}-q`}
                ref={field}
                value={input}
                dir="auto"
                rows={1}
                maxLength={300}
                placeholder="Ask about the rankings…  اسأل عن الترتيب…"
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    submit();
                  }
                }}
                className="max-h-32 min-h-11 flex-1 resize-none rounded-lg border border-input bg-background px-3 py-2.5 text-dense text-foreground placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
              />
              {busy ? (
                <button type="button" onClick={() => abort.current?.abort()} aria-label="Stop" className="inline-flex size-11 items-center justify-center rounded-lg border border-border text-foreground hover:bg-surface-2 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none">
                  <Square className="size-4" aria-hidden />
                </button>
              ) : (
                <button type="submit" aria-label="Send" disabled={!input.trim()} className="inline-flex size-11 items-center justify-center rounded-lg bg-primary-hover text-primary-foreground hover:bg-primary-pressed focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none disabled:opacity-50">
                  <SendHorizontal className="size-4" aria-hidden />
                </button>
              )}
            </form>
            <p className="mt-2 text-[11px] leading-4 text-muted-foreground">{NOTICE_EN}</p>
            <p lang="ar" dir="rtl" className="font-arabic mt-1 text-[11px] leading-4 text-muted-foreground">{NOTICE_AR}</p>
          </div>
        </section>
      )}
    </>
  );
}

/** The steps the server has reported, as they really started. The last one is in progress. */
function ProgressSteps({ steps, lang }: { steps: Step[]; lang: "en" | "ar" }) {
  const all: Step[] = [{ step: "send" }, ...steps];
  return (
    <ol data-dalil-steps aria-hidden dir={lang === "ar" ? "rtl" : "ltr"} lang={lang} className={cn("mt-3 grid gap-1 text-[12.5px] text-muted-foreground", lang === "ar" && "font-arabic")}>
      {all.map((s, i) => {
        const current = i === all.length - 1;
        return (
          <li key={`${stepKey(s)}-${i}`} className={cn("flex items-center gap-2", current && "text-foreground")}>
            {current ? <Loader2 className="size-3.5 shrink-0 animate-spin motion-reduce:animate-none" aria-hidden /> : <Check className="size-3.5 shrink-0 text-pos" aria-hidden />}
            {STEP_LABEL[stepKey(s)][lang]}
          </li>
        );
      })}
    </ol>
  );
}

function IconButton({ label, onClick, disabled, children }: { label: string; onClick: () => void; disabled?: boolean; children: React.ReactNode }) {
  return (
    <button type="button" onClick={onClick} disabled={disabled} aria-label={label} title={label} className="inline-flex size-11 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none disabled:opacity-40">
      {children}
    </button>
  );
}

/** Model, date and company the next question will use. Editable; follows the page until changed. */
function ContextChip({ ctx, companies, onChange }: { ctx: DalilContext; companies: Company[]; onChange: (p: Partial<DalilContext>) => void }) {
  const field = "h-11 min-w-0 rounded-md border border-input bg-background px-2 text-[13px] text-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none";
  const raw = ctx.model?.toLowerCase() ?? "";
  const alias: Record<string, string> = { b: "sentiment", news: "sentiment", c: "analysis", d: "news-only", newsonly: "news-only", price: "a" };
  const model = MODELS.find((m) => m.value === raw)?.value ?? alias[raw] ?? "";
  return (
    <fieldset className="border-b border-border bg-surface-2 px-3 py-2">
      <legend className="sr-only">Context for the next question</legend>
      <p className="mb-1.5 text-[12px] text-muted-foreground">Asking about (change if needed):</p>
      <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-[1.2fr_1fr_1fr]">
        <label className="sr-only" htmlFor="dalil-model">Model</label>
        <select id="dalil-model" className={cn(field, "col-span-2 sm:col-span-1")} value={model} onChange={(e) => onChange({ model: e.target.value || null })}>
          {MODELS.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
        </select>
        <label className="sr-only" htmlFor="dalil-date">Date</label>
        <input id="dalil-date" type="date" className={field} min={STUDY.first} max={STUDY.last} value={ctx.date ?? ""} onChange={(e) => onChange({ date: e.target.value || null })} />
        <label className="sr-only" htmlFor="dalil-company">Company</label>
        <select id="dalil-company" className={field} value={ctx.company ?? ""} onChange={(e) => onChange({ company: e.target.value || null })}>
          <option value="">No company</option>
          {companies.map((c) => <option key={c.ticker} value={c.ticker}>{c.ticker}</option>)}
        </select>
      </div>
      {!ctx.date && <p className="mt-1 text-[11px] text-muted-foreground">No date chosen: Dalil uses the page&rsquo;s day, or asks.</p>}
    </fieldset>
  );
}

function AnswerCard({ answer: a, onAction, disabled, latest }: { answer: DalilAnswer; onAction: (a: DalilAction, label: string) => void; disabled: boolean; latest: boolean }) {
  const ar = a.language === "ar";
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    const parts = [a.text, ...a.points.map((p) => `- ${p}`), ...(a.table ? [a.table.head.join(" | "), ...a.table.rows.map((r) => r.join(" | "))] : []), ...a.stories.map((s) => `${s.date} · ${s.source} · ${s.title} ${s.url}`), ...a.notes, ...a.sources.map((s) => `${s.label}: ${location.origin}${s.href}`)];
    try {
      await navigator.clipboard.writeText(parts.join("\n").replace(/[\u2066-\u2069\u200f]/g, ""));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard refused: nothing to do */
    }
  };
  return (
    <article dir={ar ? "rtl" : "ltr"} lang={a.language} className={cn("w-full max-w-[96%] rounded-xl rounded-bl-sm border border-border bg-background p-3 text-dense text-foreground", ar && "font-arabic")}>
      <h3 className="sr-only">{ar ? "إجابة دليل" : "Dalil's answer"}</h3>
      {a.understood.length > 0 && (
        <div className="mb-2">
          <p className="text-[11px] font-medium text-muted-foreground">{ar ? "ما فهمته:" : "What I understood:"}</p>
          <ul className="mt-1 flex flex-wrap gap-1">
            {a.understood.map((u) => <li key={u} className="rounded-full bg-surface-3 px-2 py-0.5 text-[12px] text-text-2"><bdi>{u}</bdi></li>)}
          </ul>
        </div>
      )}
      <p className={cn("leading-6", a.status === "answer" && "font-medium")}>{a.text}</p>
      {a.points.length > 0 && <ul className="mt-2 grid list-disc gap-1 ps-5 text-text-2">{a.points.map((p) => <li key={p}>{p}</li>)}</ul>}
      {a.table && (
        <div className="mt-2 overflow-x-auto rounded-md border border-border">
          <table className="w-full text-[12.5px]">
            <thead className="bg-surface-2 text-muted-foreground"><tr>{a.table.head.map((h) => <th key={h} scope="col" className="px-2 py-1.5 text-start font-medium">{h}</th>)}</tr></thead>
            <tbody>{a.table.rows.map((r, i) => <tr key={i} className="border-t border-border">{r.map((c, j) => <td key={j} className={cn("px-2 py-1.5", NUMERIC.test(c) && "num whitespace-nowrap")}><bdi>{c}</bdi></td>)}</tr>)}</tbody>
          </table>
        </div>
      )}
      {a.stories.length > 0 && (
        <ul className="mt-2 grid gap-2">
          {a.stories.map((s) => (
            <li key={s.url} className="rounded-md border border-border p-2">
              <p dir="rtl" lang="ar" className="font-arabic font-medium">{s.title}</p>
              <p dir="rtl" lang="ar" className="font-arabic mt-0.5 line-clamp-2 text-[12px] text-muted-foreground">{s.excerpt}</p>
              <p className="mt-1 flex flex-wrap items-center gap-x-2 text-[12px] text-muted-foreground">
                <bdi>{s.date}</bdi> · <span>{s.source}</span> ·
                <a href={s.url} target="_blank" rel="noopener noreferrer nofollow" className="inline-flex items-center gap-1 text-link hover:underline">
                  {ar ? "المصدر" : "Source"} <ExternalLink className="size-3" aria-hidden /><span className="sr-only">{ar ? "(يفتح في نافذة جديدة)" : "(opens in a new tab)"}</span>
                </a>
              </p>
            </li>
          ))}
        </ul>
      )}
      {a.sources.length > 0 && (
        <p className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[12.5px]">
          <span className="text-muted-foreground">{ar ? "المصدر في التطبيق:" : "Evidence:"}</span>
          {a.sources.map((s) => <Link key={s.href} href={s.href} className="font-medium text-link underline-offset-2 hover:underline">{s.label}</Link>)}
        </p>
      )}
      {a.notes.length > 0 && <ul className="mt-2 grid gap-0.5 text-[12px] text-muted-foreground">{a.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
      {a.status === "answer" && (
        <div className="mt-2 flex justify-end">
          <button type="button" onClick={copy} aria-label={ar ? "انسخ الإجابة" : "Copy the answer"} title={ar ? "انسخ" : "Copy"} className="inline-flex size-11 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none">
            {copied ? <Check className="size-4" aria-hidden /> : <Copy className="size-4" aria-hidden />}
          </button>
        </div>
      )}
      {/* Follow-ups (or clarification options) only under the latest answer, like suggested replies in a chat. */}
      {latest && a.buttons.length > 0 && (
        a.status === "answer" ? (
          <div className="mt-1 border-t border-border pt-2">
            <p id={`related-${a.intent}`} className="mb-1.5 text-[12px] font-medium text-muted-foreground">{ar ? "أسئلة ذات صلة" : "Related questions"}</p>
            <ul aria-labelledby={`related-${a.intent}`} className="grid gap-1.5">
              {a.buttons.map((b) => (
                <li key={b.label}>
                  <button type="button" disabled={disabled} onClick={() => onAction(b.action, b.label)} className="group flex min-h-11 w-full items-center gap-2 rounded-lg border border-border bg-surface-1 px-3 py-2 text-start text-[13px] font-medium text-foreground hover:bg-surface-2 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none disabled:opacity-50">
                    <CornerDownRight className="size-3.5 shrink-0 text-muted-foreground rtl:-scale-x-100" aria-hidden />
                    <bdi>{b.label}</bdi>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            {a.buttons.map((b) => (
              <button key={b.label} type="button" disabled={disabled} onClick={() => onAction(b.action, b.label)} className="min-h-11 rounded-lg border border-border bg-surface-1 px-3 text-[13px] font-medium text-foreground hover:bg-surface-2 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none disabled:opacity-50">
                <bdi>{b.label}</bdi>
              </button>
            ))}
          </div>
        )
      )}
    </article>
  );
}
