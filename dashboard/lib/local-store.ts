"use client";

/**
 * Per-viewer storage for watchlists and alerts (design-spec §3.10: "stored per viewer in
 * localStorage, and say so"). Every read and write is guarded: storage can be missing or
 * blocked, and the UI must still render (falling back to the seeded defaults).
 */
import { useCallback, useSyncExternalStore } from "react";
import { bi } from "@/lib/bi";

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

/** JSON value in localStorage. The snapshot is the raw string, so React compares it cheaply.
 * `valid` checks the parsed shape: a value edited by hand, or left by an older version, falls back instead of breaking the page. */
function useStoredJson<T>(key: string, fallback: T, valid: (v: unknown) => v is T): [T, (next: T) => void] {
  const raw = useSyncExternalStore(
    subscribe,
    () => (memory.has(key) ? memory.get(key)! : readRaw(key)),
    () => null,
  );
  let value = fallback;
  if (raw) {
    try {
      const parsed: unknown = JSON.parse(raw);
      value = valid(parsed) ? parsed : fallback;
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

/** Starting lists, all from the 15 POC companies. `.v2`: earlier lists held companies outside the POC. */
const WATCH_KEY = "mia.watchlists.v2";
const SEED: Watchlist[] = [
  { id: "core", name: "Core holdings", tickers: ["COMI", "ETEL", "SWDY", "ABUK", "EAST"] },
  { id: "property", name: "Real estate", tickers: ["MASR", "PHDC"] },
  { id: "finance", name: "Banks and finance", tickers: ["COMI", "HRHO"] },
];

const SEED_AR: Record<string, string> = { core: "الحيازات الأساسية", property: "العقارات", finance: "البنوك والتمويل" };
/** A starting list keeps its Arabic name until its owner renames it; a name they chose shows as they wrote it. */
export const listName = (l: Watchlist) => {
  const seed = SEED.find((s) => s.id === l.id);
  return seed && seed.name === l.name && SEED_AR[l.id] ? bi(l.name, SEED_AR[l.id]) : l.name;
};

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
export const isWatchlists = (v: unknown): v is Watchlist[] =>
  Array.isArray(v) && v.every((l) => isRecord(l) && typeof l.id === "string" && typeof l.name === "string"
    && Array.isArray(l.tickers) && l.tickers.every((t) => typeof t === "string"));
const isId = (v: unknown): v is string | null => v === null || typeof v === "string";

export function useWatchlists(): { lists: Watchlist[]; setLists: (next: Watchlist[]) => void } {
  const [lists, setLists] = useStoredJson<Watchlist[]>(WATCH_KEY, SEED, isWatchlists);
  return { lists, setLists };
}

/** The list open on the watchlists page, kept so a refresh reopens it. */
export function useSelectedWatchlist(): [string | null, (id: string | null) => void] {
  return useStoredJson<string | null>("mia.watchlists.selected", null, isId);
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
export type AlertKind = "high-risk" | "rank-move" | "negative-news" | "new-article";

export interface AlertRule {
  id: string;
  kind: AlertKind;
  /** rank-move: places (1–14); negative-news: net tone at or below −threshold (0.05–1); others: unused. */
  threshold: number;
  /** "all" = the 15 POC companies, otherwise a watchlist id. */
  scope: string;
  enabled: boolean;
}

const ALERT_KEY = "mia.alerts.v2";
const ALERT_SEED: AlertRule[] = [
  { id: "seed-high", kind: "high-risk", threshold: 0, scope: "all", enabled: true },
  { id: "seed-news", kind: "negative-news", threshold: 0.5, scope: "core", enabled: true },
];

const KINDS: readonly string[] = ["high-risk", "rank-move", "negative-news", "new-article"];
export const isAlerts = (v: unknown): v is AlertRule[] =>
  Array.isArray(v) && v.every((r) => isRecord(r) && typeof r.id === "string" && KINDS.includes(r.kind as string)
    && typeof r.threshold === "number" && Number.isFinite(r.threshold) && typeof r.scope === "string"
    && typeof r.enabled === "boolean");

export function useAlerts(): [AlertRule[], (next: AlertRule[]) => void] {
  return useStoredJson<AlertRule[]>(ALERT_KEY, ALERT_SEED, isAlerts);
}

export const newId = () => Math.random().toString(36).slice(2, 10);

// ── avatars ─────────────────────────────────────────────────────────────────
export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? parts.at(-1)![0] : "")).toUpperCase() || "?";
}
