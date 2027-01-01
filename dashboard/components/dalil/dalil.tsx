"use client";

/**
 * Dalil (دليل): the launcher and the panel. Every answer text comes from our server templates; this file only lays
 * them out. Never opens by itself. Hidden during the guided demo.
 *
 * Sizes: side panel, resizable, and full screen.
 * - 1280 px and wider: the side panel pushes and resizes the page (never covers it). 380-600 px, default 440,
 *   the last width is remembered.
 * - below 1280 px: the side panel overlays the page. Phones: always full screen, with the input above the keyboard.
 * - full screen fills the app window: messages in a centred column (max 820 px); on wide screens a side column shows
 *   suggested questions and the current model, date and company.
 * The conversation, typed text and scroll position survive size changes. Esc leaves full screen first, then closes.
 * Exactly one scroll area (the messages); header and input stay fixed.
 * Progress shows only the steps the server reports as they really start (streamed), nothing invented.
 */
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useLocale } from "next-intl";
import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { ArrowDown, Info, Maximize2, Minimize2, SendHorizontal, Square, SquarePen, X } from "lucide-react";
import { MODELS } from "@/lib/models";
import { cn } from "@/lib/utils";
import { ContextChips, dayLabel, dayOf, modelOf } from "./context-chips";
import { DalilMascot, type MascotState } from "./mascot";
import { ARABIC, DalilMessage, TypingBubble, UserMessage, Welcome, knownStep, type Step } from "./messages";
import { freshButtons, suggestionsFor, welcomeCards } from "./suggestions";
import type { Company, DalilAction, DalilAnswer, DalilCalendar, DalilContext, DalilReply, DalilUser, Message } from "./types";

/** Browser storage that never throws: blocked site data (private mode, strict settings) only loses the memory. */
type StoreName = "localStorage" | "sessionStorage";
function readStore(name: StoreName, key: string): string | null {
  try { return window[name].getItem(key); } catch { return null; }
}
function writeStore(name: StoreName, key: string, value: string) {
  try { window[name].setItem(key, value); } catch { /* storage blocked */ }
}


const UNAVAILABLE: DalilAnswer = {
  status: "unavailable", language: "en", intent: "none", text: "Dalil is unavailable right now. The rest of the dashboard still works.",
  understood: [], points: [], table: null, stories: [], notes: [], sources: [], buttons: [], mascot: "error",
};
const SEEN_BUBBLE = "dalil:bubble-dismissed";
const GREETED = "dalil:greeted";
const WIDTH_KEY = "dalil:width";
const MIN_W = 380;
const MAX_W = 600;
const DEFAULT_W = 440;
const SLEEP_MS = 120_000;

/** Room the page needs beside the side panel (px), and what the shell around it takes. */
const PAGE_MIN = 700;
const SIDEBAR_OPEN = 232;
const SIDEBAR_COLLAPSED = 64;
const MAIN_GUTTERS = 48;   // the main area's side padding while Dalil pushes (the launcher's gutter is not needed)

const NOTICE = {
  en: "Dalil answers only from this app's data, with our own fixed sentences. Some questions are processed by Google Gemini to understand them. Do not enter personal information. Dalil may misunderstand a question, so check what it understood.",
  ar: "يجيب دليل فقط من بيانات هذا التطبيق، بجمل ثابتة نكتبها نحن. تُعالَج بعض الأسئلة عبر Google Gemini لفهمها. لا تُدخل معلومات شخصية. قد يسيء دليل فهم السؤال، لذا تحقق مما فهمه.",
};
const UI = {
  en: {
    placeholder: "Ask about rankings, news or models…", footnote: "Answers come only from this app's data", notice: "About Dalil's answers",
    full: "Full screen", exitFull: "Exit full screen", backToChat: "Back to conversation", backToFull: "Back to full screen", opening: "Opening the page…", evidenceMissing: "That part of the page is not shown here, so nothing is highlighted.", evidenceFailed: "The page did not open. Try the link again.", newChat: "New chat", close: "Close Dalil", send: "Send", stop: "Stop", jump: "Jump to latest",
    ready: "Ready", working: "Working", unavailable: "Unavailable",
    open: "Open Dalil", resize: "Resize Dalil", newConversation: "New conversation.", hi: "Hi, I’m Dalil. Ask me about the rankings.",
    ask: "Ask Dalil", dismiss: "Dismiss", context: "Context and suggestions", sessionEnded: "Your session has ended. Sign in again to use Dalil.",
    stopped: "Stopped.", askLabel: "Ask Dalil about the data in this app",
    gotIt: "Got it", askingAbout: "Asking about", model: "Model", day: "Day", company: "Company", latest: "Latest", allCompanies: "All companies", changeHint: "Change these with the chips above the conversation.", suggested: "Suggested questions",
  },
  ar: {
    placeholder: "اسأل عن الترتيب أو الأخبار أو النماذج…", footnote: "الإجابات من بيانات هذا التطبيق فقط", notice: "عن إجابات دليل",
    full: "ملء الشاشة", exitFull: "الخروج من ملء الشاشة", backToChat: "العودة إلى المحادثة", backToFull: "العودة إلى ملء الشاشة", opening: "جارٍ فتح الصفحة…", evidenceMissing: "هذا الجزء غير معروض في الصفحة، لذلك لم يُميَّز شيء.", evidenceFailed: "لم تُفتح الصفحة. جرّب الرابط مرة أخرى.", newChat: "محادثة جديدة", close: "أغلق دليل", send: "أرسل", stop: "أوقف", jump: "انتقل إلى الأحدث",
    ready: "جاهز", working: "يعمل", unavailable: "غير متاح",
    open: "افتح دليل", resize: "غيّر عرض دليل", newConversation: "محادثة جديدة.", hi: "أهلًا، أنا دليل. اسألني عن الترتيب.",
    ask: "اسأل دليل", dismiss: "إغلاق", context: "السياق والاقتراحات", sessionEnded: "انتهت جلستك. سجّل الدخول مرة أخرى لاستخدام دليل.",
    stopped: "توقف.", askLabel: "اسأل دليل عن بيانات هذا التطبيق",
    gotIt: "حسنًا", askingAbout: "موضوع السؤال", model: "النموذج", day: "اليوم", company: "الشركة", latest: "الأحدث", allCompanies: "كل الشركات", changeHint: "غيّرها من الأزرار أعلى المحادثة.", suggested: "أسئلة مقترحة",
  },
} as const;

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
      if (event.step && knownStep({ step: event.step, via: event.via })) onStep({ step: event.step, via: event.via });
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
type Tier = "desktop" | "tablet" | "mobile";
const onResize = (cb: () => void) => {
  window.addEventListener("resize", cb);
  return () => window.removeEventListener("resize", cb);
};
const tierNow = (): Tier => (window.innerWidth >= 1280 ? "desktop" : window.innerWidth >= 640 ? "tablet" : "mobile");
const fineNow = () => window.matchMedia("(pointer: fine)").matches;

