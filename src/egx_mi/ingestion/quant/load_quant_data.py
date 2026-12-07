"""
Load the EGX100 stock prices + EGX30 index into PostgreSQL.

Usage (from the project root, after `pip install -e .`)
-----
    python -m egx_mi.ingestion.quant.load_quant_data

Defaults come from config/settings.yaml and .env:
    data folder : data/raw/quant   (must contain stock_prices/ and EGX30_INDEX/)
    database    : PG_DSN in .env

Options:
    --data-dir PATH   use another data folder
    --csv-only        write cleaned tables to data/interim/clean_quant/ instead of loading
    --replace         reload into a database that already has the quant data: in ONE transaction,
                      empty the quantitative tables, load again and re-apply db/queries/corrections.sql.
                      News, sentiment and prediction rows that reference companies would be deleted with
                      them, so it refuses when any exist, unless you also pass --confirm-delete-dependent.
"""
import argparse
import io
import re

import numpy as np
import pandas as pd

ARABIC = re.compile(r"[؀-ۿ]")
ID_WITH_ISIN = re.compile(r"^EGXCO_(EGS[0-9A-Z]{9})$")
from egx_mi.config import ROOT, SETTINGS, path, pg_dsn
from egx_mi.ingestion.quant.raw_inputs import index_file, pending_files, period_manifest_file, stock_price_files

JUMP_THRESHOLD = SETTINGS["data_quality"]["jump_threshold"]            # consecutive-day move -> manual review
MAX_NORMAL_GAP_DAYS = SETTINGS["data_quality"]["max_normal_gap_days"]  # longer gap = series restart
PERIOD_FROM_FOLDER = re.compile(r"^(.+?_\d{4})_\d{4}-\d{2}-\d{2}_to_")   # folder name -> 'Post_Feb_2024'


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------
def read_stock_files(data_dir):
    # File lists come from raw_inputs (sorted, LEGACY folder skipped) so they match db/data_manifest.csv.
    frames = []
    for f in stock_price_files(data_dir):
        d = pd.read_csv(f, encoding="utf-8-sig", dtype=str)
        d["period_name"] = PERIOD_FROM_FOLDER.match(f.parent.name).group(1)
        frames.append(d)
    prices = pd.concat(frames, ignore_index=True)

    pending = []
    for f in pending_files(data_dir):
        d = pd.read_csv(f, encoding="utf-8-sig", dtype=str)
        d["period_name"] = PERIOD_FROM_FOLDER.match(f.parent.name).group(1)
        pending.append(d)
    pending = pd.concat(pending, ignore_index=True) if pending else pd.DataFrame()

    manifest = pd.read_csv(period_manifest_file(data_dir), encoding="utf-8-sig")
    return prices, pending, manifest


def to_num(df, cols):
    for c in cols:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


