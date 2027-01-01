import { expect, type Page } from "@playwright/test";

export const MODELS = [
  { param: "a", letter: "A", label: "Price" },
  { param: "b", letter: "B", label: "Price + sentiment" },
  { param: "c", letter: "C", label: "Price + news analysis" },
  { param: "d", letter: "D", label: "News only" },
] as const;

/** A day in the unseen test period on which all four models have a prediction (the demo date). */
export const SHARED_DATE = "2022-05-26";

/** Collect uncaught page errors; call the returned function at the end to assert there were none. */
export function watchErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  return () => expect(errors, "uncaught page errors").toEqual([]);
}

/** Load a page and wait for the streamed content to settle. */
export async function open(page: Page, path: string) {
  const res = await page.goto(path, { waitUntil: "networkidle" });
  expect(res?.status(), `status of ${path}`).toBeLessThan(400);
}

/** The page must not show an outage message (API or database down, nothing loaded). */
export async function expectNoOutage(page: Page) {
  await expect(page.getByText(/is not running|is not reachable|is loaded yet/)).toHaveCount(0);
}

/** The context bar names the selected model, e.g. "Model C: 141 prediction days". */
export async function expectModel(page: Page, letter: string) {
  await expect(page.getByText(new RegExp(`Model ${letter}: \\d+ prediction days`)).first()).toBeVisible();
}
