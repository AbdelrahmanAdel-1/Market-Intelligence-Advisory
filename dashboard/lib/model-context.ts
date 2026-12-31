/**
 * The shared model / date / company context every model-based page resolves the same way.
 *
 * - model: from ?model= (model A when none is chosen).
 * - date: from ?date=, snapped to the selected model's nearest prediction day. When it had to move,
 *   `moved` says from where, so the page can tell the user.
 * - company: from ?company= (or the older ?ticker=).
 */
import "server-only";
import { getModels, type ModelCatalogue, type ModelEntry, type PeriodKey } from "@/lib/data";
import { nearestDate, one } from "@/lib/context";
import { modelFromParam, type ModelKey } from "@/lib/models";

export type SearchParams = Record<string, string | string[] | undefined>;

export type ModelContext = {
  model: ModelKey;
  catalogue: ModelCatalogue;
  entry: ModelEntry;
  date: string;
  /** Set when the asked-for date is not a prediction day of this model. */
  moved: { from: string; to: string } | null;
  period: PeriodKey | null;
  company: string | null;
};

export type ContextResult = ({ ok: true } & ModelContext) | { ok: false; problem: "api" | "database" | "empty" };

export function periodOf(date: string, entry: ModelEntry): PeriodKey | null {
  return entry.periods.find((p) => p.first <= date && date <= p.last)?.key ?? null;
}

/** Resolve the context against the model catalogue. `dates` narrows the valid days (for example, shared dates). */
export async function resolveContext(params: SearchParams, opts: { model?: ModelKey; dates?: (entry: ModelEntry, c: ModelCatalogue) => string[] } = {}): Promise<ContextResult> {
  const result = await getModels();
  if (!result.ok) return { ok: false, problem: result.problem };
  const catalogue = result.data;
  const model = opts.model ?? modelFromParam(params.model ?? (one(params.view) === "sample" ? "sentiment" : params.view));
  const entry = catalogue.models.find((m) => m.key === model) ?? catalogue.models[0];
  const valid = opts.dates ? opts.dates(entry, catalogue) : entry.dates;
  const wanted = one(params.date);
  const { date, moved } = nearestDate(wanted, valid);
  const company = (one(params.company) ?? one(params.ticker) ?? null)?.toUpperCase() ?? null;
  return {
    ok: true,
    model: entry.key,
    catalogue,
    entry,
    date,
    moved: moved && wanted ? { from: wanted, to: date } : null,
    period: periodOf(date, entry),
    company,
  };
}