/** Eyes that softly follow the mouse (desktop, fine pointer), max 3 units. */
function useGaze(enabled: boolean) {
  const ref = useRef<HTMLElement | null>(null);
  const [gaze, setGaze] = useState<{ x: number; y: number } | null>(null);
  useEffect(() => {
    if (!enabled || !fineNow()) return;
    let frame = 0;
    const onMove = (e: PointerEvent) => {
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        const r = ref.current?.getBoundingClientRect();
        if (!r || !r.width) return;
        const dx = e.clientX - (r.left + r.width / 2);
        const dy = e.clientY - (r.top + r.height / 2);
        const k = 3 / Math.max(120, Math.hypot(dx, dy));
        setGaze({ x: Math.round(dx * k * 10) / 10, y: Math.round(dy * k * 10) / 10 });
      });
    };
    window.addEventListener("pointermove", onMove);
    return () => {
      window.removeEventListener("pointermove", onMove);
      cancelAnimationFrame(frame);
    };
  }, [enabled]);
  return [ref, enabled ? gaze : null] as const;
}

/**
 * The evidence on the page: a ranking row for a company on the Rankings page, else the section named in the link's
 * #anchor, else the page heading. Nothing else is ever highlighted; if the exact item is missing, nothing is.
 * Waits up to 6 s for streamed sections.
 */
async function highlight(url: URL): Promise<boolean> {
  const company = url.searchParams.get("company");
  const find = (): HTMLElement | null => {
    if (url.pathname === "/risk-ranking" && company) return document.querySelector<HTMLElement>(`[data-evidence-row="${CSS.escape(company)}"]`);
    if (url.hash) return document.getElementById(decodeURIComponent(url.hash.slice(1)));
    return document.querySelector<HTMLElement>("main h1");
  };
  let el = find();
  for (let waited = 0; !el && waited < 6000; waited += 150) {
    await new Promise((r) => window.setTimeout(r, 150));
    el = find();
  }
  if (!el) return false;
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  el.scrollIntoView({ block: el.tagName === "TR" ? "center" : "start", behavior: reduced ? "auto" : "smooth" });
  if (!el.hasAttribute("tabindex") && !/^(A|BUTTON|INPUT|SELECT|TEXTAREA)$/.test(el.tagName)) el.setAttribute("tabindex", "-1");
  el.focus({ preventScroll: true });
  el.setAttribute("data-evidence-highlight", "");
  window.setTimeout(() => el.removeAttribute("data-evidence-highlight"), 2000);
  return true;
}

