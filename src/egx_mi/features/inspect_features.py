"""
End-to-end check of the Modified Alpha158 (Alpha158EGX) features for one POC stock.

    python -m egx_mi.features.inspect_features ABUK

Reads the POC Qlib provider (data/qlib/egx_poc), keeps the stock's poc15 span
(poc.start .. poc.end), so the Apr-Jul 2021 warm-up days feed the rolling windows but are
not rows of the output. Values are raw: undefined results stay NaN (no filling).

Writes data/interim/qlib_inspection/<SYMBOL>_ModifiedAlpha158.csv and a report
(<SYMBOL>_ModifiedAlpha158_report.md) next to it, and prints the report.
"""
import argparse
import re

import pandas as pd

from egx_mi.config import ROOT, SETTINGS, path

OUT_DIR = ROOT / "data" / "interim" / "qlib_inspection"


def load_symbol_features(symbol):
    import qlib
    from qlib.constant import REG_CN

    qlib.init(provider_uri=str(path("qlib_data_poc")), region=REG_CN, kernels=1)
    from qlib.data import D
    from qlib.data.filter import NameDFilter

    from egx_mi.features.handlers import Alpha158EGX

    poc = SETTINGS["poc"]
    market = D.instruments(poc["instruments"], filter_pipe=[NameDFilter(name_rule_re=f"^{symbol}$")])
    handler = Alpha158EGX(
        instruments=market,
        start_time=poc["start"], end_time=poc["end"],
        fit_start_time=poc["start"], fit_end_time=poc["end"],
        infer_processors=[], learn_processors=[],          # raw values, NaN kept
    )
    features = handler.fetch(col_set="feature")
    names = handler.get_feature_config()[1]
    # Raw closes including the warm-up, to show what the 60-day window reached back to.
    close = D.features([symbol], ["$close"], start_time=poc["warmup_start"], end_time=poc["end"])
    return features, names, close.xs(symbol, level="instrument")["$close"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("symbol", nargs="?", default="ABUK")
    symbol = ap.parse_args().symbol.upper()
    poc = SETTINGS["poc"]
    start, end = pd.Timestamp(poc["start"]), pd.Timestamp(poc["end"])

    features, names, close = load_symbol_features(symbol)
    df = features.xs(symbol, level="instrument").sort_index()
    df.index.name = "date"

    # --- checks -------------------------------------------------------------
    rolling = names[12:]
    windows = sorted({int(re.search(r"(\d+)$", n).group(1)) for n in rolling})
    warmup_days = close.index[close.index < start]
    day1 = df.index[0]
    pos = close.index.get_loc(day1)
    ref60_date = close.index[pos - 60]
    roc60_expected = close.iloc[pos - 60] / close.iloc[pos]
    checks = {
        "157 features, same names and order as the handler": list(df.columns) == names and len(names) == 157,
        "no VWAP feature": not any("VWAP" in c for c in df.columns),
        "9 k-bar + OPEN0/HIGH0/LOW0 + 145 rolling": names[9:12] == ["OPEN0", "HIGH0", "LOW0"] and len(rolling) == 145,
        "rolling windows are exactly 5, 10, 20, 30, 60": windows == [5, 10, 20, 30, 60],
        f"rows = {poc['eval_days']} evaluation days": len(df) == poc["eval_days"],
        f"first / last date = {start:%Y-%m-%d} / {end:%Y-%m-%d}": df.index[0] == start and df.index[-1] == end,
        "no warm-up day in the output": (df.index < start).sum() == 0,
        f"{len(warmup_days)} warm-up days in the provider": len(warmup_days) == poc["warmup_days"],
        "all 60-day features filled on the first day": not df.loc[day1, [c for c in names if c.endswith("60")]].isna().any(),
        f"ROC60 on day 1 uses the warm-up close of {ref60_date:%Y-%m-%d}":
            ref60_date < start and abs(df.loc[day1, "ROC60"] - roc60_expected) < 1e-5,
    }

    # --- outputs ------------------------------------------------------------
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = OUT_DIR / f"{symbol}_ModifiedAlpha158.csv"
    df.to_csv(csv_path)                                    # NaN written as empty cells
    nan = df.isna().sum()
    pd.set_option("display.width", 200)

    report = [
        f"# {symbol}: Modified Alpha158 (Alpha158EGX) end-to-end check",
        "",
        (f"Provider: `{path('qlib_data_poc')}` (Qlib {__import__('qlib').__version__}), universe "
         f"`{poc['instruments']}`. CSV: `{csv_path}`"),
        "",
        f"1. DataFrame dimensions: {df.shape[0]} rows x {df.shape[1]} columns",
        f"2. Feature columns: {df.shape[1]}",
        f"3. Ordered feature names: {', '.join(df.columns)}",
        "4. First five rows (transposed):",
        "```", df.head(5).T.to_string(), "```",
        "5. Last five rows (transposed):",
        "```", df.tail(5).T.to_string(), "```",
        f"6. First / last evaluation date: {df.index[0]:%Y-%m-%d} / {df.index[-1]:%Y-%m-%d}",
        (f"7. Missing values per feature: {int(nan.sum())} in total; "
         + (", ".join(f"{k}: {v}" for k, v in nan[nan > 0].items()) or "none")),
        f"8. VWAP features: {[c for c in df.columns if 'VWAP' in c] or 'none'}",
        ("9. Only the approved 157 quantitative features: "
         + ("yes" if checks["157 features, same names and order as the handler"] else "NO")),
        (f"10. Warm-up: {len(warmup_days)} days ({warmup_days[0]:%Y-%m-%d} .. {warmup_days[-1]:%Y-%m-%d}) in the "
        f"provider and used by the rolling windows (ROC60 on {day1:%Y-%m-%d} = close({ref60_date:%Y-%m-%d}) / "
        f"close({day1:%Y-%m-%d}) = {roc60_expected:.6f}, feature value {df.loc[day1, 'ROC60']:.6f}); "
        f"0 warm-up days in the output."),
        "",
        "## Checks",
        *[f"- [{'PASS' if ok else 'FAIL'}] {name}" for name, ok in checks.items()],
    ]
    text = "\n".join(report)
    (OUT_DIR / f"{symbol}_ModifiedAlpha158_report.md").write_text(text, encoding="utf-8")
    print(text)
    if not all(checks.values()):
        raise SystemExit("Some checks FAILED")


if __name__ == "__main__":
    main()
