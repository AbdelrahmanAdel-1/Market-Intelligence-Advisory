"""Rebuild / verify the corrected opening prices inlined in V10__correct_poc_open_prices_2022.sql.

Problem: for 2022-02-01 .. 2022-07-31 the stored open of the 15 POC companies is mostly the
source's uncorrected `open_raw` (usually the previous close), while 2021-08 .. 2022-01 uses the
true open. The mekaweey/egx-data mirror (source_id 5) has the true open (`open`, with
has_true_open = 1) for every one of these days. High, low, close and volume already match it.

Rule: new open = mirror `open`. Where it lies outside the stored [low, high] only because the
two sources round the same price differently (the true open equals that day's high or low),
the stored bound is used; a relative gap above MAX_ROUNDING_GAP stops the script.

    python scripts/build_v10_open_rows.py            # print the SQL VALUES rows (needs PostgreSQL, pre-V10)
    python scripts/build_v10_open_rows.py --check    # verify V10's corrected opens against the mirror

Mirror files: python scripts/build_v9_warmup_rows.py --download (same folder).
Never edit V10 itself once Flyway has applied it.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from egx_mi.config import SETTINGS  # noqa: E402

MIRROR_DIR = ROOT / "data" / "raw" / "quant_warmup" / "mekaweey"
V10_FILE = ROOT / "database" / "migrations" / "V10__correct_poc_open_prices_2022.sql"
START, END = "2022-02-01", "2022-07-31"
MAX_ROUNDING_GAP = 1e-5          # relative to close
COMPANIES = SETTINGS["poc"]["companies"]

DB_SQL = """
SELECT ticker, company_id, trade_date, open, high, low
FROM stock_prices_daily
WHERE company_id = ANY(%(ids)s) AND trade_date BETWEEN %(start)s AND %(end)s
ORDER BY ticker, trade_date
"""


def target_opens(db: pd.DataFrame) -> pd.DataFrame:
    """Mirror's true open for every stored row, reconciled to the stored [low, high]."""
    out = []
    for ticker, g in db.groupby("ticker"):
        m = pd.read_csv(MIRROR_DIR / f"EGX_{ticker}.csv")
        m["trade_date"] = m["datetime_utc"].str[:10]
        j = g.merge(m[["trade_date", "open", "has_true_open", "close"]], on="trade_date",
                    suffixes=("", "_m"), how="left")
        if j["open_m"].isna().any() or not (j["has_true_open"] == 1).all():
            sys.exit(f"{ticker}: mirror has no true open for some stored days")
        lo, hi = j["low"].astype(float), j["high"].astype(float)
        gap = ((j["open_m"] - hi).clip(lower=0) + (lo - j["open_m"]).clip(lower=0)) / j["close"]
        if (gap > MAX_ROUNDING_GAP).any():
            sys.exit(f"{ticker}: true open outside [low, high] by more than rounding")
        j["new_open"] = j["open_m"].clip(lower=lo, upper=hi).round(6)
        out.append(j)
    return pd.concat(out, ignore_index=True)


def read_db() -> pd.DataFrame:
    from egx_mi.db import connect

    with connect() as conn:
        conn.read_only = True
        with conn.cursor() as cur:
            cur.execute(DB_SQL, {"ids": list(COMPANIES.values()), "start": START, "end": END})
            df = pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])
    df["trade_date"] = df["trade_date"].astype(str)
    for c in ("open", "high", "low"):
        df[c] = df[c].astype(float)
    return df


def values_rows(t: pd.DataFrame) -> list[str]:
    changed = t[(t["open"] - t["new_open"]).abs() > 5e-7]
    changed = changed.sort_values(["trade_date", "company_id"])
    return [f"    ('{r.company_id}', DATE '{r.trade_date}', '{r.ticker}', {r.open:.6f}, {r.new_open:.6f})"
            for r in changed.itertuples()]


def v10_rows() -> dict:
    pat = re.compile(r"^    \('(EGXCO_\w+)', DATE '([\d-]+)', '(\w+)', ([\d.]+), ([\d.]+)\)")
    rows = {}
    for line in V10_FILE.read_text(encoding="utf-8").splitlines():
        m = pat.match(line)
        if m:
            rows[(m.group(1), m.group(2))] = float(m.group(5))
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="verify V10 against the mirror")
    args = ap.parse_args()
    t = target_opens(read_db())

    if not args.check:
        print(",\n".join(values_rows(t)) + ";")
        return

    inlined = v10_rows()
    target = {(r.company_id, r.trade_date): r.new_open for r in t.itertuples()}
    wrong = [k for k, v in inlined.items() if abs(target.get(k, -1) - v) > 5e-7]
    stored_ok = int(((t["open"] - t["new_open"]).abs() <= 5e-7).sum())
    if wrong:
        sys.exit(f"MISMATCH: {len(wrong)} V10 opens differ from the mirror, e.g. {wrong[:3]}")
    print(f"OK: {len(inlined)} V10 opens match the mirror's true open; "
          f"{stored_ok}/{len(t)} stored opens currently equal the target")


if __name__ == "__main__":
    main()
