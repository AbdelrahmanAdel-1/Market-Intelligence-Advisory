"use client";

/**
 * Dalil's mascot, from the given SVG. CSS animation only.
 *
 * - idle: eyes and pulse line, a blink every 5 s.
 * - thinking: eyes look left and right, the bars move like an equalizer.
 * - happy: happy eyes and one hop, then back to idle after 2 s.
 * - error: flat line, narrow eyes, tilted 5 degrees, no movement.
 * `hop` asks for one hop (the launcher passes a new number on first visit and on hover or focus). It never loops.
 * Animations pause in hidden tabs, and with prefers-reduced-motion nothing moves.
 */
import { useEffect, useId, useState, useSyncExternalStore } from "react";
import { cn } from "@/lib/utils";
import styles from "./mascot.module.css";

export type MascotState = "idle" | "thinking" | "happy" | "error";

const HAPPY_MS = 2000;

const subscribe = (cb: () => void) => {
  document.addEventListener("visibilitychange", cb);
  return () => document.removeEventListener("visibilitychange", cb);
};

export function DalilMascot({ state, size = 40, hop = 0, className }: { state: MascotState; size?: number; hop?: number; className?: string }) {
  const id = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const gradient = `dalil-grad-${id}`;
  // Each time the parent switches to "happy" starts a new epoch: one hop, then idle again after 2 s.
  const [prev, setPrev] = useState(state);
  const [epoch, setEpoch] = useState(0);
  const [doneEpoch, setDoneEpoch] = useState(0);
  if (state !== prev) {
    setPrev(state);
    if (state === "happy") setEpoch((e) => e + 1);
  }
  useEffect(() => {
    if (state !== "happy" || epoch === 0) return;
    const t = window.setTimeout(() => setDoneEpoch(epoch), HAPPY_MS);
    return () => window.clearTimeout(t);
  }, [state, epoch]);
  const paused = useSyncExternalStore(subscribe, () => document.hidden, () => false);

  const shown: MascotState = state === "happy" ? (doneEpoch === epoch && epoch > 0 ? "idle" : "happy") : state;
  // A new key remounts the figure, which plays the hop once. Nothing loops.
  const hopKey = `h${hop}-e${epoch}`;
  const hops = hop > 0 || epoch > 0;

  return (
    <span
      className={cn(styles.root, className)}
      style={{ width: size, height: size * (132 / 120) }}
      data-state={shown}
      data-hop={hops ? "true" : "false"}
      data-paused={paused ? "true" : "false"}
      aria-hidden="true"
    >
      <svg key={hopKey} viewBox="0 0 120 132" aria-hidden="true" focusable="false">
        <defs>
          <linearGradient id={gradient} x1="0" y1="0" x2="1" y2="1">
            <stop stopColor="#7280FF" />
            <stop offset=".5" stopColor="#5E6BFF" />
            <stop offset="1" stopColor="#7A3FE0" />
          </linearGradient>
        </defs>
        <ellipse className={styles.shadow} cx="60" cy="122" rx="30" ry="5" fill="#5E6BFF" opacity=".22" />
        <g className={styles.hopper}>
        <g className={styles.bot}>
          <rect className={cn(styles.bar, styles.b1)} x="45" y="18" width="8" height="14" rx="3" fill="#8E97FF" />
          <rect className={cn(styles.bar, styles.b2)} x="56" y="11" width="8" height="21" rx="3" fill="#7280FF" />
          <rect className={cn(styles.bar, styles.b3)} x="67" y="3" width="8" height="29" rx="3" fill="#5E6BFF" />
          <rect x="6" y="62" width="16" height="25" rx="8" fill="#5E6BFF" />
          <rect x="98" y="62" width="16" height="25" rx="8" fill="#7A3FE0" />
          <rect x="15" y="28" width="90" height="86" rx="32" fill={`url(#${gradient})`} />
          <rect x="25" y="39" width="70" height="43" rx="20" fill="#17172B" />
          <g className={styles.eyes} fill="none" stroke="#fff" strokeWidth="5" strokeLinecap="round">
            <rect className={styles.eye} x="41" y="52" width="9" height="17" rx="4.5" fill="#fff" stroke="none" />
            <rect className={styles.eye} x="70" y="52" width="9" height="17" rx="4.5" fill="#fff" stroke="none" />
            <path className={styles.happy} d="M38 64q7-10 14 0" />
            <path className={styles.happy} d="M68 64q7-10 14 0" />
          </g>
          <g fill="none" stroke="#fff" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round">
            <path className={styles.pulse} d="M38 97h11l5-7 8 13 5-6h15" />
            <path className={styles.flat} d="M44 97h32" />
          </g>
        </g>
        </g>
      </svg>
    </span>
  );
}
