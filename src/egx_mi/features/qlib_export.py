"""
PostgreSQL -> Qlib.

    python -m egx_mi.features.qlib_export --poc --dump-bin      # POC export (15 stocks, quant only)
    python -m egx_mi.features.qlib_export --dump-bin            # full EGX100 export

Options
  --dump-bin [PATH]  also build the Qlib provider (default: paths.dump_bin in settings).
                     Without it only CSVs are written and NO Qlib provider is created.
  --overwrite        replace an existing export. Without it the exporter refuses to touch
                     an output folder that already exists (nothing is changed).
  --csv-dir / --qlib-dir  write somewhere else (must be inside data/).

Safety
- PostgreSQL is only read, in a read-only session. Raw input files are never opened.
- Everything is built in "<folder>.partial", checked, and only then swapped into place.
  A failed run removes its .partial folders and leaves the previous export untouched.
- An existing folder is replaced only with --overwrite and only if it looks like an export
  (CSV folder: only .csv files; Qlib folder: calendars/ features/ instruments/).
- No missing value is filled and no price is created: bad input stops the export.

POC export (--poc)
- exactly the 15 companies in poc.companies (settings), checked symbol by company_id;
- poc.warmup_start .. poc.end: 75 warm-up + 243 evaluation days per company, no duplicates,
  no day missing from trading_calendar; EGX30 (benchmark) for the evaluation days;
- price fields only (Model A): open, high, low, close, volume, factor;
- instruments/poc15.txt: the 15 symbols, each poc.start .. poc.end, so warm-up days are
  available to rolling features but are never samples; EGX30 is not in it.
- the provider is opened with Qlib before it is accepted.

Full export: v_qlib_daily + EGX30 -> data/qlib/egx, instruments/egx100.txt from the
EGX100 membership periods (survivorship-bias free).
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from egx_mi.config import ROOT, SETTINGS, path

DATA_ROOT = ROOT / "data"
MARKER = ".egx_qlib_export"              # written into every folder this module creates
QLIB_PARTS = {"calendars", "features", "instruments", MARKER}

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
SELECT symbol, company_id, date, {', '.join(POC_FIELDS)}
FROM v_qlib_daily
WHERE company_id = ANY(%(company_ids)s)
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

CALENDAR_SQL = """
SELECT trade_date AS date FROM trading_calendar
WHERE trade_date BETWEEN %(warmup_start)s AND %(end)s ORDER BY trade_date
"""

# Opens the finished provider with Qlib in a separate process (clean Qlib state).
QLIB_CHECK = """
import sys, qlib
from qlib.constant import REG_CN
from qlib.data import D
qlib.init(provider_uri=sys.argv[1], region=REG_CN, kernels=1)
cal = D.calendar(freq="day")
inst = sorted(D.list_instruments(D.instruments(sys.argv[2]), as_list=True))
close = D.features(inst[:1], ["$close"], start_time=cal[0], end_time=cal[-1])
print("QLIB_CHECK", len(cal), cal[0].date(), cal[-1].date(), len(close), ",".join(inst))
"""


class ExportError(SystemExit):
    """Stops the export with a message; nothing outside .partial folders has been changed."""


# ---------------------------------------------------------------------------
# Read (PostgreSQL, read-only)
# ---------------------------------------------------------------------------
def read_sql_readonly(query, params=None):
    from egx_mi.db import connect

    with connect() as conn:
        conn.read_only = True              # the exporter can never write to PostgreSQL
        with conn.cursor() as cur:
            cur.execute(query, params)
            cols = [c.name for c in cur.description]
            return pd.DataFrame(cur.fetchall(), columns=cols)


# ---------------------------------------------------------------------------
# Prepare and check the data (no filling, no invented values)
# ---------------------------------------------------------------------------
def to_export_frame(df, fields):
    """Decimal -> float64, date -> YYYY-MM-DD, sorted by symbol and date."""
    out = df.copy()
    out["symbol"] = out["symbol"].astype(str)
    out["date"] = pd.to_datetime(out["date"]).dt.strftime("%Y-%m-%d")
    for f in fields:
        out[f] = out[f].astype("float64")
    return out.sort_values(["symbol", "date"], kind="stable").reset_index(drop=True)


def check_unique(df):
    dup = df[df.duplicated(["symbol", "date"], keep=False)]
    if not dup.empty:
        raise ExportError(f"Duplicate symbol-date rows: {dup[['symbol', 'date']].drop_duplicates().values.tolist()[:10]}")


def validate_poc(stocks, index, calendar, poc, benchmark):
    """Every check from the approved POC spec. Returns one summary row per symbol."""
    expected = {s.upper(): cid for s, cid in poc["companies"].items()}
    found = stocks[["symbol", "company_id"]].drop_duplicates()
    found = dict(zip(found["symbol"].str.upper(), found["company_id"]))
    if found != expected:
        missing = sorted(set(expected.items()) - set(found.items()))
        extra = sorted(set(found.items()) - set(expected.items()))
        raise ExportError(f"POC universe mismatch. Missing: {missing}. Unexpected: {extra}")
    if benchmark.upper() in expected:
        raise ExportError(f"Benchmark {benchmark} must not be a POC stock")

    check_unique(stocks)
    check_unique(index)
    values = stocks[POC_FIELDS]
    if values.isna().any().any():
        bad = stocks[values.isna().any(axis=1)][["symbol", "date"]].values.tolist()[:10]
        raise ExportError(f"Missing price values (not filled): {bad}")
    if (stocks["close"] <= 0).any() or (stocks["high"] < stocks["low"]).any():
        raise ExportError("Invalid prices: close <= 0 or high < low")

    cal = pd.Index(calendar)
    start, end = poc["start"], poc["end"]
    want_warm, want_eval = cal[cal < start], cal[(cal >= start) & (cal <= end)]
    if len(want_warm) != poc["warmup_days"] or len(want_eval) != poc["eval_days"]:
        raise ExportError(f"trading_calendar has {len(want_warm)} warm-up / {len(want_eval)} evaluation days, "
                          f"expected {poc['warmup_days']} / {poc['eval_days']}")

    rows = []
    for sym, g in stocks.groupby("symbol"):
        dates = pd.Index(g["date"])
        warm, ev = dates[dates < start], dates[dates >= start]
        problems = []
        if not warm.equals(want_warm):
            problems.append(f"warm-up {len(warm)}/{len(want_warm)}, missing {list(want_warm.difference(warm))[:5]}")
        if not ev.equals(want_eval):
            problems.append(f"evaluation {len(ev)}/{len(want_eval)}, missing {list(want_eval.difference(ev))[:5]}")
        if problems:
            raise ExportError(f"{sym}: " + "; ".join(problems))
        rows.append({"symbol": sym, "company_id": g["company_id"].iloc[0], "warmup_days": len(warm),
                     "eval_days": len(ev), "first_date": dates[0], "first_eval": ev[0], "last_date": dates[-1]})

    idx_dates = pd.Index(index["date"])
    if not idx_dates.equals(want_eval):
        raise ExportError(f"{benchmark}: {len(idx_dates)} rows, expected the {len(want_eval)} evaluation days")
    if index[POC_FIELDS].isna().any().any():
        raise ExportError(f"{benchmark}: missing values")
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Output folders: never delete anything that is not a previous export
# ---------------------------------------------------------------------------
def looks_like_export(folder, kind):
    entries = list(folder.iterdir())
    if kind == "csv":
        return all(e.is_file() and (e.suffix == ".csv" or e.name == MARKER) for e in entries)
    return {e.name for e in entries} <= QLIB_PARTS


def check_target(target, kind, overwrite, allowed_root=DATA_ROOT):
    """Refuse unsafe targets before any work is done."""
    target = Path(target).resolve()
    if Path(allowed_root).resolve() not in target.parents:
        raise ExportError(f"Output folder must be inside {allowed_root}: {target}")
    if target.exists() and any(target.iterdir()):
        if not overwrite:
            raise ExportError(f"{target} already exists. Nothing was changed; "
                              f"re-run with --overwrite to replace it.")
        if not looks_like_export(target, kind):
            raise ExportError(f"{target} contains files that are not a {kind} export. "
                              f"Nothing was changed; move or delete it yourself.")
    return target


def new_partial(target, kind):
    partial = target.with_name(target.name + ".partial")
    if partial.exists():                   # left by an earlier failed run of this exporter
        if not looks_like_export(partial, kind):
            raise ExportError(f"{partial} exists and is not an export; move or delete it yourself.")
        shutil.rmtree(partial)
    partial.mkdir(parents=True)
    (partial / MARKER).write_text("created by egx_mi.features.qlib_export\n", encoding="utf-8")
    return partial


def swap_in(partial, target):
    """Replace target by the checked partial folder; the old export is removed last."""
    old = target.with_name(target.name + ".old")
    if old.exists():
        shutil.rmtree(old)
    if target.exists():
        target.rename(old)
    partial.rename(target)
    if old.exists():
        shutil.rmtree(old)


# ---------------------------------------------------------------------------
# Write
# ---------------------------------------------------------------------------
def write_symbol_csvs(df, out_dir, fields=FIELDS):
    """One CSV per symbol (symbol, date, fields), then read back and checked."""
    check_unique(df)
    columns = ["symbol", "date"] + fields
    for sym, g in df.groupby("symbol"):
        g[columns].to_csv(out_dir / f"{sym}.csv", index=False)   # shortest exact float text
    for sym, g in df.groupby("symbol"):
        back = pd.read_csv(out_dir / f"{sym}.csv")
        if list(back.columns) != columns or len(back) != len(g):
            raise ExportError(f"{sym}.csv: wrong columns or row count after writing")
        if not (back["date"].is_monotonic_increasing and back["date"].is_unique):
            raise ExportError(f"{sym}.csv: dates not sorted and unique")
        if not all(pd.api.types.is_float_dtype(back[f]) or pd.api.types.is_integer_dtype(back[f]) for f in fields):
            raise ExportError(f"{sym}.csv: non-numeric field")
    return df["symbol"].nunique()


def write_instruments(membership, qlib_dir, name):
    inst = qlib_dir / "instruments"
    inst.mkdir(parents=True, exist_ok=True)
    m = merge_ranges(membership)
    with open(inst / f"{name.lower()}.txt", "w", encoding="utf-8") as f:
        f.writelines(f"{r.symbol.upper()}\t{r.start_date:%Y-%m-%d}\t{r.end_date:%Y-%m-%d}\n"
                     for r in m.itertuples())
    return len(m)


def write_poc_instruments(symbols, qlib_dir, name, start, end):
    """The POC symbols, each from poc.start to poc.end: warm-up days are never samples."""
    inst = qlib_dir / "instruments"
    inst.mkdir(parents=True, exist_ok=True)
    with open(inst / f"{name}.txt", "w", encoding="utf-8") as f:
        f.writelines(f"{sym.upper()}\t{start}\t{end}\n" for sym in sorted(symbols))
    return len(symbols)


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


def run_dump_bin(dump_bin, csv_dir, qlib_dir, fields):
    dump_bin = Path(dump_bin)
    if not dump_bin.is_file():
        raise ExportError(f"dump_bin.py not found: {dump_bin}")
    cmd = [sys.executable, str(dump_bin), "dump_all",
           "--data_path", str(csv_dir), "--qlib_dir", str(qlib_dir),
           "--include_fields", ",".join(fields),
           "--date_field_name", "date", "--symbol_field_name", "symbol",
           "--max_workers", "1"]          # the default (16 processes) hangs on Windows
    print("Running:", " ".join(cmd))
    result = subprocess.run(cmd, check=False)          # exit code checked below
    if result.returncode != 0:
        raise ExportError(f"dump_bin.py failed (exit code {result.returncode})")


# ---------------------------------------------------------------------------
# Check the built provider before accepting it
# ---------------------------------------------------------------------------
def validate_provider(qlib_dir, df, fields, instruments, expected_symbols):
    """Files: calendar = all CSV dates; every bin equals its CSV column.
    Qlib: the provider opens, the calendar and the instrument list are as expected."""
    calendar = pd.read_csv(qlib_dir / "calendars" / "day.txt", header=None)[0].tolist()
    if calendar != sorted(set(df["date"])):
        raise ExportError("Qlib calendar does not match the exported dates")
    for sym, g in df.groupby("symbol"):
        for f in fields:
            b = np.fromfile(qlib_dir / "features" / sym.lower() / f"{f}.day.bin", dtype="<f")
            start, vals = int(b[0]), b[1:]
            if calendar[start:start + len(vals)] != g["date"].tolist():
                raise ExportError(f"{sym}/{f}: dates in the bin do not match the CSV")
            if not np.allclose(vals, g[f].to_numpy("float32"), equal_nan=True, rtol=1e-6):
                raise ExportError(f"{sym}/{f}: values in the bin do not match the CSV")

    out = subprocess.run([sys.executable, "-c", QLIB_CHECK, str(qlib_dir), instruments],
                         capture_output=True, text=True, check=False)
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("QLIB_CHECK")), None)
    if out.returncode != 0 or line is None:
        raise ExportError(f"Qlib could not open the provider:\n{out.stderr[-2000:]}")
    _, n_cal, first, last, n_close, symbols = line.split(" ")
    if int(n_cal) != len(calendar) or int(n_close) == 0:
        raise ExportError(f"Qlib sees {n_cal} calendar days / {n_close} rows, expected {len(calendar)}")
    if sorted(symbols.split(",")) != sorted(s.upper() for s in expected_symbols):
        raise ExportError(f"Qlib instruments '{instruments}' = {symbols}, expected {sorted(expected_symbols)}")
    return {"calendar_days": int(n_cal), "first": first, "last": last}


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------
def build(df, fields, csv_target, qlib_target, dump_bin, write_inst, inst_name, expected_symbols):
    """CSV (+ Qlib provider) into .partial folders, check, then swap in. Returns a status dict."""
    status = {"csv": "not written", "qlib": "not built (CSV only)"}
    csv_partial = qlib_partial = None
    try:
        csv_partial = new_partial(csv_target, "csv")
        n = write_symbol_csvs(df, csv_partial, fields)
        if dump_bin:
            qlib_partial = new_partial(qlib_target, "qlib")
            run_dump_bin(dump_bin, csv_partial, qlib_partial, fields)
            write_inst(qlib_partial)
            info = validate_provider(qlib_partial, df, fields, inst_name, expected_symbols)
        swap_in(csv_partial, csv_target)
        status["csv"] = f"OK: {n} symbol CSVs in {csv_target}"
        if dump_bin:
            swap_in(qlib_partial, qlib_target)
            status["qlib"] = (f"OK: {qlib_target} opened by Qlib; calendar {info['calendar_days']} days "
                              f"({info['first']} .. {info['last']}); instruments '{inst_name}' verified")
    except BaseException:
        for p in (csv_partial, qlib_partial):
            if p is not None and p.exists():
                shutil.rmtree(p)
        print("Export FAILED: previous export left unchanged.", file=sys.stderr)
        raise
    return status


def export_poc(dump_bin, overwrite, csv_dir=None, qlib_dir=None):
    poc = SETTINGS["poc"]
    bench = SETTINGS["market"]["benchmark"]
    csv_target = check_target(csv_dir or path("qlib_csv_poc"), "csv", overwrite)
    qlib_target = check_target(qlib_dir or path("qlib_data_poc"), "qlib", overwrite) if dump_bin else None

    params = {"warmup_start": poc["warmup_start"], "end": poc["end"]}
    stocks = read_sql_readonly(POC_STOCKS_SQL, {**params, "company_ids": list(poc["companies"].values())})
    index = read_sql_readonly(POC_INDEX_SQL, {**params, "code": bench})
    calendar = pd.to_datetime(read_sql_readonly(CALENDAR_SQL, params)["date"]).dt.strftime("%Y-%m-%d")

    stocks = to_export_frame(stocks, POC_FIELDS)
    index = to_export_frame(index, POC_FIELDS)
    summary = validate_poc(stocks, index, calendar.tolist(), poc, bench)
    print(summary.to_string(index=False))
    print(f"{bench}: {len(index)} rows, {index['date'].iloc[0]} .. {index['date'].iloc[-1]} (benchmark, not in "
          f"{poc['instruments']})")

    df = pd.concat([stocks.drop(columns="company_id"), index], ignore_index=True)
    symbols = sorted(stocks["symbol"].unique())
    status = build(df, POC_FIELDS, csv_target, qlib_target, dump_bin,
                   lambda q: write_poc_instruments(symbols, q, poc["instruments"], poc["start"], poc["end"]),
                   poc["instruments"], symbols)
    print(f"CSV export : {status['csv']}\nQlib build : {status['qlib']}")


def export_full(dump_bin, overwrite, csv_dir=None, qlib_dir=None):
    bench = SETTINGS["market"]["benchmark"]
    universe = SETTINGS["market"]["universe"]
    csv_target = check_target(csv_dir or path("qlib_csv"), "csv", overwrite)
    qlib_target = check_target(qlib_dir or path("qlib_data"), "qlib", overwrite) if dump_bin else None

    stocks = to_export_frame(read_sql_readonly(STOCKS_SQL), FIELDS)
    index = to_export_frame(read_sql_readonly(INDEX_SQL, {"code": bench}), FIELDS)
    membership = read_sql_readonly(MEMBERSHIP_SQL, {"universe": universe})
    df = pd.concat([stocks, index], ignore_index=True)
    members = sorted(merge_ranges(membership)["symbol"].str.upper().unique())

    status = build(df, FIELDS, csv_target, qlib_target, dump_bin,
                   lambda q: write_instruments(membership, q, universe),
                   universe.lower(), members)
    print(f"CSV export : {status['csv']}\nQlib build : {status['qlib']}")


def main():
    ap = argparse.ArgumentParser(description="Export PostgreSQL prices to Qlib")
    ap.add_argument("--dump-bin", nargs="?", const="__settings__",
                    help="build the Qlib provider: paths.dump_bin from settings, or the given path")
    ap.add_argument("--poc", action="store_true", help="export the 15-company POC (quant only)")
    ap.add_argument("--overwrite", action="store_true", help="replace an existing export")
    ap.add_argument("--csv-dir", type=Path, help="CSV output folder (inside data/)")
    ap.add_argument("--qlib-dir", type=Path, help="Qlib provider folder (inside data/)")
    args = ap.parse_args()

    dump_bin = None
    if args.dump_bin:
        dump_bin = path("dump_bin") if args.dump_bin == "__settings__" else Path(args.dump_bin)

    export = export_poc if args.poc else export_full
    export(dump_bin, args.overwrite, args.csv_dir, args.qlib_dir)


if __name__ == "__main__":
    main()
