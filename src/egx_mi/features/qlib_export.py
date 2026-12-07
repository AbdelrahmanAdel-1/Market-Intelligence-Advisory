"""
PostgreSQL -> Qlib.

    python -m egx_mi.features.qlib_export --dump-bin path/to/qlib/scripts/dump_bin.py

Steps
1. read v_qlib_daily (stocks) + index_prices_daily (EGX30) from PostgreSQL
2. write one CSV per symbol to data/processed/qlib_csv/
3. run Qlib's dump_bin.py to build data/qlib/egx/   (if --dump-bin is given)
4. write data/qlib/egx/instruments/egx100.txt: which symbol was in EGX100 on which dates
   -> use `market: egx100` in the workflow yaml for a survivorship-bias-free universe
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


def write_symbol_csvs(df, out_dir):
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    for sym, g in df.groupby("symbol"):
        g[["symbol", "date"] + FIELDS].to_csv(out_dir / f"{sym}.csv", index=False)
    return df["symbol"].nunique()


def write_instruments(membership, qlib_dir, name):
    inst = qlib_dir / "instruments"
    inst.mkdir(parents=True, exist_ok=True)
    m = merge_ranges(membership)
    with open(inst / f"{name.lower()}.txt", "w", encoding="utf-8") as f:
        for r in m.itertuples():
            f.write(f"{r.symbol.upper()}\t{r.start_date:%Y-%m-%d}\t{r.end_date:%Y-%m-%d}\n")
    return len(m)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump-bin", help="path to qlib/scripts/dump_bin.py (from the Qlib GitHub repo)")
    args = ap.parse_args()

    from egx_mi.db import read_sql
    bench = SETTINGS["market"]["benchmark"]
    universe = SETTINGS["market"]["universe"]

    stocks = read_sql(STOCKS_SQL)
    index = read_sql(INDEX_SQL, {"code": bench})
    membership = read_sql(MEMBERSHIP_SQL, {"universe": universe})

    csv_dir, qlib_dir = path("qlib_csv"), path("qlib_data")
    n = write_symbol_csvs(pd.concat([stocks, index]), csv_dir)
    print(f"Wrote {n} symbol CSVs to {csv_dir}")

    if args.dump_bin:
        cmd = [sys.executable, args.dump_bin, "dump_all",
               "--data_path", str(csv_dir), "--qlib_dir", str(qlib_dir),
               "--include_fields", ",".join(FIELDS),
               "--date_field_name", "date", "--symbol_field_name", "symbol"]
        print("Running:", " ".join(cmd))
        subprocess.run(cmd, check=True)   # older Qlib versions call --data_path --csv_path
    else:
        print("Skipped dump_bin (pass --dump-bin path/to/dump_bin.py to build the Qlib data).")

    k = write_instruments(membership, qlib_dir, universe)
    print(f"Wrote {k} membership lines to {qlib_dir / 'instruments' / (universe.lower() + '.txt')}")


if __name__ == "__main__":
    main()
