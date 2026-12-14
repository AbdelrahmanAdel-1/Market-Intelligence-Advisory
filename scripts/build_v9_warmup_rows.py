"""Rebuild the warm-up rows inlined in V9__add_poc_feature_warmup_prices.sql.

V9 adds 2021-04-01 .. 2021-07-29 prices for the 15 POC companies so that
Alpha158's 60-day rolling features are complete from 2021-08-01. The rows come
from the mekaweey/egx-data GitHub daily mirror, the same series that already
supplies these companies' stored prices.

This script documents exactly how those rows were produced and lets anyone
check that the migration still matches the source:

    python scripts/build_v9_warmup_rows.py --download   # fetch the 15 mirror files
    python scripts/build_v9_warmup_rows.py --check      # compare with V9

Without --check it prints the SQL VALUES rows. Never edit V9 itself: Flyway
has already applied it, and changing it breaks its checksum.
"""

from __future__ import annotations

import argparse
import sys
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
MIRROR_DIR = ROOT / "data" / "raw" / "quant_warmup" / "mekaweey"
V9_FILE = ROOT / "database" / "migrations" / "V9__add_poc_feature_warmup_prices.sql"
MIRROR_URL = "https://raw.githubusercontent.com/mekaweey/egx-data/main/data/01_daily/EGX_{ticker}.csv"

WARMUP_START = "2021-04-01"
POC_START = "2021-08-01"  # warm-up rows are strictly before this date
EXPECTED_DAYS = 75

# Stored ticker -> company_id (as in poc_stock_prices_daily).
POC_COMPANIES = {
    "ABUK": "EGXCO_EGS38191C010",  # Abu Qir Fertilizers
    "ASCM": "EGXCO_EGS10001C013",  # ASCOM for Mining
    "COMI": "EGXCO_EGS60121C018",  # Commercial International Bank
    "EAST": "EGXCO_EGS37091C013",  # Eastern Company
    "EGAL": "EGXCO_EGS3E181C010",  # Egypt Aluminium
    "ETEL": "EGXCO_EGS48031C016",  # Telecom Egypt
    "GBCO": "EGXCO_EGS673T1C012",  # GB Auto (historical POC ticker: AUTO)
    "HRHO": "EGXCO_EGS69101C011",  # EFG Hermes
    "ISPH": "EGXCO_EGS512O1C012",  # Ibn Sina Pharma
    "MASR": "EGXCO_EGS65571C019",  # Madinet Masr (mirror files history under MASR)
    "PHAR": "EGXCO_EGS38081C013",  # EIPICO
    "PHDC": "EGXCO_EGS655L1C012",  # Palm Hills Developments
    "SKPC": "EGXCO_EGS380S1C017",  # Sidi Kerir Petrochemicals
    "SUGR": "EGXCO_EGS30201C015",  # Delta Sugar
    "SWDY": "EGXCO_EGS3G0Z1C014",  # Elsewedy Electric
}


def download() -> None:
    MIRROR_DIR.mkdir(parents=True, exist_ok=True)
    for ticker in POC_COMPANIES:
        target = MIRROR_DIR / f"EGX_{ticker}.csv"
        urllib.request.urlretrieve(MIRROR_URL.format(ticker=ticker), target)
        print(f"downloaded {target.relative_to(ROOT)}")


def build_rows() -> list[str]:
    rows = []
    for ticker, company_id in POC_COMPANIES.items():
        mirror = pd.read_csv(MIRROR_DIR / f"EGX_{ticker}.csv")
        mirror["date"] = mirror["datetime_utc"].str[:10]
        w = mirror[(mirror["date"] >= WARMUP_START) & (mirror["date"] < POC_START)]

        # The corrected open (`open` = `open_true`) is used, never `open_raw`.
        if len(w) != EXPECTED_DAYS:
            sys.exit(f"{ticker}: expected {EXPECTED_DAYS} warm-up days, found {len(w)}")
        if not ((w["has_true_open"] == 1).all() and (w["open"] == w["open_true"]).all()):
            sys.exit(f"{ticker}: a warm-up row has no true opening price")

        for r in w.itertuples():
            rows.append(
                f"    ('{company_id}', DATE '{r.date}', '{ticker}', "
                f"{r.open:.6f}, {r.high:.6f}, {r.low:.6f}, {r.close:.6f}, {round(r.volume)})"
            )
    # Order by date, then by the row text (company_id first), as in V9.
    rows.sort(key=lambda s: (s.split("DATE '")[1][:10], s))
    return rows


def v9_rows() -> list[str]:
    lines = V9_FILE.read_text(encoding="utf-8").splitlines()
    return [ln.rstrip(",;") for ln in lines if ln.startswith("    ('EGXCO_")]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--download", action="store_true", help="fetch the 15 mirror files first")
    parser.add_argument("--check", action="store_true", help="compare the rebuilt rows with V9")
    args = parser.parse_args()

    if args.download:
        download()
    rows = build_rows()

    if args.check:
        inlined = v9_rows()
        if rows == inlined:
            print(f"OK: {len(rows)} rows rebuilt from the mirror match V9 exactly")
        else:
            diff = sum(a != b for a, b in zip(rows, inlined)) + abs(len(rows) - len(inlined))
            sys.exit(f"MISMATCH: {diff} rows differ (rebuilt {len(rows)}, V9 {len(inlined)})")
    else:
        print(",\n".join(rows) + ";")


if __name__ == "__main__":
    main()
