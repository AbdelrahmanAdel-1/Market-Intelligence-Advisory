"use client";

import { useEffect, useRef } from "react";

/**
 * After a day is picked in a chart or the table view (URL hash #ranked-list), bring the ranked
 * list into view if it is off-screen. The polite live region tells screen-reader users the list
 * changed. Nothing moves on the first render, or when a new round resets the day.
 */
export function DayChangeNotice({ day, label, targetId }: { day: string; label: string; targetId: string }) {
  const shown = useRef(day);
  useEffect(() => {
    if (shown.current === day) return;
    shown.current = day;
    const target = document.getElementById(targetId);
    if (!target || window.location.hash !== `#${targetId}`) return;
    const top = target.getBoundingClientRect().top;
    // The shell's sticky header (52px) and footer (48px) cover the viewport edges.
    if (top < 52 || top > window.innerHeight - 48 - 96) {
      const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      target.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
    }
  }, [day, targetId]);
  return (
    <p className="sr-only" aria-live="polite">
      Showing the ranked list for {label}.
    </p>
  );
}
