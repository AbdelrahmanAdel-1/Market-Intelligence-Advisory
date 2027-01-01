/**
 * The guided demo: six steps over the real pages, all on one fixed prediction day.
 *
 * DEMO_DATE was chosen for complete data, never for performance. Among the 141 days all four models share,
 * it is in the unseen test period, every model has a prediction and a known outcome ("what happened next")
 * for all 15 companies, and each model has a prediction 5 days earlier (so "Why did the rank change?" works
 * for every model). Of those 42 days, 26 May 2022 is the earliest on which all 15 companies had at least one
 * article in the five sessions up to the day. How well any model did on it played no part.
 */
export const DEMO_DATE = "2022-05-26";

/**
 * The company shown in "Why did the rank change?": the one whose place in model A moved most between
 * 19 and 26 May 2022 (the default comparison, 5 prediction days apart), ties broken alphabetically.
 * ABUK moved from 10 to 8. A display choice so the step has a change to explain; not about performance.
 */
export const DEMO_COMPANY = "ABUK";

export type TourStep = {
  /** Page and query the step opens (the tour adds ?tour=N and the date). */
  path: string;
  query?: Record<string, string>;
  /** CSS selector of the block to highlight. */
  target: string;
  title: string;
  text: string;
};

export const TOUR: TourStep[] = [
  {
    path: "/risk-ranking",
    target: "#risk-day",
    title: "The volatility ranking",
    text: "On each prediction day a model ranks the 15 companies by how much their price is expected to move over the next 20 sessions. Place 1 means the largest expected moves, up or down; it is not a buy or sell signal.",
  },
  {
    path: "/risk-ranking",
    target: "[data-tour=replay]",
    title: "Replay the ranking",
    text: "Play any of the four models day by day and watch companies change places. \"What happened next\" sets each prediction beside the actual rank 20 sessions later.",
  },
  {
    path: "/explainability",
    query: { company: DEMO_COMPANY },
    target: "#change",
    title: "Why did the rank change?",
    text: "The models are linear, so a score change splits exactly into changed inputs, new weights after a refit, and the other companies' moves. The summary is written by fixed rules, not by an AI model.",
  },
  {
    path: "/",
    target: "[data-tour=compare]",
    title: "Compare the four models",
    text: "Models A to D, the naive baseline and random ordering, all scored on the same 42 unseen days.",
  },
  {
    path: "/",
    target: "[data-tour=news]",
    title: "Does news help?",
    text: "Each bar is the difference from model A with its range. The verdict: no evidence of improvement in this test period.",
  },
  {
    path: "/model-comparison",
    target: "#limits",
    title: "Limits and next steps",
    text: "One market, one year, 15 companies and 42 unseen days: enough to demonstrate the method, not to prove a result. This block says what would make it firmer.",
  },
];

/**
 * The URL of step `n` (1-based). No #hash: the tour scrolls to the block itself, and a hash on a revisited
 * address came back doubled ("#change#change") from the router cache.
 */
export function tourHref(n: number): string {
  const step = TOUR[n - 1];
  const q = new URLSearchParams({ ...(step.query ?? {}), date: DEMO_DATE, tour: String(n) });
  return `${step.path}?${q}`;
}

/** Step number from ?tour=, or null when the tour is not running. */
export function tourStep(raw: string | null): number | null {
  const n = Number(raw);
  return Number.isInteger(n) && n >= 1 && n <= TOUR.length ? n : null;
}