# ---------------------------------------------------------------------------
# Clean
# ---------------------------------------------------------------------------
def clean_prices(prices, pending):
    prices = prices.copy()
    prices["is_pending"] = False
    if len(pending):
        p = pending.copy()
        p["is_pending"] = True
        prices = pd.concat([prices, p[[c for c in prices.columns if c in p.columns]]], ignore_index=True)

    prices = to_num(prices, ["open", "high", "low", "close", "volume"])
    prices["trade_date"] = pd.to_datetime(prices["date"]).dt.date

    # Repair rows with a missing company id (upstream bug: 'isin' column holds a Python repr)
    ticker_to_id = (prices.dropna(subset=["canonical_company_id"])
                          .groupby("ticker")["canonical_company_id"].agg(lambda s: s.mode()[0]))
    missing = prices["canonical_company_id"].isna()
    prices.loc[missing, "canonical_company_id"] = prices.loc[missing, "ticker"].map(ticker_to_id)
    prices = prices.dropna(subset=["canonical_company_id"])
    prices["company_id"] = prices["canonical_company_id"]

    # Normalise provider names
    prices["source_name"] = (prices["source_provider"].fillna(prices.get("source"))
                             .replace({"EGX_MCP": "EGX MCP", "github_egx_data": "GitHub egx-data (ICE; adjustment basis unverified)",
                                       "tradingview": "TradingView"}))

    # ---- quality flags -------------------------------------------------
    flags = pd.DataFrame(index=prices.index)
    o = prices["open"].fillna(prices["close"])
    flags["INVALID_OHLC_RANGE"] = ((prices["high"] < np.maximum(o, prices["close"]) - 1e-9) |
                                   (prices["low"] > np.minimum(o, prices["close"]) + 1e-9) |
                                   (prices["high"] < prices["low"]))
    flags["MISSING_OPEN"] = prices["open"].isna()
    flags["ZERO_VOLUME"] = prices["volume"] == 0
    flags["PENDING_BASIS"] = prices["is_pending"]

    main = prices[~prices["is_pending"]].sort_values(["company_id", "trade_date"])
    prev_close = main.groupby("company_id")["close"].shift()
    prev_date = main.groupby("company_id")["trade_date"].shift()
    ret = main["close"] / prev_close - 1
    gap_days = (pd.to_datetime(main["trade_date"]) - pd.to_datetime(prev_date)).dt.days
    # stock left EGX100 and came back: history restarts, never compute returns/features across this row
    restart = gap_days > MAX_NORMAL_GAP_DAYS
    # huge move between two consecutive trading days: corporate action (split/bonus) or data error -> review
    jump = (~restart) & prev_close.notna() & (ret.abs() > JUMP_THRESHOLD)
    flags["SERIES_RESTART"] = False
    flags.loc[restart[restart].index, "SERIES_RESTART"] = True
    flags["PRICE_JUMP_REVIEW"] = False
    flags.loc[jump[jump].index, "PRICE_JUMP_REVIEW"] = True

    prices["quality_flag"] = flags.apply(lambda r: "|".join(c for c in flags.columns if r[c]) or "OK", axis=1)
    prices["price_basis"] = np.where(prices["is_pending"] |
                                     prices["source_name"].fillna("").str.contains("unverified"),
                                     "unverified", "unknown")
    prices["is_usable"] = ~prices["is_pending"]

    dups = prices.duplicated(["company_id", "trade_date"], keep="first")
    if dups.any():
        print(f"  dropping {dups.sum()} duplicate (company, date) rows")
        prices = prices[~dups]
    return prices


def build_companies(prices):
    rows, aliases = [], []
    for cid, g in prices.groupby("company_id"):
        names = g["company_name"].dropna()
        ar = names[names.str.contains(ARABIC)]
        en = names[~names.str.contains(ARABIC)]
        m = ID_WITH_ISIN.match(cid)
        rows.append({"company_id": cid,
                     "isin": m.group(1) if m else None,
                     "name_en": en.mode()[0] if len(en) else None,
                     "name_ar": ar.mode()[0] if len(ar) else None})
        for t, tg in g.groupby("ticker"):
            aliases.append((cid, "ticker", t, tg["trade_date"].min(), tg["trade_date"].max()))
        for col, typ in [("reuters_ticker", "reuters_ticker"), ("source_symbol", "source_symbol")]:
            for v in g[col].dropna().unique():
                aliases.append((cid, typ, v, None, None))
        for v in ar.unique():
            aliases.append((cid, "name_ar", v, None, None))
        for v in en.unique():
            aliases.append((cid, "name_en", v, None, None))
    companies = pd.DataFrame(rows)
    aliases = (pd.DataFrame(aliases, columns=["company_id", "alias_type", "alias", "valid_from", "valid_to"])
                 .drop_duplicates(["company_id", "alias_type", "alias"]))
    return companies, aliases


def build_periods(manifest, prices):
    periods = manifest.rename(columns={"period": "period_name"})[["period_name", "start_date", "end_date", "constituent_count"]].copy()
    periods.insert(0, "period_id", range(1, len(periods) + 1))
    periods.insert(1, "index_code", "EGX100")
    pid = dict(zip(periods["period_name"], periods["period_id"]))

    main = prices[~prices["is_pending"]]
    cons = (main.groupby(["period_name", "company_id"])["ticker"]
                .agg(lambda s: s.mode()[0]).reset_index(name="ticker_at_period"))
    cons["period_id"] = cons["period_name"].map(pid)
    cons["has_prices"] = True
    return periods, cons[["period_id", "company_id", "ticker_at_period", "has_prices"]]


