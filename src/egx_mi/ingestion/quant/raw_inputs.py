"""
Exactly which raw files the quant loader reads, and a manifest that locks them.

The loader (load_quant_data.py) uses input_files() to find its inputs, so the manifest and the
loader can never disagree. Files are always returned SORTED: plain glob order differs between
Windows, macOS and Linux, and the order decides which duplicate row the loader keeps.

Usage (from the project root):
    python -m egx_mi.ingestion.quant.raw_inputs --check     compare data/raw/quant to db/data_manifest.csv
    python -m egx_mi.ingestion.quant.raw_inputs --write     rewrite the manifest (only when the raw data
                                                            deliberately changes; commit it in the same PR)
"""
import argparse
import csv
import hashlib
import sys
from pathlib import Path

from egx_mi.config import ROOT, path

MANIFEST = ROOT / "db" / "data_manifest.csv"
STOCK_BASE = Path("stock_prices") / "by_period"


def stock_price_files(data_dir):
    """Per-period daily price files. The LEGACY_SINGLE_DATE folder is a rounded one-day duplicate: skipped."""
    base = Path(data_dir) / STOCK_BASE
    return sorted(p for p in base.glob("*/daily_stock_prices.csv") if "LEGACY" not in p.parent.name)


def pending_files(data_dir):
    """Supplemental rows whose price basis (raw / adjusted) is not yet confirmed."""
    return sorted((Path(data_dir) / STOCK_BASE).glob("*/supplemental_price_basis_pending.csv"))


def period_manifest_file(data_dir):
    return Path(data_dir) / STOCK_BASE / "period_manifest.csv"


def index_file(data_dir):
    return Path(data_dir) / "EGX30_INDEX" / "EGX30_all_daily.csv"


def input_files(data_dir):
    """Every file the loader reads, as absolute paths, sorted by relative path."""
    files = (stock_price_files(data_dir) + pending_files(data_dir)
             + [period_manifest_file(data_dir), index_file(data_dir)])
    return sorted(files, key=lambda p: rel(p, data_dir))


def rel(p, data_dir):
    return Path(p).relative_to(data_dir).as_posix()


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_manifest(data_dir, out=MANIFEST):
    rows = [(rel(p, data_dir), p.stat().st_size, sha256(p)) for p in input_files(data_dir)]
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["path", "size_bytes", "sha256"])
        w.writerows(rows)
    print(f"Wrote {out.relative_to(ROOT).as_posix()}: {len(rows)} files, {sum(r[1] for r in rows):,} bytes")


def check(data_dir, manifest=MANIFEST):
    """Return a list of problems (empty = data matches the manifest)."""
    data_dir = Path(data_dir)
    with open(manifest, newline="", encoding="utf-8") as f:
        expected = {r["path"]: r for r in csv.DictReader(f)}
    # 'extra' = a file the loader WOULD read (matches its patterns) that is not in the manifest,
    # e.g. a new period folder. Other files in data/raw/quant are never read, so they do not matter.
    found = {rel(p, data_dir): p for p in input_files(data_dir) if p.exists()}

    problems = []
    for rp in sorted(set(expected) - set(found)):
        problems.append(("MISSING", rp, "listed in the manifest but not found"))
    for rp in sorted(set(found) - set(expected)):
        problems.append(("EXTRA", rp, "the loader would read it, but it is not in the manifest"))
    for rp in sorted(set(expected) & set(found)):
        p, e = found[rp], expected[rp]
        size = p.stat().st_size
        if size != int(e["size_bytes"]):
            problems.append(("CHANGED", rp, f"size {size:,} bytes, expected {int(e['size_bytes']):,}"))
        elif sha256(p) != e["sha256"]:
            problems.append(("CHANGED", rp, "same size but different content (SHA-256 differs)"))
    return problems, len(expected)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default=str(path("raw_quant")))
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--write", action="store_true")
    args = ap.parse_args()

    data_dir = Path(args.data_dir).resolve()
    if args.write:
        write_manifest(data_dir)
        return
    if not data_dir.is_dir():
        sys.exit(f"FAIL: {data_dir} does not exist. Unzip the data first (docs/team_data_setup.md).")
    problems, n = check(data_dir)
    if problems:
        for kind, rp, why in problems:
            print(f"  {kind:<8} {rp}  ({why})")
        sys.exit(f"FAIL: {len(problems)} problem(s) in {data_dir} compared with db/data_manifest.csv")
    print(f"OK: all {n} input files match db/data_manifest.csv (path, size, SHA-256)")


if __name__ == "__main__":
    main()
