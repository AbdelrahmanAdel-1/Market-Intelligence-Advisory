/**
 * EGX calendar: sessions run Sunday–Thursday (no holiday calendar available, so only
 * weekends are skipped — same rule as scripts/prepare_data.py).
 *
 * Rebalances: first session of each month, Aug 2021 – Jul 2024 (36 dates).
 * Walk-forward split: first 12 = training, last 24 = out-of-sample test in 4 folds of 6.
 */
import type { PeriodId, Rebalance } from "../../schemas";

/** Prices start a year before the news so 12-month momentum exists at the first rebalance. */
export const PRICE_START = "2020-08-02";
export const PRICE_END = "2024-07-31";
export const FIRST_REBALANCE_MONTH = "2021-08";
export const TRAIN_REBALANCES = 12;
export const FOLD_SIZE = 6;

const DAY = 86_400_000;
const toDate = (iso: string) => new Date(`${iso}T00:00:00Z`);
const toIso = (d: Date) => d.toISOString().slice(0, 10);

/** JS getUTCDay(): Sun=0 … Sat=6. EGX trades Sun–Thu. */
export const isTradingDay = (d: Date) => d.getUTCDay() <= 4;

export function buildSessions(from = PRICE_START, to = PRICE_END): string[] {
  const out: string[] = [];
  for (let t = toDate(from).getTime(); t <= toDate(to).getTime(); t += DAY) {
    const d = new Date(t);
    if (isTradingDay(d)) out.push(toIso(d));
  }
  return out;
}

export function buildRebalances(sessions: string[]): Rebalance[] {
  const firstByMonth = new Map<string, string>();
  for (const s of sessions) {
    const m = s.slice(0, 7);
    if (m >= FIRST_REBALANCE_MONTH && !firstByMonth.has(m)) firstByMonth.set(m, s);
  }
  return [...firstByMonth.values()].map((date, index) => {
    const isTrain = index < TRAIN_REBALANCES;
    return {
      date,
      index,
      split: isTrain ? "train" : "test",
      fold: isTrain ? 0 : 1 + Math.floor((index - TRAIN_REBALANCES) / FOLD_SIZE),
    };
  });
}

export function rebalancesInPeriod(all: Rebalance[], period: PeriodId): Rebalance[] {
  switch (period) {
    case "train":
      return all.filter((r) => r.split === "train");
    case "test":
      return all.filter((r) => r.split === "test");
    default:
      return all.filter((r) => r.fold === Number(period.slice(4)));
  }
}

export const PERIOD_LABELS: Record<PeriodId, string> = {
  test: "All test folds",
  fold1: "Fold 1",
  fold2: "Fold 2",
  fold3: "Fold 3",
  fold4: "Fold 4",
  train: "Training",
};

/** Index of the last session on or before `iso` (binary search). */
export function sessionIndexOnOrBefore(sessions: string[], iso: string): number {
  let lo = 0;
  let hi = sessions.length - 1;
  let ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (sessions[mid] <= iso) {
      ans = mid;
      lo = mid + 1;
    } else hi = mid - 1;
  }
  return ans;
}