def parse_volume(v):
    if pd.isna(v):
        return None
    v = str(v).strip().replace(",", "")
    mult = {"K": 1e3, "M": 1e6, "B": 1e9}.get(v[-1:].upper())
    return float(v[:-1]) * mult if mult else float(v)


def clean_index(data_dir):
    d = pd.read_csv(index_file(data_dir), encoding="utf-8-sig", dtype=str)
    num = lambda s: pd.to_numeric(s.str.replace(",", "", regex=False), errors="coerce")
    return pd.DataFrame({
        "index_code": "EGX30",
        "trade_date": pd.to_datetime(d["date"]).dt.date,
        "open": num(d["Open"]), "high": num(d["High"]), "low": num(d["Low"]),
        "close": num(d["Price"]),
        "volume": d["Vol."].map(parse_volume),
        "change_pct": num(d["Change %"].str.replace("%", "", regex=False)),
        "quality_flag": d["quality_flag"].fillna("OK"),
    })


# ---------------------------------------------------------------------------
# Assemble all tables (order = load order, respects foreign keys)
# ---------------------------------------------------------------------------
def build_tables(data_dir):
    print("Reading files ...")
    raw, pending, manifest = read_stock_files(data_dir)
    prices = clean_prices(raw, pending)
    companies, aliases = build_companies(prices)
    periods, constituents = build_periods(manifest, prices)
    index = clean_index(data_dir)

    sources = pd.DataFrame({"source_name": sorted(prices["source_name"].dropna().unique())})
    sources.insert(0, "source_id", range(1, len(sources) + 1))
    prices["source_id"] = prices["source_name"].map(dict(zip(sources["source_name"], sources["source_id"]))).astype("Int64")

    calendar = pd.DataFrame({"trade_date": sorted(set(prices["trade_date"]) | set(index["trade_date"]))})

    stock = prices[["company_id", "trade_date", "ticker", "open", "high", "low", "close", "volume",
                    "source_id", "price_basis", "quality_flag", "is_usable"]]

    return {
        "data_sources": sources,
        "companies": companies,
        "company_aliases": aliases,
        "index_periods": periods,
        "index_constituents": constituents,
        "trading_calendar": calendar,
        "stock_prices_daily": stock,
        "index_prices_daily": index,
    }


def report(tables):
    s = tables["stock_prices_daily"]
    print("\nLoaded rows:")
    for name, df in tables.items():
        print(f"  {name:<22} {len(df):>8,}")
    print("\nStock price quality flags:")
    flags = s["quality_flag"].str.split("|").explode().value_counts()
    for k, v in flags.items():
        print(f"  {k:<22} {v:>8,}")
    print(f"  rows usable for modelling: {s['is_usable'].sum():,} / {len(s):,}")
    print("\nEGX30 quality flags:", tables["index_prices_daily"]["quality_flag"].value_counts().to_dict())


# ---------------------------------------------------------------------------
# Load
# ---------------------------------------------------------------------------
CORRECTIONS = ROOT / "db" / "queries" / "corrections.sql"
# Emptied by --replace: everything the loader writes, plus corporate_actions (filled only by corrections.sql).
QUANT_TABLES = ["data_sources", "companies", "company_aliases", "index_periods", "index_constituents",
                "trading_calendar", "stock_prices_daily", "corporate_actions", "index_prices_daily"]

# Every table that (directly or through another table) references a quant table but is not one itself,
# e.g. article_companies -> companies, article_sentiment -> article_companies, predictions -> companies.
# Found from the live foreign keys, so a table added by a future migration is covered automatically.
DEPENDENT_TABLES_SQL = """
WITH RECURSIVE dep(tbl) AS (
    SELECT c.conrelid::regclass::text FROM pg_constraint c
    WHERE c.contype = 'f' AND c.confrelid::regclass::text = ANY(%(quant)s)
  UNION
    SELECT c.conrelid::regclass::text FROM pg_constraint c JOIN dep ON c.confrelid::regclass::text = dep.tbl
    WHERE c.contype = 'f'
)
SELECT tbl FROM dep WHERE tbl <> ALL(%(quant)s) ORDER BY tbl"""


