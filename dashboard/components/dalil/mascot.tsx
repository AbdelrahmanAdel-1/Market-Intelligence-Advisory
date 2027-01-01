"use client";

/**
 * Dalil's mascot: the same character, colours and chart-bar antenna. SVG + CSS only; animations move only
 * transform and opacity, with 200 ms transitions between expressions.
 *
 * Expressions (data-state):
 * - idle: a blink about every 5 s            - greeting: waves one hand and hops once
 * - listening: eyes look toward the input     - thinking: eyes move, the bars rise and fall like a live chart
 * - explaining: the pulse line moves           - happy: happy eyes, a small hop and a few sparkles
 * - confused: tilted head, one raised eye      - refusing: one gentle head shake
 * - sleepy: eyes half closed                   - unavailable: flat pulse line, no movement
 *
 * `still` stops every loop (older avatars in the conversation). `gaze` moves the pupils (max 3 units), for
 * eyes that follow the mouse. `hop` asks for one hop. Hidden tabs pause; prefers-reduced-motion shows each state
 * without movement. Never mirrored in Arabic.
 */
import { useId, useSyncExternalStore } from "react";
import { cn } from "@/lib/utils";

export type MascotState =
  | "idle" | "greeting" | "listening" | "thinking" | "explaining" | "happy" | "confused" | "refusing" | "sleepy" | "unavailable";

export const MASCOT_STATES: MascotState[] = ["idle", "greeting", "listening", "thinking", "explaining", "happy", "confused", "refusing", "sleepy", "unavailable"];

const subscribe = (cb: () => void) => {
  document.addEventListener("visibilitychange", cb);
  return () => document.removeEventListener("visibilitychange", cb);
};

/** The pulse line, drawn twice side by side so it can scroll (transform only) inside its clip. */
const PULSE = "M0 97h11l5-7 8 13 5-6h17";

export function DalilMascot({
  state,
  size = 40,
  hop = 0,
  still = false,
  gaze,
  className,
}: {
  state: MascotState;
  size?: number;
  hop?: number;
  still?: boolean;
  gaze?: { x: number; y: number } | null;
  className?: string;
}) {
  const id = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const gradient = `dalil-grad-${id}`;
  const clip = `dalil-clip-${id}`;
  const paused = useSyncExternalStore(subscribe, () => document.hidden, () => false);
  const gx = Math.max(-3, Math.min(3, gaze?.x ?? 0));
  const gy = Math.max(-3, Math.min(3, gaze?.y ?? 0));

  return (
    <span
      className={cn("dalil-m-root", className)}
      style={{ width: size, height: size * (132 / 120), ["--gx" as string]: `${gx}px`, ["--gy" as string]: `${gy}px` }}
      data-state={state}
      data-still={still ? "true" : "false"}
      data-paused={paused ? "true" : "false"}
      aria-hidden="true"
    >
      {/* A new `hop` remounts the figure to play one hop. One-off expressions (wave, shake, sparkles) play when
          data-state changes, because their CSS animation starts then; the element stays, so transitions stay smooth. */}
      <svg key={hop} viewBox="0 0 120 132" aria-hidden="true" focusable="false" data-hop={hop > 0 ? "true" : "false"}>
        <defs>
          <linearGradient id={gradient} x1="0" y1="0" x2="1" y2="1">
            <stop stopColor="#7280FF" />
            <stop offset=".5" stopColor="#5E6BFF" />
            <stop offset="1" stopColor="#7A3FE0" />
          </linearGradient>
          <clipPath id={clip}>
            <rect x="36" y="84" width="48" height="24" />
          </clipPath>
        </defs>
        <ellipse className="dalil-m-shadow" cx="60" cy="122" rx="30" ry="5" fill="#5E6BFF" opacity=".22" />
        <g className="dalil-m-hopper">
          <g className="dalil-m-bot">
            <g className="dalil-m-bars">
              <rect className="dalil-m-bar dalil-m-b1" x="45" y="18" width="8" height="14" rx="3" fill="#8E97FF" />
              <rect className="dalil-m-bar dalil-m-b2" x="56" y="11" width="8" height="21" rx="3" fill="#7280FF" />
              <rect className="dalil-m-bar dalil-m-b3" x="67" y="3" width="8" height="29" rx="3" fill="#5E6BFF" />
            </g>
            <rect className="dalil-m-hand dalil-m-hand-l" x="6" y="62" width="16" height="25" rx="8" fill="#5E6BFF" />
            <rect className="dalil-m-hand dalil-m-hand-r" x="98" y="62" width="16" height="25" rx="8" fill="#7A3FE0" />
            <rect x="15" y="28" width="90" height="86" rx="32" fill={`url(#${gradient})`} />
            <rect x="25" y="39" width="70" height="43" rx="20" fill="#17172B" />
            <g className="dalil-m-gaze">
              <g className="dalil-m-eyes">
                <rect className="dalil-m-eye dalil-m-eye-l" x="41" y="52" width="9" height="17" rx="4.5" fill="#fff" />
                <rect className="dalil-m-eye dalil-m-eye-r" x="70" y="52" width="9" height="17" rx="4.5" fill="#fff" />
                <g fill="none" stroke="#fff" strokeWidth="5" strokeLinecap="round">
                  <path className="dalil-m-happy" d="M38 64q7-10 14 0" />
                  <path className="dalil-m-happy" d="M68 64q7-10 14 0" />
                </g>
              </g>
            </g>
            <g fill="none" stroke="#fff" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round">
              <g clipPath={`url(#${clip})`}>
                <g className="dalil-m-pulse">
                  <path d={PULSE} transform="translate(38 0)" />
                  <path d={PULSE} transform="translate(84 0)" />
                </g>
              </g>
              <path className="dalil-m-flat" d="M44 97h32" />
            </g>
            <g className="dalil-m-sparkles" fill="#B07CFF">
              <path className="dalil-m-spark dalil-m-s1" d="M8 30l2 5 5 2-5 2-2 5-2-5-5-2 5-2z" />
              <path className="dalil-m-spark dalil-m-s2" d="M108 18l1.6 4 4 1.6-4 1.6-1.6 4-1.6-4-4-1.6 4-1.6z" />
              <path className="dalil-m-spark dalil-m-s3" d="M104 44l1.2 3 3 1.2-3 1.2-1.2 3-1.2-3-3-1.2 3-1.2z" />
            </g>
          </g>
        </g>
      </svg>
    </span>
  );
}
