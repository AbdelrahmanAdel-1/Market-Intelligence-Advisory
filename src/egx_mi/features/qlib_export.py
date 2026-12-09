"""
PostgreSQL -> Qlib.

    python -m egx_mi.features.qlib_export --dump-bin            # full EGX100 export
    python -m egx_mi.features.qlib_export --poc --dump-bin      # POC export (15 stocks, quant only)

--dump-bin alone uses paths.dump_bin from config/settings.yaml; --dump-bin PATH overrides it.

Full export
1. read v_qlib_daily (stocks) + index_prices_daily (EGX30) from PostgreSQL
2. write one CSV per symbol to data/processed/qlib_csv/
3. run Qlib's dump_bin.py to build data/qlib/egx/   (if --dump-bin is given)
4. write data/qlib/egx/instruments/egx100.txt: which symbol was in EGX100 on which dates
   -> use `market: egx100` in the workflow yaml for a survivorship-bias-free universe

POC export (--poc): same steps, but
- only the 15 companies in poc_stock_prices_daily, from poc.warmup_start to poc.end,
  so the V9 WARMUP_ONLY rows (Apr-Jul 2021) are in the bins for 60-day look-back;
- price fields only (no sentiment: the POC is Model A);
- output to data/processed/qlib_csv_poc/ and data/qlib/egx_poc/;
- instruments/poc15.txt lists every symbol from poc.start (2021-08-01) to poc.end,
  so no warm-up day can become a sample.
"""
import argparse
import shutil
import subprocess
import sys

import pandas as pd

from egx_mi.config import SETTINGS, path

FIELDS = ["open", "high", "low", "close", "volume", "factor", "sent_mean", "news_count"]

STOCKS_SQL = f"SELECT symbol, date, {', '.join(FIELDS)} FROM v_qlib_daily ORDER BY symbol, date"

INDEX_SQL = """
SELECT index_code AS symbol, trade_date AS date, open, high, low, close,
       COALESCE(volume, 0) AS volume, 1.0 AS factor, 0 AS sent_mean, 0 AS news_count
FROM index_prices_daily WHERE index_code = %(code)s ORDER BY trade_date
"""

# A symbol's EGX100 membership = the period windows of its company that fall inside the symbol's date range
MEMBERSHIP_SQL = """
WITH sym AS (
    SELECT symbol, company_id, min(date) AS first_date, max(date) AS last_date
    FROM v_qlib_daily GROUP BY symbol, company_id
)
SELECT s.symbol,
       greatest(p.start_date, s.first_date) AS start_date,
       least(p.end_date, s.last_date)       AS end_date
FROM sym s
JOIN index_constituents c ON c.company_id = s.company_id
JOIN index_periods p      ON p.period_id = c.period_id AND p.index_code = %(universe)s
WHERE p.start_date <= s.last_date AND p.end_date >= s.first_date
ORDER BY s.symbol, start_date
"""

POC_FIELDS = ["open", "high", "low", "close", "volume", "factor"]

POC_STOCKS_SQL = f"""
SELECT symbol, date, {', '.join(POC_FIELDS)}
FROM v_qlib_daily
WHERE company_id IN (SELECT DISTINCT company_id FROM poc_stock_prices_daily)
  AND date BETWEEN %(warmup_start)s AND %(end)s
ORDER BY symbol, date
"""

POC_INDEX_SQL = """
SELECT index_code AS symbol, trade_date AS date, open, high, low, close,
       COALESCE(volume, 0) AS volume, 1.0 AS factor
FROM index_prices_daily
WHERE index_code = %(code)s AND trade_date BETWEEN %(warmup_start)s AND %(end)s
ORDER BY trade_date
"""


def merge_ranges(df):
    """Join back-to-back membership windows (Jan 31 -> Feb 1) into one line per stretch."""
    out = []
    for sym, g in df.sort_values(["symbol", "start_date"]).groupby("symbol"):
        cur_s, cur_e = None, None
        for s, e in zip(pd.to_datetime(g.start_date), pd.to_datetime(g.end_date)):
            if cur_e is not None and s <= cur_e + pd.Timedelta(days=7):
                cur_e = max(cur_e, e)
            else:
                if cur_s is not None:
                    out.append((sym, cur_s, cur_e))
                cur_s, cur_e = s, e
        out.append((sym, cur_s, cur_e))
    return pd.DataFrame(out, columns=["symbol", "start_date", "end_date"])


def write_symbol_csvs(df, out_dir, fields=FIELDS):
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    for sym, g in df.groupby("symbol"):
        g[["symbol", "date"] + fields].to_csv(out_dir / f"{sym}.csv", index=False)
    return df["symbol"].nunique()


