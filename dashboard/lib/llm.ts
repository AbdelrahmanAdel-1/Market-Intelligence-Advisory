import type { Provenance } from "@/lib/data/schemas";

/**
 * Wording for the LLM event block, driven by the data's own provenance, so the pages stay honest whichever file
 * the batch loaded: the real JAIS output (approved articles only) or the illustrative one.
 */
export function llmIsReal(events: Provenance): boolean {
  return events.kind === "real";
}

/** A short tag for numbers that come from the LLM block. */
export function llmTag(events: Provenance): string {
  return llmIsReal(events) ? "approved articles" : "illustrative";
}

/** One sentence on where the LLM numbers come from. */
export function llmSourceLine(events: Provenance): string {
  return llmIsReal(events)
    ? "Event numbers come from an AI reading of the news, counting only the articles that passed the quality checks."
    : "Event numbers come from an illustrative file: generated in the AI's exact format, not results.";
}
