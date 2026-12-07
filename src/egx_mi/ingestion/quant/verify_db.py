"""
Prove that a database holds exactly the agreed quantitative data.

Prints row counts for every table, checks the expected numbers and a fingerprint per table against
db/expected_state.json, and spot-checks random prices against the original CSVs.
Exit code 0 = "ALL MATCH"; 1 = something differs (each difference names its table).

Usage (from the project root; PG_DSN comes from .env):
    python -m egx_mi.ingestion.quant.verify_db                 verify (what every teammate runs)
    python -m egx_mi.ingestion.quant.verify_db --seed 42       repeat a particular spot-check
    python -m egx_mi.ingestion.quant.verify_db --write         re-record db/expected_state.json from this
                                                               database (only in a PR that deliberately
                                                               changes the data; see CONTRIBUTING.md)

Fingerprint = md5 of every row (selected columns, cast to text) joined in primary-key order.
It is the same on every machine and after every reload because:
  * it leaves out columns that differ per machine or per load: ingested_at / created_at timestamps and
    company_aliases.alias_id (a SERIAL whose values depend on the sequence's history). source_id and
    period_id ARE included: the loader assigns them explicitly (sorted names / manifest order);
  * rows are ordered with COLLATE "C" (byte order), not the machine's locale;
  * date and number formatting are pinned for the session (DateStyle, TimeZone, extra_float_digits).
"""
import argparse
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

from egx_mi.config import ROOT, path, pg_dsn

EXPECTED = ROOT / "db" / "expected_state.json"
FINGERPRINT_METHOD = 'md5(string_agg(ROW(cols)::text, E\'\\n\' ORDER BY key COLLATE "C")), v1'

# table -> (columns in the fingerprint, ORDER BY key). Order of the dict = load order.
FINGERPRINTED = {
    "data_sources":       ("source_id, source_name, source_url, notes", "source_id"),
    "companies":          ("company_id, isin, name_en, name_ar, sector, resolution_status", 'company_id COLLATE "C"'),
    "company_aliases":    ("company_id, alias_type, alias, valid_from, valid_to",
                           'company_id COLLATE "C", alias_type COLLATE "C", alias COLLATE "C"'),
    "index_periods":      ("period_id, index_code, period_name, start_date, end_date, constituent_count", "period_id"),
    "index_constituents": ("period_id, company_id, ticker_at_period, has_prices", 'period_id, company_id COLLATE "C"'),
    "trading_calendar":   ("trade_date", "trade_date"),
    "stock_prices_daily": ("company_id, trade_date, ticker, open, high, low, close, volume, source_id, "
                           "price_basis, quality_flag, is_usable", 'company_id COLLATE "C", trade_date'),
    "corporate_actions":  ("company_id, ex_date, action_type, ratio, cash_amount, source_id, notes",
                           'company_id COLLATE "C", ex_date, action_type COLLATE "C"'),
    "index_prices_daily": ("index_code, trade_date, open, high, low, close, volume, change_pct, quality_flag",
                           'index_code COLLATE "C", trade_date'),
}

SESSION = "SET DateStyle = 'ISO, YMD'; SET TimeZone = 'UTC'; SET extra_float_digits = 1; SET IntervalStyle = 'postgres';"

APP_TABLES_SQL = """
SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relname <> 'flyway_schema_history' ORDER BY 1"""


