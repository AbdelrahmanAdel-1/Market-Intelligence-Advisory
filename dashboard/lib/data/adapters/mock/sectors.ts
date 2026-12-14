/**
 * ILLUSTRATIVE sector assignment for the 104 real tickers found in the news tags.
 * Best-effort labels for grouping charts only — replace with the Security Master's
 * sector field when the data layer is wired (UI shows these under the illustrative badge).
 */
export const SECTORS = [
  "Banks",
  "Financial services",
  "Real estate",
  "Basic resources",
  "Industrials",
  "Construction materials",
  "Food & beverage",
  "Healthcare",
  "Telecom & tech",
  "Energy & utilities",
  "Consumer & textiles",
  "Transport & logistics",
] as const;
export type SectorName = (typeof SECTORS)[number];

const MAP: Record<string, SectorName> = {
  // Banks
  COMI: "Banks", CIEB: "Banks", HDBK: "Banks", EXPA: "Banks", ADIB: "Banks", QNBA: "Banks",
  EGBE: "Banks", SAUD: "Banks", FAIT: "Banks",
  // Financial services
  CICH: "Financial services", HRHO: "Financial services", BTFH: "Financial services",
  CCAP: "Financial services", ATLC: "Financial services", OFH: "Financial services",
  BINV: "Financial services", AIHC: "Financial services", ACAP: "Financial services",
  OIH: "Financial services", PRMH: "Financial services", VLMR: "Financial services",
  ODIN: "Financial services", AFDI: "Financial services",
  // Real estate
  ORHD: "Real estate", PHDC: "Real estate", HELI: "Real estate", MASR: "Real estate",
  EMFD: "Real estate", TMGH: "Real estate", AMER: "Real estate", ARAB: "Real estate",
  PRDC: "Real estate", OCDI: "Real estate", ZMID: "Real estate", EHDR: "Real estate",
  ELSH: "Real estate", EGTS: "Real estate", MHOT: "Real estate",
  // Basic resources
  ESRS: "Basic resources", EGAL: "Basic resources", ABUK: "Basic resources",
  MFPC: "Basic resources", SKPC: "Basic resources", MICH: "Basic resources",
  KZPC: "Basic resources", EGCH: "Basic resources", EFIC: "Basic resources",
  ASCM: "Basic resources", ISMQ: "Basic resources", ATQA: "Basic resources", RAKT: "Basic resources",
  // Industrials
  SWDY: "Industrials", ELEC: "Industrials", ORAS: "Industrials", NCCW: "Industrials",
  UEGC: "Industrials", GGCC: "Industrials", GBCO: "Industrials", PACH: "Industrials",
  GDWA: "Industrials", DCRC: "Industrials", RAYA: "Industrials",
  // Construction materials
  ARCC: "Construction materials", MCQE: "Construction materials", SVCE: "Construction materials",
  MBSC: "Construction materials", CERA: "Construction materials", PRCL: "Construction materials",
  LCSW: "Construction materials",
  // Food & beverage
  JUFO: "Food & beverage", EAST: "Food & beverage", ADPC: "Food & beverage",
  POUL: "Food & beverage", SUGR: "Food & beverage", EFID: "Food & beverage",
  ISMA: "Food & beverage", KRDI: "Food & beverage",
  // Healthcare
  ISPH: "Healthcare", SPMD: "Healthcare", RMDA: "Healthcare", PHAR: "Healthcare",
  MCRO: "Healthcare", BIOC: "Healthcare", DAPH: "Healthcare", MPRC: "Healthcare",
  // Telecom & tech (incl. fintech)
  ETEL: "Telecom & tech", FWRY: "Telecom & tech", EFIH: "Telecom & tech",
  TALM: "Telecom & tech", CIRA: "Telecom & tech", MOED: "Telecom & tech",
  // Energy & utilities
  EGAS: "Energy & utilities", TAQA: "Energy & utilities", AMOC: "Energy & utilities",
  MOIL: "Energy & utilities",
  // Consumer & textiles
  ORWE: "Consumer & textiles", DSCW: "Consumer & textiles", ACGC: "Consumer & textiles",
  SPIN: "Consumer & textiles", MTIE: "Consumer & textiles", AMIA: "Consumer & textiles",
  // Transport & logistics
  ALCN: "Transport & logistics", CSAG: "Transport & logistics", UASG: "Transport & logistics",
};

export function sectorOf(ticker: string): SectorName {
  return MAP[ticker] ?? "Industrials";
}
