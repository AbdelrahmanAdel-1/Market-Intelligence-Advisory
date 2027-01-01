/** UI labels for enum values coming from the data layer. */
import type { EventType, SourceCode } from "@/lib/data/schemas";

export const SOURCE_LABEL: Record<SourceCode, string> = { amwal: "Amwal Al Ghad", almal: "Al Mal" };

export const EVENT_LABEL: Record<EventType, string> = {
  earnings: "Earnings",
  financing: "Financing",
  transaction: "Transaction",
  contract: "Contract",
  regulatory: "Regulatory",
  dividend: "Dividend",
  management: "Management",
  macro: "Macro",
  other: "Other",
};

export const STRATEGY_LABEL = { egx30: "EGX30", quant: "Quant-only", news: "Price + news" } as const;
