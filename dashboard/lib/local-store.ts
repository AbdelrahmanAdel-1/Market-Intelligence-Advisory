"use client";

/**
 * Per-viewer storage for watchlists and alerts (design-spec §3.10: "stored per viewer in
 * localStorage, and say so"). Every read and write is guarded: storage can be missing or
 * blocked, and the UI must still render (falling back to the seeded defaults).
 */
import { useCallback, useSyncExternalStore } from "react";
import { useWorkspace } from "@/components/shell/top-bar-menus";

const listeners = new Set<() => void>();
const subscribe = (cb: () => void) => {
  listeners.add(cb);
  const onStorage = (e: StorageEvent) => e.key?.startsWith("mia.") && cb();
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(cb);
    window.removeEventListener("storage", onStorage);
  };
};

function readRaw(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeRaw(key: string, value: string | null) {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    /* storage blocked: the change lives until reload */
    memory.set(key, value);
  }
  listeners.forEach((l) => l());
}

/** Fallback when localStorage throws (private mode, blocked site data). */
const memory = new Map<string, string | null>();

/** JSON value in localStorage. The snapshot is the raw string, so React compares it cheaply. */
function useStoredJson<T>(key: string, fallback: T): [T, (next: T) => void] {
  const raw = useSyncExternalStore(
    subscribe,
    () => (memory.has(key) ? memory.get(key)! : readRaw(key)),
    () => null,
  );
  let value = fallback;
  if (raw) {
    try {
      value = JSON.parse(raw) as T;
    } catch {
      value = fallback;
    }
  }
  const set = useCallback((next: T) => writeRaw(key, JSON.stringify(next)), [key]);
  return [value, set];
}

// ── watchlists ──────────────────────────────────────────────────────────────
export interface Watchlist {
  id: string;
  name: string;
  tickers: string[];
}

/** Seeded lists per demo workspace; tickers not in the company list are dropped at render. */
const SEED: Record<string, Watchlist[]> = {
  "nile-am": [
    { id: "core", name: "Core holdings", tickers: ["COMI", "ETEL", "SWDY", "EFIH", "ABUK", "ESRS"] },
    { id: "banks", name: "Banks", tickers: ["COMI", "ADIB", "CIEB", "FAIT", "EXPA"] },
  ],
  "delta-br": [
    { id: "property", name: "Real estate coverage", tickers: ["ORHD", "PHDC", "HELI", "MASR", "OCDI", "EMFD"] },
    { id: "fintech", name: "Fintech", tickers: ["FWRY", "EFIH", "CICH"] },
  ],
  finlab: [{ id: "most-covered", name: "Most covered in the news", tickers: ["COMI", "ETEL", "FWRY", "EFIH", "SWDY", "ORHD", "ESRS", "ABUK"] }],
};

export function useWatchlists(): { workspace: string; lists: Watchlist[]; setLists: (next: Watchlist[]) => void } {
  const [workspace] = useWorkspace();
  const [lists, setLists] = useStoredJson<Watchlist[]>(`mia.watchlists.${workspace}`, SEED[workspace] ?? []);
  return { workspace, lists, setLists };
}

/** Toggle a ticker in one list; returns true when it was added. */
export function toggleTicker(lists: Watchlist[], listId: string, ticker: string): [Watchlist[], boolean] {
  let added = false;
  const next = lists.map((l) => {
    if (l.id !== listId) return l;
    const has = l.tickers.includes(ticker);
    added = !has;
    return { ...l, tickers: has ? l.tickers.filter((t) => t !== ticker) : [...l.tickers, ticker] };
  });
  return [next, added];
}

// ── alerts ──────────────────────────────────────────────────────────────────
export type AlertKind = "rank-move" | "negative-shock" | "new-pass";

export interface AlertRule {
  id: string;
  kind: AlertKind;
  /** rank-move: places (≥ 1); negative-shock: shock below −threshold; new-pass: unused. */
  threshold: number;
  /** "all" = every EGX100 member at the rebalance, otherwise a watchlist id. */
  scope: string;
  channels: { inApp: boolean; email: boolean };
  enabled: boolean;
}

const ALERT_SEED: AlertRule[] = [
  { id: "seed-rank", kind: "rank-move", threshold: 30, scope: "all", channels: { inApp: true, email: false }, enabled: true },
  { id: "seed-shock", kind: "negative-shock", threshold: 0.8, scope: "all", channels: { inApp: true, email: true }, enabled: true },
];

export function useAlerts(): [AlertRule[], (next: AlertRule[]) => void] {
  const [workspace] = useWorkspace();
  return useStoredJson<AlertRule[]>(`mia.alerts.${workspace}`, ALERT_SEED);
}

/** Remove every watchlist and alert rule this browser stored (all workspaces). */
export function clearLocalData() {
  try {
    const keys: string[] = [];
    for (let i = 0; i < window.localStorage.length; i++) {
      const k = window.localStorage.key(i);
      if (k && (k.startsWith("mia.watchlists.") || k.startsWith("mia.alerts."))) keys.push(k);
    }
    keys.forEach((k) => window.localStorage.removeItem(k));
  } catch {
    /* nothing stored */
  }
  memory.clear();
  listeners.forEach((l) => l());
}

export const newId = () => Math.random().toString(36).slice(2, 10);
