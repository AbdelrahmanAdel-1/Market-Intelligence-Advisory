"""
Canonical company identifiers for the Evaluation Layer (used by G2).

Canonical ID = companies.company_id from the Company Master (migration V1), e.g.
'EGXCO_EGS38191C010' ('EGXCO_' + ISIN). Tickers, Reuters tickers, source symbols and names are
aliases in company_aliases, each with optional valid_from / valid_to dates (a ticker can be
renamed, e.g. AUTO -> GBCO). This resolver only LOOKS UP identifiers in that master; it never
creates, guesses or picks between candidates:

  resolved    exactly one company matches (as of the given date when one is given)
  ambiguous   several companies match -> no ID is returned
  unknown     nothing matches          -> no ID is returned
  invalid     empty / non-string input

Sources (all read-only): the database tables, a CSV export of them, or the 15 approved PoC
companies in config/settings.yaml (poc.companies: ticker -> company_id).
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Optional

CANONICAL_PATTERN = re.compile(r"^EGXCO_[A-Z]{2}[A-Z0-9]{9}[0-9]$")
ISIN_PATTERN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")


@dataclass
class AliasRow:
    company_id: str
    alias_type: str
    alias: str
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None


@dataclass
class Resolution:
    original: Any
    canonical_id: Optional[str]
    status: str                       # resolved | ambiguous | unknown | invalid | not_valid_as_of
    matched_by: Optional[str] = None  # company_id | isin | ticker | reuters_ticker | ...
    candidates: list[str] = field(default_factory=list)
    source: str = ""
    as_of: Optional[str] = None
    validity_windows: list[dict] = field(default_factory=list)   # set when status == not_valid_as_of

    def to_dict(self) -> dict:
        d = {"original": self.original, "canonical_id": self.canonical_id, "status": self.status,
             "matched_by": self.matched_by, "candidates": self.candidates, "source": self.source,
             "as_of": self.as_of}
        if self.validity_windows:
            d["validity_windows"] = self.validity_windows
        return d


def _d(v) -> Optional[date]:
    if v in (None, ""):
        return None
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def _key(s: str) -> str:
    return re.sub(r"\s+", " ", str(s)).strip().upper()


class CompanyResolver:
    def __init__(self, company_ids: Iterable[str], aliases: Iterable[AliasRow] = (),
                 isins: Optional[dict[str, str]] = None, source: str = "unspecified"):
        self.company_ids = frozenset(c.strip() for c in company_ids if c and c.strip())
        self.aliases = list(aliases)
        self.isin_to_id = dict(isins or {})
        for cid in self.company_ids:                # ISIN embedded in the canonical ID
            if cid.startswith("EGXCO_") and ISIN_PATTERN.match(cid[6:]):
                self.isin_to_id.setdefault(cid[6:], cid)
        self.source = source
        self._by_alias: dict[str, list[AliasRow]] = {}
        for a in self.aliases:
            self._by_alias.setdefault(_key(a.alias), []).append(a)

    # ---------------------------------------------------------------- constructors
    @classmethod
    def from_settings(cls, settings: dict) -> "CompanyResolver":
        """config/settings.yaml poc.companies: {ticker: company_id} (approved PoC universe)."""
        comp = ((settings or {}).get("poc") or {}).get("companies") or {}
        rows = [AliasRow(str(cid), "ticker", str(t)) for t, cid in comp.items()]
        return cls({str(c) for c in comp.values()}, rows, source="config/settings.yaml:poc.companies")

    @classmethod
    def from_csv(cls, aliases_csv: str | Path, companies_csv: Optional[str | Path] = None) -> "CompanyResolver":
        """CSV export of company_aliases (company_id, alias_type, alias, valid_from, valid_to)
        and optionally companies (company_id, isin)."""
        rows, ids, isins = [], set(), {}
        with Path(aliases_csv).open(encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                cid = (r.get("company_id") or "").strip()
                if not cid or not (r.get("alias") or "").strip():
                    continue
                ids.add(cid)
                rows.append(AliasRow(cid, (r.get("alias_type") or "alias").strip(), r["alias"].strip(),
                                     _d(r.get("valid_from")), _d(r.get("valid_to"))))
        if companies_csv:
            with Path(companies_csv).open(encoding="utf-8-sig", newline="") as fh:
                for r in csv.DictReader(fh):
                    cid = (r.get("company_id") or "").strip()
                    if cid:
                        ids.add(cid)
                        if (r.get("isin") or "").strip():
                            isins[r["isin"].strip().upper()] = cid
        return cls(ids, rows, isins, source=f"csv:{Path(aliases_csv).name}")

    @classmethod
    def from_database(cls, conn) -> "CompanyResolver":
        """Read-only SELECTs on companies and company_aliases (migration V1)."""
        with conn.cursor() as cur:
            cur.execute("SELECT company_id, isin FROM companies")
            comp = cur.fetchall()
            cur.execute("SELECT company_id, alias_type, alias, valid_from, valid_to FROM company_aliases")
            al = [AliasRow(*r) for r in cur.fetchall()]
        return cls({c for c, _ in comp}, al, {i.strip(): c for c, i in comp if i}, source="postgresql:companies")

    # ---------------------------------------------------------------- lookup
    def resolve(self, identifier: Any, as_of: Optional[date] = None) -> Resolution:
        asof = as_of.isoformat() if as_of else None
        if not isinstance(identifier, str) or not identifier.strip():
            return Resolution(identifier, None, "invalid", source=self.source, as_of=asof)
        raw = identifier.strip()
        if raw in self.company_ids:
            return Resolution(identifier, raw, "resolved", "company_id", [raw], self.source, asof)
        up = raw.upper()
        if up in self.isin_to_id:
            cid = self.isin_to_id[up]
            return Resolution(identifier, cid, "resolved", "isin", [cid], self.source, asof)
        hits = self._by_alias.get(_key(raw), [])
        if not hits and up.endswith(".CA"):        # Reuters style 'COMI.CA' when only 'COMI' is stored
            hits = self._by_alias.get(_key(raw[:-3]), [])
        all_hits = hits
        if as_of is not None:
            hits = [h for h in hits if (h.valid_from is None or h.valid_from <= as_of)
                    and (h.valid_to is None or as_of <= h.valid_to)]
        ids = sorted({h.company_id for h in hits})
        if not ids and all_hits:
            # The alias exists, but no record is valid on as_of: the mapping cannot be verified historically.
            # Never resolved silently with today's mapping; the candidates and windows are reported.
            cands = sorted({h.company_id for h in all_hits})
            return Resolution(identifier, None, "not_valid_as_of", None, cands, self.source, asof,
                              [{"company_id": h.company_id, "alias_type": h.alias_type,
                                "valid_from": h.valid_from.isoformat() if h.valid_from else None,
                                "valid_to": h.valid_to.isoformat() if h.valid_to else None} for h in all_hits])
        if len(ids) == 1:
            kinds = sorted({h.alias_type for h in hits})
            return Resolution(identifier, ids[0], "resolved", "|".join(kinds), ids, self.source, asof)
        if len(ids) > 1:
            return Resolution(identifier, None, "ambiguous", None, ids, self.source, asof)
        return Resolution(identifier, None, "unknown", None, [], self.source, asof)

    def is_canonical(self, identifier: Any) -> bool:
        return isinstance(identifier, str) and identifier in self.company_ids
