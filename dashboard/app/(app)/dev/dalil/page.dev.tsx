"use client";

/**
 * Development-only preview of Dalil's mascot expressions. The file ends in .dev.tsx, which next.config.ts treats as a
 * page only in development (`next dev`), so this route does not exist in the production build.
 */
import { useState } from "react";
import { DalilMascot, MASCOT_STATES, type MascotState } from "@/components/dalil/mascot";
import { cn } from "@/lib/utils";

const ABOUT: Record<MascotState, string> = {
  idle: "Blinks about every 5 seconds.",
  greeting: "Waves one hand and hops once (first open in a session).",
  listening: "Eyes look toward the input while the user types.",
  thinking: "Eyes move; the head bars rise and fall like a live chart.",
  explaining: "The pulse line moves while the answer appears.",
  happy: "Happy eyes, a small hop and a few sparkles when an answer is ready.",
  confused: "Tilted head and one raised eye when clarification is needed.",
  refusing: "One gentle head shake, still friendly.",
  sleepy: "Eyes half closed after 2 minutes without activity.",
  unavailable: "Flat pulse line, no movement.",
};

export default function MascotPreview() {
  const [state, setState] = useState<MascotState>("idle");
  const [replay, setReplay] = useState(0);
  const [hop, setHop] = useState(0);
  return (
    <div className="mx-auto max-w-5xl">
      <p className="text-[12px] font-semibold tracking-wide text-muted-foreground uppercase">Development only</p>
      <h1 className="mt-1 text-[24px] font-semibold text-foreground">Dalil mascot expressions</h1>
      <p className="mt-1 text-dense text-text-2">Click an expression to play it. This page is not part of the production app.</p>
      <div className="mt-6 grid gap-6 md:grid-cols-[320px_1fr]">
        <div className="flex flex-col items-center rounded-2xl border border-border bg-surface-1 p-6">
          <div className="flex h-56 items-center justify-center">
            <DalilMascot key={`${state}-${replay}`} state={state} size={160} hop={hop} />
          </div>
          <p className="mt-2 text-[15px] font-semibold text-foreground">{state}</p>
          <p className="mt-1 text-center text-[13px] text-muted-foreground">{ABOUT[state]}</p>
          <div className="mt-4 flex gap-2">
            <button type="button" onClick={() => setReplay((r) => r + 1)} className="min-h-11 rounded-xl border border-border px-3 text-[13px] font-medium hover:bg-surface-2">Replay</button>
            <button type="button" onClick={() => setHop((h) => h + 1)} className="min-h-11 rounded-xl border border-border px-3 text-[13px] font-medium hover:bg-surface-2">Launcher hop</button>
          </div>
        </div>
        <ul className="grid content-start grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {MASCOT_STATES.map((s) => (
            <li key={s}>
              <button
                type="button"
                aria-pressed={s === state}
                onClick={() => { setState(s); setReplay((r) => r + 1); }}
                className={cn("flex w-full flex-col items-center gap-2 rounded-2xl border p-3 transition-colors hover:bg-surface-2 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none", s === state ? "border-primary bg-surface-3" : "border-border bg-surface-1")}
              >
                <DalilMascot state={s} size={56} />
                <span className="text-[13px] font-medium text-foreground">{s}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