def write_instruments(membership, qlib_dir, name):
    inst = qlib_dir / "instruments"
    inst.mkdir(parents=True, exist_ok=True)
    m = merge_ranges(membership)
    with open(inst / f"{name.lower()}.txt", "w", encoding="utf-8") as f:
        for r in m.itertuples():
            f.write(f"{r.symbol.upper()}\t{r.start_date:%Y-%m-%d}\t{r.end_date:%Y-%m-%d}\n")
    return len(m)


def run_dump_bin(dump_bin, csv_dir, qlib_dir, fields):
    if qlib_dir.exists():
        shutil.rmtree(qlib_dir)           # rebuild from scratch: no stale bins or calendars
    cmd = [sys.executable, str(dump_bin), "dump_all",
           "--data_path", str(csv_dir), "--qlib_dir", str(qlib_dir),
           "--include_fields", ",".join(fields),
           "--date_field_name", "date", "--symbol_field_name", "symbol",
           "--max_workers", "1"]          # the default (16 processes) hangs on Windows
    print("Running:", " ".join(cmd))
    subprocess.run(cmd, check=True)       # older Qlib versions call --data_path --csv_path


def write_poc_instruments(stocks, qlib_dir, name, start, end):
    """Every POC symbol from poc.start to poc.end: warm-up days are never samples."""
    first = pd.to_datetime(stocks["date"]).groupby(stocks["symbol"]).min()
    if (first > pd.Timestamp(start)).any():
        raise SystemExit(f"POC symbols without data on {start}: {list(first[first > pd.Timestamp(start)].index)}")
    inst = qlib_dir / "instruments"
    inst.mkdir(parents=True, exist_ok=True)
    with open(inst / f"{name}.txt", "w", encoding="utf-8") as f:
        f.writelines(f"{sym.upper()}\t{start}\t{end}\n" for sym in sorted(first.index))
    return len(first)


def export_poc(read_sql, dump_bin):
    poc = SETTINGS["poc"]
    params = {"warmup_start": poc["warmup_start"], "end": poc["end"]}
    stocks = read_sql(POC_STOCKS_SQL, params)
    index = read_sql(POC_INDEX_SQL, {**params, "code": SETTINGS["market"]["benchmark"]})
    if stocks["symbol"].nunique() != 15:
        raise SystemExit(f"Expected 15 POC symbols, found {stocks['symbol'].nunique()}")

    csv_dir, qlib_dir = path("qlib_csv_poc"), path("qlib_data_poc")
    n = write_symbol_csvs(pd.concat([stocks, index]), csv_dir, POC_FIELDS)
    print(f"Wrote {n} symbol CSVs ({len(stocks)} stock rows from {poc['warmup_start']}) to {csv_dir}")

    if dump_bin:
        run_dump_bin(dump_bin, csv_dir, qlib_dir, POC_FIELDS)
    else:
        print("Skipped dump_bin (pass --dump-bin to build the Qlib data).")

    k = write_poc_instruments(stocks, qlib_dir, poc["instruments"], poc["start"], poc["end"])
    print(f"Wrote {k} symbols to {qlib_dir / 'instruments' / (poc['instruments'] + '.txt')}"
          f" ({poc['start']} .. {poc['end']})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump-bin", nargs="?", const="__settings__",
                    help="run Qlib's dump_bin.py: paths.dump_bin from settings, or the given path")
    ap.add_argument("--poc", action="store_true", help="export the 15-company POC (quant only)")
    args = ap.parse_args()

    dump_bin = None
    if args.dump_bin:
        dump_bin = path("dump_bin") if args.dump_bin == "__settings__" else args.dump_bin

    from egx_mi.db import read_sql
    if args.poc:
        export_poc(read_sql, dump_bin)
        return

    bench = SETTINGS["market"]["benchmark"]
    universe = SETTINGS["market"]["universe"]

    stocks = read_sql(STOCKS_SQL)
    index = read_sql(INDEX_SQL, {"code": bench})
    membership = read_sql(MEMBERSHIP_SQL, {"universe": universe})

    csv_dir, qlib_dir = path("qlib_csv"), path("qlib_data")
    n = write_symbol_csvs(pd.concat([stocks, index]), csv_dir)
    print(f"Wrote {n} symbol CSVs to {csv_dir}")

    if dump_bin:
        run_dump_bin(dump_bin, csv_dir, qlib_dir, FIELDS)
    else:
        print("Skipped dump_bin (pass --dump-bin to build the Qlib data).")

    k = write_instruments(membership, qlib_dir, universe)
    print(f"Wrote {k} membership lines to {qlib_dir / 'instruments' / (universe.lower() + '.txt')}")


if __name__ == "__main__":
    main()
