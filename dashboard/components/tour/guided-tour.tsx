"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, X } from "lucide-react";
import { date as fmtDate } from "@/lib/format";
import { DEMO_DATE, TOUR, tourHref, tourStep } from "@/lib/tour";
import { cn } from "@/lib/utils";
import { useLocale, useTranslations } from "next-intl";

type Box = { top: number; left: number; width: number; height: number };

/**
 * The guided demo overlay: shown on any page while ?tour=N is in the URL (so a refresh keeps the step).
 * It highlights the step's block on the real page and explains it in one or two sentences.
 * Keys: → next, ← back, Esc exit (not while typing or inside a slider, grid or menu).
 */
export function GuidedTour() {
  const params = useSearchParams();
  const pathname = usePathname();
  const router = useRouter();
  const t = useTranslations("tour");
  const locale = useLocale();
  const n = tourStep(params?.get("tour") ?? null);
  const step = n ? TOUR[n - 1] : null;
  const onPage = !!step && step.path === pathname;
  const [box, setBox] = useState<Box | null>(null);
  const [missing, setMissing] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);

  const exit = useCallback(() => {
    const q = new URLSearchParams(params?.toString());
    q.delete("tour");
    const qs = q.toString();
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  }, [params, pathname, router]);
  const go = useCallback((to: number) => router.push(tourHref(to), { scroll: false }), [router]);

  // The step's URL is opened by Next / Back; if the page differs (a link was followed), open the step's page.
  useEffect(() => {
    if (step && !onPage) router.replace(tourHref(n!), { scroll: false });
  }, [step, onPage, n, router]);

  // Find the block (it may still be streaming in), bring it into view, and follow it on scroll and resize.
  useEffect(() => {
    if (!step || !onPage) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let el: Element | null = null;
    let tries = 0;
    const measure = () => {
      if (!el) return;
      const r = el.getBoundingClientRect();
      setBox({ top: r.top - 6, left: r.left - 6, width: r.width + 12, height: r.height + 12 });
    };
    const ro = new ResizeObserver(measure);
    // Where the window should be: a tall block starts under the sticky header, a short one is centred.
    const wanted = () => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      const tall = r.height > window.innerHeight * 0.6;
      return Math.max(0, window.scrollY + r.top - (tall ? 76 : (window.innerHeight - r.height) / 2));
    };
    // Blocks above may still be streaming in and push the target down, so keep it aligned for a moment,
    // unless the user scrolls first.
    let settle = 0;
    let userMoved = false;
    const stop = () => {
      userMoved = true;
    };
    window.addEventListener("wheel", stop, { passive: true, once: true });
    window.addEventListener("touchmove", stop, { passive: true, once: true });
    const find = window.setInterval(() => {
      el = document.querySelector(step.target);
      tries++;
      if (el) {
        window.clearInterval(find);
        setMissing(false);
        window.scrollTo({ top: wanted() ?? 0, behavior: reduce ? "auto" : "smooth" });
        ro.observe(el);
        measure();
        heading.current?.focus({ preventScroll: true });
        let rounds = 0;
        settle = window.setInterval(() => {
          rounds++;
          const top = wanted();
          if (userMoved || rounds > 12 || top == null) return window.clearInterval(settle);
          if (Math.abs(top - window.scrollY) > 40) window.scrollTo({ top, behavior: "auto" });
        }, 250);
      } else if (tries > 100) {
        window.clearInterval(find);
        setMissing(true);
        setBox(null);
      }
    }, 150);
    window.addEventListener("scroll", measure, { passive: true });
    window.addEventListener("resize", measure);
    return () => {
      window.clearInterval(find);
      window.clearInterval(settle);
      window.removeEventListener("wheel", stop);
      window.removeEventListener("touchmove", stop);
      ro.disconnect();
      window.removeEventListener("scroll", measure);
      window.removeEventListener("resize", measure);
      setBox(null);
    };
  }, [step, onPage]);

  useEffect(() => {
    if (!n) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey) return;
      const t = e.target as HTMLElement | null;
      if (t?.closest("input, textarea, select, [contenteditable=true], [role=slider], [role=grid], [role=menu], [role=listbox], [role=tablist], [cmdk-root]")) return;
      if (document.querySelector("[role=dialog][data-state=open]")) return;
      // In Arabic (right to left) the arrow keys follow the reading direction too.
      const rtl = document.documentElement.dir === "rtl";
      const forward = rtl ? "ArrowLeft" : "ArrowRight";
      const backward = rtl ? "ArrowRight" : "ArrowLeft";
      if (e.key === forward && n < TOUR.length) go(n + 1);
      else if (e.key === backward && n > 1) go(n - 1);
      else if (e.key === "Escape") exit();
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [n, go, exit]);

  if (!step || !n) return null;
  const last = n === TOUR.length;
  const rtl = locale === "ar";
  const title = (i: number) => t(`steps.${i}.title` as "steps.1.title");
  return (
    <>
      {box && (
        <div
          aria-hidden
          className="pointer-events-none fixed z-40 rounded-xl ring-2 ring-primary motion-safe:transition-all motion-safe:duration-300"
          style={{ top: box.top, left: box.left, width: box.width, height: box.height, boxShadow: "0 0 0 9999px rgb(8 8 14 / 0.45)" }}
        />
      )}
      <div
        role="dialog"
        aria-modal="false"
        aria-labelledby="tour-title"
        aria-describedby="tour-text"
        data-tour-card
        className="fixed inset-x-3 bottom-3 z-50 rounded-xl border border-border bg-surface-1 p-4 shadow-xl sm:inset-x-auto sm:end-5 sm:bottom-5 sm:w-[24rem]"
      >
        <div className="flex items-start justify-between gap-3">
          <p className="text-caption text-muted-foreground">
            {t("header", { n, total: TOUR.length, date: fmtDate(DEMO_DATE) })}
          </p>
          <button type="button" onClick={exit} className="-m-1 grid size-7 place-items-center rounded-md text-muted-foreground hover:bg-surface-3 hover:text-foreground" aria-label={t("exit")}>
            <X className="size-4" aria-hidden />
          </button>
        </div>
        <h2 id="tour-title" ref={heading} tabIndex={-1} className="mt-1 text-lead font-semibold text-foreground outline-none">{title(n)}</h2>
        <p id="tour-text" className="mt-1 text-dense text-text-2">
          {t(`steps.${n}.text` as "steps.1.text")}
          {missing && <span className="mt-1 block text-muted-foreground">{t("missing")}</span>}
        </p>
        <div className="mt-3 flex items-center justify-between gap-3">
          <ol className="flex gap-1.5" aria-label={t("progress")}>
            {TOUR.map((s, i) => (
              <li key={s.title} aria-current={i + 1 === n ? "step" : undefined} className={cn("h-1.5 w-5 rounded-full", i + 1 <= n ? "bg-primary" : "bg-surface-3")}>
                <span className="sr-only">{t("stepSr", { n: i + 1, title: title(i + 1) }) + (i + 1 === n ? t("current") : "")}</span>
              </li>
            ))}
          </ol>
          <div className="flex gap-2">
            <button type="button" disabled={n === 1} onClick={() => go(n - 1)} className="inline-flex h-8 items-center gap-1 rounded-md border border-border px-2.5 text-[13px] font-medium text-foreground hover:border-border-strong disabled:cursor-not-allowed disabled:text-muted-foreground" aria-label={t("backLabel", { key: t(rtl ? "rightArrow" : "leftArrow") })}>
              <ArrowLeft className="size-3.5" aria-hidden />{t("back")}
            </button>
            {last ? (
              <button type="button" onClick={exit} className="inline-flex h-8 items-center gap-1 rounded-md bg-primary-hover px-3 text-[13px] font-medium text-primary-foreground hover:bg-primary-pressed">
                {t("finish")}
              </button>
            ) : (
              <button type="button" onClick={() => go(n + 1)} className="inline-flex h-8 items-center gap-1 rounded-md bg-primary-hover px-3 text-[13px] font-medium text-primary-foreground hover:bg-primary-pressed" aria-label={t("nextLabel", { key: t(rtl ? "leftArrow" : "rightArrow") })}>
                {t("next")}<ArrowRight className="size-3.5" aria-hidden />
              </button>
            )}
          </div>
        </div>
      </div>
    </>
  );
}