def empty_quant_tables(cur, confirm_delete_dependent):
    """Inside the caller's transaction: TRUNCATE the quant tables (after checking what would go with them)."""
    cur.execute(DEPENDENT_TABLES_SQL, {"quant": QUANT_TABLES})
    dependent = {}
    for (t,) in cur.fetchall():
        cur.execute(f"SELECT count(*) FROM {t}")
        dependent[t] = cur.fetchone()[0]
    in_use = {t: n for t, n in dependent.items() if n}
    if in_use:
        listing = ", ".join(f"{t} ({n:,} rows)" for t, n in in_use.items())
        if not confirm_delete_dependent:
            raise SystemExit(f"Refusing to --replace: these rows reference the companies and would be DELETED: "
                             f"{listing}. Back up first (scripts/backup_db.ps1), then re-run with "
                             f"--replace --confirm-delete-dependent if you really mean it. Nothing was changed.")
        print(f"  --confirm-delete-dependent: also deleting {listing}")
    # RESTART IDENTITY: serial ids (company_aliases.alias_id ...) start from 1 again, exactly like a fresh load.
    # CASCADE: required because other tables have foreign keys to these (checked above).
    cur.execute(f"TRUNCATE {', '.join(QUANT_TABLES)} RESTART IDENTITY CASCADE")
    print(f"  emptied {len(QUANT_TABLES)} quant tables" + (f" + {len(dependent)} dependent tables ({sum(dependent.values()):,} rows)" if dependent else ""))


def copy_into_postgres(tables, dsn, replace=False, confirm_delete_dependent=False):
    """Load all tables in one transaction. With replace=True: empty first, re-apply corrections.sql after."""
    import psycopg
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:   # one transaction: commit at the end, rollback on any error
        if replace:
            empty_quant_tables(cur, confirm_delete_dependent)
        for name, df in tables.items():
            cur.execute(f"SELECT count(*) FROM {name}")
            if cur.fetchone()[0]:
                raise SystemExit(f"Table {name} already has data. To reload, use --replace, or reset the "
                                 "database first (see README: 'Reset the database').")
            buf = io.StringIO()
            df.to_csv(buf, index=False)
            buf.seek(0)
            cols = ", ".join(df.columns)
            with cur.copy(f"COPY {name} ({cols}) FROM STDIN WITH (FORMAT csv, HEADER true)") as cp:
                cp.write(buf.read())
            print(f"  loaded {name}")
        # keep SERIAL counters in sync after inserting explicit ids
        for tbl, col in [("data_sources", "source_id"), ("index_periods", "period_id")]:
            cur.execute(f"SELECT setval(pg_get_serial_sequence('{tbl}','{col}'), (SELECT max({col}) FROM {tbl}))")
        if replace:
            cur.execute(CORRECTIONS.read_text(encoding="utf-8"))
            print(f"  re-applied {CORRECTIONS.relative_to(ROOT).as_posix()}")
        conn.commit()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=str(path("raw_quant")))
    ap.add_argument("--csv-only", action="store_true", help="write cleaned tables to data/interim/clean_quant")
    ap.add_argument("--replace", action="store_true",
                    help="empty the quant tables, reload and re-apply corrections.sql, all in one transaction")
    ap.add_argument("--confirm-delete-dependent", action="store_true",
                    help="with --replace: also delete news/sentiment/prediction rows that reference companies")
    args = ap.parse_args()
    if args.confirm_delete_dependent and not args.replace:
        ap.error("--confirm-delete-dependent only makes sense with --replace")

    tables = build_tables(args.data_dir)
    report(tables)

    if args.csv_only:
        out = path("raw_quant").parents[1] / "interim" / "clean_quant"
        out.mkdir(parents=True, exist_ok=True)
        for name, df in tables.items():
            df.to_csv(out / f"{name}.csv", index=False)
        print(f"\nWrote {out}")
        return

    print("\nReplacing the quant data in PostgreSQL (one transaction) ..." if args.replace
          else "\nLoading into PostgreSQL ...")
    copy_into_postgres(tables, pg_dsn(), replace=args.replace, confirm_delete_dependent=args.confirm_delete_dependent)
    print("Done." + (" Now run .\\scripts\\verify_db.ps1" if args.replace else ""))


if __name__ == "__main__":
    main()