/** The first word of the user's name, letters only (Latin or Arabic), for a greeting. Never sent anywhere. */
function firstName(name: string | null): string | null {
  const w = (name ?? "").trim().split(/\s+/)[0] ?? "";
  return /^[\p{L}\p{N}'-]{1,30}$/u.test(w) ? w : null;
}

export function Dalil({ companies, calendar, tops, user }: { companies: Company[]; calendar: DalilCalendar; tops: Partial<Record<string, string>>; user: DalilUser }) {
  const appLang: "en" | "ar" = useLocale() === "ar" ? "ar" : "en";
  const pathname = usePathname() ?? "/";
  const params = useSearchParams();
  const touring = !!params?.get("tour");
  const urlCtx = useMemo(() => pageContext(pathname, params), [pathname, params]);
  const urlKey = `${urlCtx.page}|${urlCtx.model}|${urlCtx.date}|${urlCtx.company}`;

  const [open, setOpen] = useState(false);
  const [full, setFull] = useState(false);
  const router = useRouter();
  // Evidence links: Dalil makes room for the page (side panel on wide screens, tucked away on phones and tablets),
  // the page scrolls to the evidence and highlights it; Back restores Dalil as it was.
  const [minimized, setMinimized] = useState(false);
  const [opening, setOpening] = useState<string | null>(null);
  const [evidenceNote, setEvidenceNote] = useState<"missing" | "failed" | null>(null);
  const [shrunk, setShrunk] = useState(false);
  const back = useRef<{ url: string; full: boolean; fromBottom: number } | null>(null);
  const [width, setWidth] = useState(DEFAULT_W);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [mood, setMood] = useState<MascotState>("idle");
  const [typing, setTyping] = useState(false);
  const [sleepy, setSleepy] = useState(false);
  const [edited, setEdited] = useState<{ key: string; ctx: DalilContext } | null>(null);
  const [previous, setPrevious] = useState<DalilAction | null>(null);
  // What this chat remembers for fixed replies: the last reply's id (never repeated twice in a row), the unclear
  // streak (a short guide after 2 in a row) and whether the first name was used (at most once). Sent: id and streak.
  const talkMemo = useRef<{ last: string | null; unclear: number; named: boolean }>({ last: null, unclear: 0, named: false });
  const [lastRequest, setLastRequest] = useState<{ question?: string; action?: DalilAction; shown: string } | null>(null);
  const [failed, setFailed] = useState(false);
  const [bubble, setBubble] = useState(false);
  const [hop, setHop] = useState(0);
  const [floating, setFloating] = useState(false);
  const [announce, setAnnounce] = useState("");
  const [steps, setSteps] = useState<Step[]>([]);
  const [stepLang, setStepLang] = useState<"en" | "ar">("en");
  const [atBottom, setAtBottom] = useState(true);
  const [notice, setNotice] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const launcherDesk = useRef<HTMLButtonElement>(null);
  const launcherMob = useRef<HTMLButtonElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLElement>(null);
  const fromBottom = useRef(0);
  const follow = useRef(false);
  const lastHop = useRef(0);
  const lastActive = useRef(0);
  const moodTimers = useRef<number[]>([]);
  const nextId = useRef(1);
  const panelId = useId();
  const hydrated = useSyncExternalStore(noop, () => true, () => false);
  const tier = useSyncExternalStore(onResize, tierNow, () => "desktop" as Tier);
  const headerSlot = useSyncExternalStore(noop, () => document.getElementById("dalil-slot"), () => null);
  const noteSlot = useSyncExternalStore(noop, () => document.getElementById("dalil-note"), () => null);
  const [launcherGazeRef, launcherGaze] = useGaze(!open && tier !== "mobile");
  const [headerGazeRef, headerGaze] = useGaze(open && tier !== "mobile");

  // The chips follow the page until the user changes one on this page.
  const ctx = edited && edited.key === urlKey ? edited.ctx : urlCtx;
  const setCtx = (patch: Partial<DalilContext>) => setEdited({ key: urlKey, ctx: { ...ctx, ...patch } });
  const isFull = full || tier === "mobile";
  const lastMsg = messages[messages.length - 1];
  // Dalil's interface (header, chips, side column, bars) follows the app language; replies follow the message.
  const uiLang = appLang;
  const t = UI[uiLang];
  const unavailable = !busy && lastMsg?.role === "dalil" && (lastMsg.answer.status === "unavailable" || lastMsg.answer.status === "limited");
  const shown: MascotState = busy ? "thinking" : sleepy ? "sleepy" : typing ? "listening" : mood;

  const setMoodSequence = useCallback((seq: [MascotState, number][]) => {
    moodTimers.current.forEach((x) => window.clearTimeout(x));
    moodTimers.current = [];
    let at = 0;
    seq.forEach(([m, ms], i) => {
      if (i === 0) setMood(m);
      else moodTimers.current.push(window.setTimeout(() => setMood(m), at));
      at += ms;
    });
  }, []);
  useEffect(() => () => moodTimers.current.forEach((x) => window.clearTimeout(x)), []);

  const wake = useCallback(() => {
    lastActive.current = Date.now();
    setSleepy(false);
  }, []);

  // Remember the width; the launcher floats for 3 s after the page loads; first visit: one hop and a small note.
  useEffect(() => {
    const saved = Number(readStore("localStorage", WIDTH_KEY));
    // Restoring a saved width from the browser after hydration.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (saved >= MIN_W && saved <= MAX_W) setWidth(saved);
    lastActive.current = Date.now();
  }, []);
  useEffect(() => {
    if (touring) return;
    const t0 = window.setTimeout(() => {
      setFloating(true);
      if (!readStore("sessionStorage", "dalil:hopped")) {
        writeStore("sessionStorage", "dalil:hopped", "1");
        lastHop.current = Date.now();
        setHop((h) => h + 1);
      }
      if (!readStore("localStorage", SEEN_BUBBLE)) setBubble(true);
    }, 600);
    const t1 = window.setTimeout(() => setFloating(false), 3600);
    return () => {
      window.clearTimeout(t0);
      window.clearTimeout(t1);
    };
  }, [touring]);

  // Sleepy after 2 minutes without activity; wakes on hover or typing.
  useEffect(() => {
    const id = window.setInterval(() => {
      if (!busy && Date.now() - lastActive.current > SLEEP_MS) setSleepy(true);
    }, 10_000);
    return () => window.clearInterval(id);
  }, [busy]);

  const hopOnHover = () => {
    wake();
    if (Date.now() - lastHop.current < 3000) return;
    lastHop.current = Date.now();
    setHop((h) => h + 1);
  };
  const dismissBubble = () => {
    setBubble(false);
    writeStore("localStorage", SEEN_BUBBLE, "1");
  };

  const openPanel = () => {
    setOpen(true);
    wake();
    if (bubble) dismissBubble();
    if (!readStore("sessionStorage", GREETED)) {
      writeStore("sessionStorage", GREETED, "1");
      setMoodSequence([["greeting", 1700], ["idle", 0]]);
    }
    window.setTimeout(() => field.current?.focus(), 30);
  };
  const close = useCallback(() => {
    setOpen(false);
    setFull(false);
    abort.current?.abort();
    window.setTimeout(() => [launcherDesk.current, launcherMob.current].find((el) => el && el.getClientRects().length > 0)?.focus(), 30);
  }, []);

  // Esc: a chip's menu first (it handles its own), then full screen, then the panel.
  useEffect(() => {
    if (!open || minimized) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || document.querySelector("[data-dalil-popover]")) return;
      e.preventDefault();
      if (notice) setNotice(false);
      else if (full && tier !== "mobile") setFull(false);
      else close();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, minimized, full, tier, notice, close]);

  // ── evidence links ──
  const here = () => window.location.pathname + window.location.search + window.location.hash;
  const restore = useCallback((how: "bar" | "back") => {
    const saved = back.current;
    back.current = null;
    setMinimized(false);
    setShrunk(false);
    setEvidenceNote(null);
    if (saved) {
      fromBottom.current = saved.fromBottom;
      setFull(saved.full);
      // Put the conversation back where it was, now and again once the 300 ms resize has settled (text reflows
      // while the width changes).
      const put = () => {
        const el = log.current;
        if (el) el.scrollTop = el.scrollHeight - el.clientHeight - saved.fromBottom;
      };
      window.requestAnimationFrame(put);
      window.setTimeout(put, 340);
    }
    window.setTimeout(() => field.current?.focus({ preventScroll: how === "back" }), 30);
  }, []);
  const openEvidence = (href: string) => {
    if (opening) return;   // repeated clicks are ignored while the page opens
    back.current = { url: here(), full, fromBottom: fromBottom.current };
    setEvidenceNote(null);
    if (tier === "desktop") {
      if (full) {
        setFull(false);
        setShrunk(true);
      }
    } else {
      setMinimized(true);
    }
    const target = new URL(href, window.location.origin);
    setOpening(href);
    if (target.pathname + target.search === window.location.pathname + window.location.search) {
      window.history.replaceState(window.history.state, "", href);
      void highlight(target).then((found) => { setOpening(null); if (!found) setEvidenceNote("missing"); });
    } else {
      router.push(href, { scroll: false });
    }
  };
  // The new page is there: find the exact evidence, scroll to it, highlight it softly for 2 s and move focus to it.
  useEffect(() => {
    if (!opening) return;
    const target = new URL(opening, window.location.origin);
    if (pathname !== target.pathname) return;
    let live = true;
    void highlight(target).then((found) => {
      if (!live) return;
      setOpening(null);
      if (!found) setEvidenceNote("missing");
    });
    return () => {
      live = false;
    };
  }, [opening, pathname, params]);
  // A page that never opens (network error): stop waiting and say so.
  useEffect(() => {
    if (!opening) return;
    const id = window.setTimeout(() => {
      setOpening(null);
      setEvidenceNote("failed");
    }, 20_000);
    return () => window.clearTimeout(id);
  }, [opening]);
  // Browser Back (or the phone's back gesture) to the page the evidence was opened from restores Dalil.
  useEffect(() => {
    const onPop = () => {
      if (back.current && here() === back.current.url) restore("back");
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, [restore]);
  useEffect(() => {
    if (!evidenceNote) return;
    const id = window.setTimeout(() => setEvidenceNote(null), 6000);
    return () => window.clearTimeout(id);
  }, [evidenceNote]);
  useEffect(() => {
    const root = document.documentElement;
    if (open && minimized) root.setAttribute("data-dalil-min", "");
    else root.removeAttribute("data-dalil-min");
    return () => root.removeAttribute("data-dalil-min");
  }, [open, minimized]);

  // Desktop side panel: push the page by the panel's width. The page needs room to stay readable: first the sidebar
  // collapses, and if the page would still be narrower than PAGE_MIN, the panel covers it instead of pushing.
  const [layoutTick, setLayoutTick] = useState(0);
  useEffect(() => {
    const bump = () => setLayoutTick((n) => n + 1);
    window.addEventListener("resize", bump);
    return () => window.removeEventListener("resize", bump);
  }, []);
  useEffect(() => {
    const root = document.documentElement;
    const clear = () => {
      root.style.removeProperty("--dalil-push");
      root.removeAttribute("data-dalil-push");
      if (root.hasAttribute("data-dalil-squeeze")) {
        root.removeAttribute("data-dalil-squeeze");
        window.dispatchEvent(new Event("dalil:layout"));
      }
    };
    if (!(open && !isFull && tier === "desktop")) {
      clear();
      return;
    }
    const room = root.clientWidth - width - MAIN_GUTTERS;
    if (room - SIDEBAR_COLLAPSED < PAGE_MIN) {
      clear();   // too narrow even with the sidebar collapsed: the panel covers the page
      return;
    }
    root.style.setProperty("--dalil-push", `${width}px`);
    root.setAttribute("data-dalil-push", "");
    const squeeze = room - SIDEBAR_OPEN < PAGE_MIN;
    if (squeeze !== root.hasAttribute("data-dalil-squeeze")) {
      if (squeeze) root.setAttribute("data-dalil-squeeze", "");
      else root.removeAttribute("data-dalil-squeeze");
      window.dispatchEvent(new Event("dalil:layout"));
    }
    return clear;
  }, [open, isFull, tier, width, layoutTick]);

  // When the side panel covers the page instead of pushing it (tablets, or a wide panel that leaves the page too
  // little room), the page behind is dimmed, so it reads as behind the panel and not as a broken layout.
  useEffect(() => {
    const root = document.documentElement;
    const cover = open && !isFull && !minimized && !root.hasAttribute("data-dalil-push");
    if (cover) root.setAttribute("data-dalil-cover", "");
    else root.removeAttribute("data-dalil-cover");
    return () => root.removeAttribute("data-dalil-cover");
  }, [open, isFull, minimized, tier, width, layoutTick]);

  // Full screen and phones: the page behind does not scroll (one scroll area: the messages).
  useEffect(() => {
    if (!open || !isFull || minimized) return;
    const root = document.documentElement;
    const before = root.style.overflow;
    root.style.overflow = "hidden";
    return () => {
      root.style.overflow = before;
    };
  }, [open, isFull, minimized]);

  // Phones: keep the input above the on-screen keyboard.
  useEffect(() => {
    if (!open || tier !== "mobile" || !window.visualViewport) return;
    const vv = window.visualViewport;
    const fit = () => {
      if (panel.current) panel.current.style.height = `${vv.height}px`;
    };
    fit();
    vv.addEventListener("resize", fit);
    return () => vv.removeEventListener("resize", fit);
  }, [open, tier]);

  // Keep the scroll position (distance from the latest message) when the size changes.
  useLayoutEffect(() => {
    const el = log.current;
    if (el) el.scrollTop = el.scrollHeight - el.clientHeight - fromBottom.current;
  }, [isFull, tier, width]);

  // After a question, follow the conversation until the answer arrives, then show the answer from its start (a long
  // answer is read from the top). Scrolling up by hand stops following until the next question.
  useEffect(() => {
    const el = log.current;
    if (!el || !follow.current) return;
    const behavior: ScrollBehavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
    if (lastMsg?.role === "dalil" && !busy) {
      follow.current = false;
      const article = el.querySelector<HTMLElement>("ol > li:last-child article");
      if (article) {
        const top = article.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop - 12;
        el.scrollTo({ top: Math.min(top, el.scrollHeight - el.clientHeight), behavior });
        return;
      }
    }
    el.scrollTo({ top: el.scrollHeight, behavior });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only when the conversation grows
  }, [messages.length, busy, steps.length]);

  const onScroll = () => {
    const el = log.current;
    if (!el) return;
    fromBottom.current = el.scrollHeight - el.clientHeight - el.scrollTop;
    setAtBottom(fromBottom.current < 48);
  };
  const jump = () => log.current?.scrollTo({ top: log.current.scrollHeight, behavior: "smooth" });

  // Grow the input to 5 lines.
  useLayoutEffect(() => {
    const el = field.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 132)}px`;
  }, [input, open, isFull]);

  const startResize = (e: React.PointerEvent) => {
    e.preventDefault();
    const startX = e.clientX;
    const startW = width;
    document.documentElement.setAttribute("data-dalil-resizing", "");
    let w = startW;
    const move = (ev: PointerEvent) => {
      w = Math.max(MIN_W, Math.min(MAX_W, startW + (startX - ev.clientX) * (document.documentElement.dir === "rtl" ? -1 : 1)));
      setWidth(w);
    };
    const up = () => {
      document.documentElement.removeAttribute("data-dalil-resizing");
      writeStore("localStorage", WIDTH_KEY, String(w));
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
  const resizeBy = (d: number) => {
    const w = Math.max(MIN_W, Math.min(MAX_W, width + d));
    setWidth(w);
    writeStore("localStorage", WIDTH_KEY, String(w));
  };

  const send = async (req: { question?: string; action?: DalilAction; shown: string }) => {
    if (busy) return;
    wake();
    setTyping(false);
    follow.current = true;
    const id = nextId.current++;
    setMessages((m) => [...m, { id, role: "user", text: req.shown, at: Date.now() }]);
    setLastRequest(req);
    setFailed(false);
    setBusy(true);
    setSteps([]);
    setStepLang(ARABIC.test(req.shown) ? "ar" : "en");
    setAnnounce(ARABIC.test(req.shown) ? "دليل يبحث عن الإجابة." : "Dalil is looking up the answer.");
    const controller = new AbortController();
    abort.current = controller;
    const startedAt = Date.now();
    let reply: DalilReply | null = null;
    try {
      const res = await fetch("/api/dalil", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ question: req.question, action: req.action, context: ctx, previous, conversation: { last: talkMemo.current.last, unclear: talkMemo.current.unclear }, stream: true }),
        signal: controller.signal,
      });
      if (res.status === 401) {
        reply = { answer: { ...UNAVAILABLE, language: appLang, text: UI[appLang].sessionEnded, mascot: "idle" }, query: null };
      } else if ((res.headers.get("content-type") ?? "").includes("ndjson") && res.body) {
        reply = (await readStream(res.body, (st) => setSteps((x) => [...x, st]))) ?? { answer: UNAVAILABLE, query: null };
      } else {
        const body = (await res.json()) as Partial<DalilReply>;
        reply = body.answer ? (body as DalilReply) : { answer: UNAVAILABLE, query: null };
      }
    } catch (e) {
      if ((e as Error).name === "AbortError") {
        setMessages((m) => m.filter((x) => x.id !== id));
        if (req.question) setInput(req.question); // stopped by the user: the question was taken back, so return it
        setBusy(false);
        setMood("idle");
        setAnnounce(UI[appLang].stopped);
        return;
      }
      reply = { answer: UNAVAILABLE, query: null };
    } finally {
      abort.current = null;
    }
    let raw = reply.answer;
    const lost = raw.status === "unavailable" || raw.status === "limited";
    const unclear = raw.status === "clarify" && (raw.talk?.id ?? "").startsWith("unclear");
    talkMemo.current.last = raw.talk?.id ?? null;
    talkMemo.current.unclear = unclear ? talkMemo.current.unclear + 1 : 0;
    // The first name is filled in here, at most once per conversation; it never leaves the browser.
    const first = firstName(user.name);
    if (raw.talk?.named && first && !talkMemo.current.named) {
      raw = { ...raw, text: raw.talk.named.replace("{name}", first) };
      talkMemo.current.named = true;
    }
    // Small talk is instant; a short typing pause (400-600 ms) keeps it from feeling abrupt.
    if (raw.status === "smalltalk") {
      const wait = 400 + Math.random() * 200 - (Date.now() - startedAt);
      if (wait > 0) await new Promise((r) => window.setTimeout(r, wait));
    }
    // A refusal, not-found or question back never repeats the previous message's buttons.
    const before = [...messages].reverse().find((x) => x.role === "dalil");
    const answer = raw.status === "answer" ? raw : { ...raw, buttons: freshButtons(raw.buttons, before?.role === "dalil" ? before.answer.buttons : null, ctx, raw.language) };
    setMessages((m) => [...m, { id: nextId.current++, role: "dalil", answer, at: Date.now() }]);
    if (reply.query) setPrevious(reply.query);
    setBusy(false);
    setFailed(lost);
    if (lost) setMoodSequence([["unavailable", 0]]);
    else if (answer.status === "answer") setMoodSequence([["explaining", 900], ["happy", 1700], ["idle", 0]]);
    else if (answer.status === "refused") setMoodSequence([["refusing", 1100], ["idle", 0]]);
    else if (answer.status === "smalltalk") setMoodSequence(answer.mascot === "greeting" ? [["greeting", 1400], ["idle", 0]] : answer.mascot === "happy" ? [["happy", 1400], ["idle", 0]] : [["idle", 0]]);
    else if (unclear) setMoodSequence([["confused", 0]]); // confused only when Dalil could not read the message
    else setMoodSequence([["idle", 0]]);
    setAnnounce(`${answer.language === "ar" ? "دليل" : "Dalil"}: ${answer.text}`);
  };

  const submit = () => {
    const q = input.trim();
    if (!q || busy) return;
    setInput("");
    void send({ question: q, shown: q });
  };
  const retry = () => {
    if (!lastRequest) return;
    setMessages((m) => m.slice(0, -2));
    void send(lastRequest);
  };

  const newChat = () => {
    abort.current?.abort();
    setMessages([]);
    setPrevious(null);
    talkMemo.current = { last: null, unclear: 0, named: false };
    setFailed(false);
    setMood("idle");
    setAnnounce(UI[appLang].newConversation);
    field.current?.focus();
  };

  if (!hydrated || touring) return null;

  const model = modelOf(ctx);
  const day = dayOf(ctx, calendar);
  const cards = welcomeCards(ctx, !ctx.date ? tops[model] ?? null : null, uiLang);
  const showSide = isFull && tier === "desktop";
  const column = isFull ? "mx-auto w-full max-w-[820px]" : "w-full";

  return (
    <>
      <p className="sr-only" aria-live="polite" role="status">{announce}</p>

      {/* Large screens: bottom-right inside the right gutter (main and footer keep it empty). Hidden while open. */}
      {!open && (
        <div data-dalil-launcher className="fixed end-4 bottom-5 z-40 hidden w-16 flex-col items-center gap-2 lg:flex">
          {bubble && (
            <div role="note" data-dalil-bubble className="dalil-rise w-[4.75rem] rounded-xl border border-border bg-surface-1 p-1.5 text-center text-[12px] leading-4 text-foreground shadow-lg">
              <p className="px-0.5 pt-0.5">{t.hi}</p>
              <button type="button" onClick={dismissBubble} className="mt-1 inline-flex min-h-11 w-full items-center justify-center rounded-md text-[12px] font-medium text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none">
                {t.gotIt}
              </button>
            </div>
          )}
          <span className="group relative">
            <button
              ref={(el) => {
                launcherDesk.current = el;
                launcherGazeRef.current = el;
              }}
              type="button"
              onClick={openPanel}
              onMouseEnter={hopOnHover}
              onFocus={hopOnHover}
              aria-label={t.open}
              aria-haspopup="dialog"
              aria-controls={panelId}
              className={cn("dalil-launcher flex size-16 items-center justify-center rounded-full border border-border bg-surface-1 shadow-lg transition-colors hover:bg-surface-2 focus-visible:ring-4 focus-visible:ring-ring/60 focus-visible:outline-none", floating && "dalil-launcher-float")}
            >
              <DalilMascot state={sleepy ? "sleepy" : "idle"} size={34} hop={hop} gaze={launcherGaze} />
            </button>
            <span role="tooltip" className="pointer-events-none absolute end-0 bottom-full mb-2 hidden rounded-md bg-foreground px-2 py-1 text-[12px] whitespace-nowrap text-background group-hover:block group-focus-within:block">
              {t.open}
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
          aria-label={t.open}
          aria-haspopup="dialog"
          aria-controls={panelId}
          title={t.open}
          data-dalil-launcher
          className="dalil-launcher inline-flex size-11 items-center justify-center rounded-full border border-border bg-surface-1 transition-colors hover:bg-surface-2 focus-visible:ring-4 focus-visible:ring-ring/60 focus-visible:outline-none"
        >
          <DalilMascot state="idle" size={28} hop={hop} />
        </button>,
        headerSlot,
      )}

      {/* Phones and tablets: the first-visit note sits in the page flow and pushes content down. */}
      {noteSlot && bubble && !open && createPortal(
        <div role="note" data-dalil-bubble className="mb-4 flex items-center gap-2 rounded-xl border border-border bg-surface-1 py-1 ps-3 pe-1 text-dense text-foreground">
          <p className="min-w-0 flex-1">{t.hi}</p>
          <button type="button" onClick={openPanel} className="inline-flex min-h-11 items-center rounded-md px-3 font-medium text-link hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none">
            {t.ask}
          </button>
          <button type="button" onClick={dismissBubble} aria-label={t.dismiss} className="inline-flex size-11 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none">
            <X className="size-4" aria-hidden />
          </button>
        </div>,
        noteSlot,
      )}

      {/* Phones and tablets, while evidence is open: a small bar back to the conversation (nothing is lost). */}
      {open && minimized && (
        <div data-dalil-back className="dalil-rise fixed inset-x-0 bottom-[max(0.75rem,env(safe-area-inset-bottom))] z-50 flex justify-center px-3 pointer-events-none">
          <div dir={uiLang === "ar" ? "rtl" : "ltr"} lang={uiLang} className={cn("pointer-events-auto flex max-w-full items-center gap-2 rounded-full border border-border bg-surface-1 py-1 ps-1 pe-1.5 shadow-lg", uiLang === "ar" && "font-arabic")}>
            <button type="button" onClick={() => restore("bar")} className="inline-flex min-h-11 items-center gap-2 rounded-full ps-1 pe-3 text-dense font-medium text-foreground hover:bg-surface-2 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none">
              <DalilMascot state={busy ? "thinking" : "idle"} size={28} />
              {t.backToChat}
            </button>
            {(opening || evidenceNote) && (
              <span role="status" className="max-w-[14rem] truncate pe-2 text-caption text-muted-foreground">
                {opening ? t.opening : evidenceNote === "missing" ? t.evidenceMissing : t.evidenceFailed}
              </span>
            )}
          </div>
        </div>
      )}

      {open && (
        <section
          ref={panel}
          id={panelId}
          role="dialog"
          aria-modal={isFull ? "true" : "false"}
          aria-labelledby={`${panelId}-title`}
          data-dalil-panel
          data-size={isFull ? "full" : "side"}
          data-minimized={minimized || undefined}
          inert={minimized}
          onPointerMove={wake}
          onKeyDown={wake}
          className={cn(
            "dalil-panel dalil-panel-enter fixed z-50 flex flex-col overflow-hidden bg-background",
            isFull && tier === "mobile" ? "inset-0" : isFull ? "inset-y-0 end-0" : "inset-y-0 end-0 border-s border-border shadow-2xl xl:shadow-none",
            minimized && "dalil-min",
          )}
          // Full screen is the full width (not inset-0), so shrinking to the side panel animates the width.
          style={isFull ? (tier === "mobile" ? undefined : { width: "100vw", height: "100dvh" }) : { width: `min(${width}px, 100vw)`, height: "100dvh" }}
        >
          {!isFull && (
            <div
              role="separator"
              aria-orientation="vertical"
              aria-label={t.resize}
              aria-valuemin={MIN_W}
              aria-valuemax={MAX_W}
              aria-valuenow={width}
              tabIndex={0}
              onPointerDown={startResize}
              onKeyDown={(e) => {
                // The handle is on the page side: towards the page grows the panel (left in English, right in Arabic).
                const grow = document.documentElement.dir === "rtl" ? "ArrowRight" : "ArrowLeft";
                const shrink = grow === "ArrowLeft" ? "ArrowRight" : "ArrowLeft";
                if (e.key === grow) { e.preventDefault(); resizeBy(20); }
                if (e.key === shrink) { e.preventDefault(); resizeBy(-20); }
              }}
              className="group absolute inset-y-0 start-0 z-10 w-2 cursor-col-resize focus-visible:outline-none"
            >
              <span className="absolute inset-y-0 start-0 w-0.5 bg-transparent transition-colors group-hover:bg-primary/50 group-focus-visible:bg-primary" />
            </div>
          )}

          {/* Header: mascot, name, Beta, status; new chat, full screen, close. */}
          <header className="flex items-center gap-2.5 border-b border-border bg-surface-1 px-3 py-2">
            <span className="relative flex size-10 items-center justify-center" ref={(el) => { headerGazeRef.current = el; }}>
              <span aria-hidden className="absolute inset-0 rounded-full bg-[radial-gradient(closest-side,color-mix(in_oklab,var(--glow-from)_55%,transparent),transparent)] blur-md" />
              <DalilMascot state={shown} size={30} gaze={headerGaze} className="relative" />
            </span>
            <div className="min-w-0">
              <h2 id={`${panelId}-title`} className="flex items-center gap-2 text-[15px] leading-5 font-semibold text-foreground">
                Dalil <span aria-hidden className="text-muted-foreground">|</span> <span lang="ar" className="font-arabic">دليل</span>
                <span className="rounded-full bg-surface-3 px-2 py-0.5 text-[11px] font-medium text-accent-ink">Beta</span>
              </h2>
              <p className={cn("flex items-center gap-1.5 text-[12px] text-muted-foreground", uiLang === "ar" && "font-arabic")} data-dalil-status>
                <span aria-hidden className={cn("size-2 rounded-full", busy ? "animate-pulse bg-primary motion-reduce:animate-none" : unavailable ? "bg-warn" : "bg-pos")} />
                {busy ? t.working : unavailable ? t.unavailable : t.ready}
              </p>
            </div>
            <span className="ms-auto flex items-center">
              <IconButton label={t.newChat} onClick={newChat} disabled={!messages.length && !busy}><SquarePen className="size-4" aria-hidden /></IconButton>
              {tier !== "mobile" && (
                <IconButton label={full ? t.exitFull : t.full} onClick={() => setFull((f) => !f)} pressed={full}>
                  {full ? <Minimize2 className="size-4" aria-hidden /> : <Maximize2 className="size-4" aria-hidden />}
                </IconButton>
              )}
              <IconButton label={t.close} onClick={close}><X className="size-5" aria-hidden /></IconButton>
            </span>
          </header>

          {/* Wide screens, after evidence shrank full screen to the side panel: the way back, and what happened. */}
          {!minimized && (shrunk || opening || evidenceNote) && !isFull && (
            <div dir={uiLang === "ar" ? "rtl" : "ltr"} lang={uiLang} className={cn("flex flex-wrap items-center gap-2 border-b border-border bg-surface-2/60 px-3 py-1.5 text-caption", uiLang === "ar" && "font-arabic")}>
              {(opening || evidenceNote) && (
                <span role="status" className="min-w-0 flex-1 text-muted-foreground">
                  {opening ? t.opening : evidenceNote === "missing" ? t.evidenceMissing : t.evidenceFailed}
                </span>
              )}
              {shrunk && (
                <button type="button" onClick={() => restore("bar")} className="ms-auto inline-flex min-h-8 items-center rounded-md px-2 font-medium text-link hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none">
                  {t.backToFull}
                </button>
              )}
            </div>
          )}

          <div className="border-b border-border bg-surface-1/60 px-3 py-2">
            <div className={column}>
              <ContextChips ctx={ctx} calendar={calendar} companies={companies} onChange={setCtx} />
            </div>
          </div>

          <div className="flex min-h-0 flex-1">
            <div className="relative flex min-w-0 flex-1 flex-col">
              <div ref={log} data-dalil-log onScroll={onScroll} onWheel={(e) => { if (e.deltaY < 0) follow.current = false; }} onTouchMove={() => { follow.current = false; }} role="log" aria-label="Conversation with Dalil" aria-live="off" className="dalil-log min-h-0 flex-1 overflow-y-auto overscroll-contain">
                <div className={cn(column, "px-4 pt-4 pb-6")}>
                  {messages.length === 0 && !busy && (
                    <Welcome lang={uiLang} cards={cards} mood={shown} wide={isFull} onPick={(c) => void send({ action: c.action, shown: c.text })} />
                  )}
                  <ol className="grid gap-5">
                    {messages.map((m, i) => {
                      const prev = messages[i - 1];
                      return (
                        <li key={m.id}>
                          {m.role === "user" ? (
                            <UserMessage text={m.text} at={m.at} user={user} />
                          ) : (
                            <DalilMessage
                              onEvidence={openEvidence}
                              opening={opening}
                              answer={m.answer}
                              full={isFull}
                              at={m.at}
                              first={prev?.role !== "dalil"}
                              latest={!busy && i === messages.length - 1}
                              mood={shown}
                              disabled={busy}
                              chosen={m.chosen}
                              onAction={(a, label) => {
                                if (busy) return;
                                // The picked option stays visible (inactive, marked) once the conversation moves on.
                                setMessages((all) => all.map((x) => (x.id === m.id && x.role === "dalil" ? { ...x, chosen: label } : x)));
                                void send({ action: a, shown: label });
                              }}
                              onRetry={failed && i === messages.length - 1 ? retry : undefined}
                            />
                          )}
                        </li>
                      );
                    })}
                    {busy && <li><TypingBubble steps={steps} lang={stepLang} /></li>}
                  </ol>
                </div>
              </div>

              {!atBottom && messages.length > 0 && (
                <button type="button" onClick={jump} className="dalil-rise absolute bottom-[7.5rem] left-1/2 z-10 inline-flex min-h-9 -translate-x-1/2 items-center gap-1.5 rounded-full border border-border bg-surface-1 px-3 text-[12.5px] font-medium text-foreground shadow-lg hover:bg-surface-2 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none">
                  <ArrowDown className="size-3.5" aria-hidden /> {t.jump}
                </button>
              )}

              {/* Input: grows to 5 lines; Send becomes Stop while working. */}
              <div className="border-t border-border bg-background px-3 pt-2.5 pb-[max(0.625rem,env(safe-area-inset-bottom))]">
                <div className={column}>
                  <form
                    className="flex items-end gap-2 rounded-[20px] border border-input bg-surface-1 p-1.5 ps-3.5 shadow-sm transition-colors focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/30"
                    onSubmit={(e) => {
                      e.preventDefault();
                      submit();
                    }}
                  >
                    <label htmlFor={`${panelId}-q`} className="sr-only">{t.askLabel}</label>
                    <textarea
                      id={`${panelId}-q`}
                      ref={field}
                      value={input}
                      dir="auto"
                      rows={1}
                      maxLength={300}
                      placeholder={t.placeholder}
                      onChange={(e) => {
                        setInput(e.target.value);
                        setTyping(e.target.value.trim().length > 0);
                        wake();
                      }}
                      onBlur={() => setTyping(false)}
                      onFocus={() => setTyping(input.trim().length > 0)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                          e.preventDefault();
                          submit();
                        }
                      }}
                      className={cn("max-h-[132px] min-h-9 flex-1 resize-none self-center bg-transparent py-1.5 text-dense leading-[22px] text-foreground placeholder:text-muted-foreground focus-visible:outline-none", uiLang === "ar" && "placeholder:font-arabic")}
                    />
                    {busy ? (
                      <button type="button" onClick={() => abort.current?.abort()} aria-label={t.stop} title={t.stop} className="inline-flex size-10 shrink-0 items-center justify-center rounded-full border border-border bg-surface-2 text-foreground hover:bg-surface-3 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none pointer-coarse:size-11">
                        <Square className="size-3.5 fill-current" aria-hidden />
                      </button>
                    ) : (
                      <button type="submit" aria-label={t.send} title={t.send} disabled={!input.trim()} className="inline-flex size-10 shrink-0 items-center justify-center rounded-full bg-primary-hover text-primary-foreground transition-colors hover:bg-primary-pressed focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none disabled:opacity-40 pointer-coarse:size-11">
                        <SendHorizontal className="size-4 rtl:-scale-x-100" aria-hidden />
                      </button>
                    )}
                  </form>
                  <div className="relative mt-1.5 flex items-center justify-center gap-1 text-[11.5px] text-muted-foreground">
                    <span className={cn(uiLang === "ar" && "font-arabic")}>{t.footnote}</span>
                    <button type="button" onClick={() => setNotice((n) => !n)} aria-expanded={notice} aria-label={t.notice} title={t.notice} className="inline-flex size-7 items-center justify-center rounded-full hover:bg-muted hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none pointer-coarse:size-11">
                      <Info className="size-3.5" aria-hidden />
                    </button>
                    {notice && (
                      <div role="note" className="dalil-rise absolute bottom-full left-1/2 z-20 mb-2 w-[min(26rem,calc(100vw-2rem))] -translate-x-1/2 rounded-2xl border border-border bg-popover p-3.5 text-start text-[12.5px] leading-5 text-text-2 shadow-xl">
                        <p>{NOTICE.en}</p>
                        <p lang="ar" dir="rtl" className="font-arabic mt-2 border-t border-border pt-2">{NOTICE.ar}</p>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </div>

            {/* Full screen on wide screens: suggested questions and the current context. */}
            {showSide && (
              <aside className="hidden w-[300px] shrink-0 flex-col gap-5 overflow-hidden border-s border-border bg-surface-1/60 p-4 xl:flex" aria-label={t.context}>
                <section>
                  <h3 className="text-[12px] font-semibold tracking-wide text-muted-foreground uppercase">{t.askingAbout}</h3>
                  <dl className="mt-2 grid gap-2 text-[13px]">
                    <div className="flex justify-between gap-2"><dt className="text-muted-foreground">{t.model}</dt><dd className="text-end font-medium text-foreground">{MODELS[model].letter} · {MODELS[model].label}</dd></div>
                    <div className="flex justify-between gap-2"><dt className="text-muted-foreground">{t.day}</dt><dd className="num font-medium text-foreground">{day ? dayLabel(day) : t.latest}</dd></div>
                    <div className="flex justify-between gap-2"><dt className="text-muted-foreground">{t.company}</dt><dd className="font-medium text-foreground">{ctx.company ?? t.allCompanies}</dd></div>
                  </dl>
                  <p className="mt-2 text-[11.5px] text-muted-foreground">{t.changeHint}</p>
                </section>
                <section className="min-h-0">
                  <h3 className="text-[12px] font-semibold tracking-wide text-muted-foreground uppercase">{t.suggested}</h3>
                  <ul className="mt-2 grid gap-1.5">
                    {suggestionsFor(ctx, uiLang).map((s) => (
                      <li key={s.text}>
                        <button type="button" disabled={busy} dir={s.lang === "ar" ? "rtl" : "ltr"} lang={s.lang} onClick={() => void send({ action: s.action, shown: s.text })} className={cn("min-h-11 w-full rounded-xl border border-border bg-surface-1 px-3 py-2 text-start text-[13px] text-foreground transition-colors hover:border-primary/40 hover:bg-surface-2 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none disabled:opacity-50", s.lang === "ar" && "font-arabic")}>
                          {s.text}
                        </button>
                      </li>
                    ))}
                  </ul>
                </section>
              </aside>
            )}
          </div>
        </section>
      )}
    </>
  );
}

function IconButton({ label, onClick, disabled, pressed, children }: { label: string; onClick: () => void; disabled?: boolean; pressed?: boolean; children: React.ReactNode }) {
  return (
    <span className="group relative">
      <button type="button" onClick={onClick} disabled={disabled} aria-label={label} aria-pressed={pressed} className="inline-flex size-10 items-center justify-center rounded-xl text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none disabled:opacity-40 pointer-coarse:size-11">
        {children}
      </button>
      <span role="tooltip" className="pointer-events-none absolute top-full end-0 z-30 mt-1 hidden rounded-md bg-foreground px-2 py-1 text-[12px] whitespace-nowrap text-background group-hover:block group-has-focus-visible:block">
        {label}
      </span>
    </span>
  );
}