# ---------------------------------------------------------------------------
# Measure the database
# ---------------------------------------------------------------------------
def measure(cur):
    cur.execute(SESSION)
    cur.execute(APP_TABLES_SQL)
    counts = {}
    for (t,) in cur.fetchall():
        cur.execute(f"SELECT count(*) FROM {t}")
        counts[t] = cur.fetchone()[0]

    tables = {}
    for t, (cols, key) in FINGERPRINTED.items():
        cur.execute(f"SELECT count(*), coalesce(md5(string_agg(ROW({cols})::text, E'\\n' ORDER BY {key})), "
                    f"md5('')) FROM {t}")
        n, fp = cur.fetchone()
        tables[t] = {"rows": n, "fingerprint": fp}

    cur.execute("SELECT count(*) FILTER (WHERE is_usable), count(*) FILTER (WHERE NOT is_usable) FROM stock_prices_daily")
    usable, not_usable = cur.fetchone()
    cur.execute("""SELECT flag, count(*) FROM stock_prices_daily, unnest(string_to_array(quality_flag, '|')) AS flag
                   GROUP BY flag ORDER BY flag COLLATE "C" """)
    stock_flags = dict(cur.fetchall())
    cur.execute("""SELECT quality_flag, count(*) FROM index_prices_daily GROUP BY 1 ORDER BY quality_flag COLLATE "C" """)
    index_flags = dict(cur.fetchall())
    cur.execute("""SELECT p.period_name, count(c.company_id) FROM index_periods p
                   LEFT JOIN index_constituents c USING (period_id) GROUP BY p.period_id, p.period_name ORDER BY p.period_id""")
    members = dict(cur.fetchall())
    checks = {
        "stock_rows_usable": usable,
        "stock_rows_not_usable": not_usable,
        "stock_quality_flags": stock_flags,
        "egx30_quality_flags": index_flags,
        "egx100_members_per_period": members,
    }
    return counts, tables, checks


# ---------------------------------------------------------------------------
# Spot-check: random DB prices vs the original CSV rows
# ---------------------------------------------------------------------------
def spot_check(cur, data_dir, seed, n_stocks=5, n_dates=3):
    import pandas as pd

    from egx_mi.ingestion.quant.raw_inputs import pending_files, stock_price_files

    if not Path(data_dir).is_dir():
        return None, ["SKIPPED: no raw data in data/raw/quant (fine if you restored from a backup)"]

    rng = random.Random(seed)
    cur.execute('SELECT company_id FROM stock_prices_daily GROUP BY company_id ORDER BY company_id COLLATE "C"')
    companies = rng.sample([r[0] for r in cur.fetchall()], n_stocks)
    picks = []
    for cid in companies:
        cur.execute("SELECT trade_date FROM stock_prices_daily WHERE company_id = %s ORDER BY trade_date", (cid,))
        for d in sorted(rng.sample([r[0] for r in cur.fetchall()], n_dates)):
            cur.execute("SELECT ticker, open, high, low, close, volume FROM stock_prices_daily "
                        "WHERE company_id = %s AND trade_date = %s", (cid, d))
            picks.append((cid, d, cur.fetchone()))

    # Same files, same order as the loader: main files first, then pending; the first row wins.
    files = stock_price_files(data_dir) + pending_files(data_dir)
    raw = pd.concat([pd.read_csv(f, encoding="utf-8-sig", dtype=str).assign(_file=f.relative_to(data_dir).as_posix())
                     for f in files], ignore_index=True)

    lines, bad = [], 0
    for cid, d, (ticker, *db_vals) in picks:
        m = raw[(raw["date"] == d.isoformat()) & (raw["ticker"] == ticker) &
                (raw["canonical_company_id"].isna() | (raw["canonical_company_id"] == cid))]
        if m.empty:
            bad += 1
            lines.append(f"MISMATCH {ticker:<6} {d}  not found in the CSVs")
            continue
        r = m.iloc[0]
        diffs = []
        for col, dbv, tol in zip(["open", "high", "low", "close", "volume"], db_vals, [5e-7] * 4 + [5e-5]):
            rv = None if pd.isna(r[col]) or r[col] == "" else float(r[col])
            if (rv is None) != (dbv is None) or (rv is not None and abs(float(dbv) - rv) > tol + 1e-9 * abs(rv)):
                diffs.append(f"{col}: db={dbv} csv={r[col]}")
        if diffs:
            bad += 1
            lines.append(f"MISMATCH {ticker:<6} {d}  {'; '.join(diffs)}  ({r['_file']})")
        else:
            lines.append(f"ok       {ticker:<6} {d}  close={db_vals[3]}  ({r['_file'].split('/')[-2][:13]}...)")
    return bad, lines


# ---------------------------------------------------------------------------
# Compare + report
# ---------------------------------------------------------------------------
def compare(expected, counts, tables, checks):
    problems = []
    for t, exp in expected["tables"].items():
        got = tables.get(t)
        if got is None:
            problems.append(f"{t}: table not measured")
        elif got["rows"] != exp["rows"]:
            problems.append(f"{t}: {got['rows']:,} rows, expected {exp['rows']:,}")
        elif got["fingerprint"] != exp["fingerprint"]:
            problems.append(f"{t}: same row count but different content (fingerprint {got['fingerprint']}, "
                            f"expected {exp['fingerprint']})")
    for t in tables:
        if t not in expected["tables"]:
            problems.append(f"{t}: fingerprinted but missing from db/expected_state.json")
    for k, exp in expected["checks"].items():
        if checks.get(k) != exp:
            problems.append(f"check {k}: got {checks.get(k)}, expected {exp}")
    n_app = expected["app_table_count"]
    if len(counts) != n_app:
        problems.append(f"schema: {len(counts)} app tables, expected {n_app} (is Flyway up to date?)")
    return problems


def write_expected(tables, checks, counts):
    state = {
        "_comment": "Expected state of the quantitative data after: Flyway migrations + loader + "
                    "db/queries/corrections.sql. Checked by scripts/verify_db.ps1. Update ONLY with "
                    "`python -m egx_mi.ingestion.quant.verify_db --write`, in the same PR as the change "
                    "that alters the data (CONTRIBUTING.md).",
        "fingerprint_method": FINGERPRINT_METHOD,
        "recorded_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "data_manifest": "db/data_manifest.csv",
        "app_table_count": len(counts),
        "tables": tables,
        "checks": checks,
    }
    EXPECTED.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {EXPECTED.relative_to(ROOT).as_posix()}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write", action="store_true", help="record this database as the expected state")
    ap.add_argument("--seed", type=int, help="seed for the random spot-check (default: random)")
    ap.add_argument("--data-dir", default=str(path("raw_quant")))
    ap.add_argument("--no-spot-check", action="store_true")
    args = ap.parse_args()

    import psycopg
    with psycopg.connect(pg_dsn()) as conn, conn.cursor() as cur:
        counts, tables, checks = measure(cur)

        print("Row counts (all tables):")
        for t, n in counts.items():
            mark = "*" if t in FINGERPRINTED else " "
            print(f"  {mark} {t:<22} {n:>9,}")
        print("  (* = fingerprinted)")
        print(f"\nStock rows usable / not usable: {checks['stock_rows_usable']:,} / {checks['stock_rows_not_usable']:,}")
        print("Stock flags:", ", ".join(f"{k} {v:,}" for k, v in checks["stock_quality_flags"].items()))
        print("EGX100 members per period:", "/".join(str(v) for v in checks["egx100_members_per_period"].values()))
        print("\nFingerprints:")
        for t, v in tables.items():
            print(f"  {t:<22} {v['fingerprint']}")

        if args.write:
            write_expected(tables, checks, counts)
            return

        seed = args.seed if args.seed is not None else random.SystemRandom().randrange(10**6)
        spot_bad, spot_lines = (0, ["SKIPPED (--no-spot-check)"]) if args.no_spot_check else \
            spot_check(cur, Path(args.data_dir), seed)

    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    problems = compare(expected, counts, tables, checks)

    print(f"\nSpot-check vs original CSVs (5 stocks x 3 dates, seed {seed}):")
    for line in spot_lines:
        print("  " + line)
    if spot_bad:
        problems.append(f"stock_prices_daily: {spot_bad} spot-checked price(s) differ from the CSVs (seed {seed})")

    print(f"\nCompared with {EXPECTED.relative_to(ROOT).as_posix()} (recorded {expected['recorded_at']}):")
    if problems:
        for p in problems:
            print(f"  DIFFERS  {p}")
        sys.exit(f"\nFAIL: {len(problems)} difference(s). This database is NOT the agreed data.")
    for t in expected["tables"]:
        print(f"  match    {t}")
    print("\nALL MATCH")


if __name__ == "__main__":
    main()
