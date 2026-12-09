"""
Write the POC's Alpha158EGX features to CSV, so they can be inspected and cited.

    python -m egx_mi.features.poc_feature_report

Needs the POC export first:  python -m egx_mi.features.qlib_export --poc --dump-bin

Outputs
data/processed/poc_features/                (local only: large, regenerate any time)
  poc_features_all.csv        every sample (15 stocks x 243 days) x 157 features + LABEL0
docs/thesis/poc_features/                   (small, kept in git for the thesis)
  feature_dictionary.csv      name, group, window, Qlib expression, meaning
  features_2021-08-01.csv     all 157 features for the 15 stocks on the first POC day
  warmup_evidence.csv         ROC60 / STD60 / MA60 on 2021-08-01 (filled thanks to V9)
  missing_values.csv          every feature x stock with empty values, and on which dates
  README.md                   summary of the above

Values are raw: no normalisation or filling, so empty values stay visible.
"""
import re

import pandas as pd

from egx_mi.config import ROOT, SETTINGS, path

OUT_DATA = ROOT / "data" / "processed" / "poc_features"
OUT_DOCS = ROOT / "docs" / "thesis" / "poc_features"

# Meaning of each Alpha158 operator (from the comments in qlib/contrib/data/loader.py).
# Prices are divided by today's close and volumes by today's volume, so values have no unit.
MEANING = {
    "KMID": "candle body: (close - open) / open",
    "KLEN": "candle range: (high - low) / open",
    "KMID2": "body as a share of the range: (close - open) / (high - low)",
    "KUP": "upper shadow: (high - max(open, close)) / open",
    "KUP2": "upper shadow as a share of the range",
    "KLOW": "lower shadow: (min(open, close) - low) / open",
    "KLOW2": "lower shadow as a share of the range",
    "KSFT": "where the close sits in the day: (2*close - high - low) / open",
    "KSFT2": "KSFT as a share of the range",
    "OPEN": "today's open / today's close",
    "HIGH": "today's high / today's close",
    "LOW": "today's low / today's close",
    "ROC": "rate of change: close d days ago / today's close",
    "MA": "moving average of close over d days / today's close",
    "STD": "standard deviation of close over d days / today's close",
    "BETA": "slope of close over d days / today's close (trend speed)",
    "RSQR": "R-squared of a linear fit of close over d days (how straight the trend is)",
    "RESI": "residual of that linear fit / today's close",
    "MAX": "highest high over d days / today's close",
    "MIN": "lowest low over d days / today's close",
    "QTLU": "80% quantile of close over d days / today's close",
    "QTLD": "20% quantile of close over d days / today's close",
    "RANK": "percentile of today's close among the last d closes",
    "RSV": "position of close between the d-day low and high (stochastic oscillator)",
    "IMAX": "days since the d-day high, as a share of d (Aroon)",
    "IMIN": "days since the d-day low, as a share of d (Aroon)",
    "IMXD": "days between the d-day low and high, as a share of d",
    "CORR": "correlation of close with log(volume) over d days",
    "CORD": "correlation of daily price change with daily volume change over d days",
    "CNTP": "share of up days in the last d days",
    "CNTN": "share of down days in the last d days",
    "CNTD": "CNTP - CNTN",
    "SUMP": "total gains / total absolute changes over d days (like RSI)",
    "SUMN": "total losses / total absolute changes over d days",
    "SUMD": "SUMP - SUMN",
    "VMA": "moving average of volume over d days / today's volume",
    "VSTD": "standard deviation of volume over d days / today's volume",
    "WVMA": "volume-weighted volatility of price changes over d days",
    "VSUMP": "total volume increases / total absolute volume changes over d days",
    "VSUMN": "total volume decreases / total absolute volume changes over d days",
    "VSUMD": "VSUMP - VSUMN",
}
KBAR = {"KMID", "KLEN", "KMID2", "KUP", "KUP2", "KLOW", "KLOW2", "KSFT", "KSFT2"}


def load_features():
    import qlib

    qlib.init(provider_uri=str(path("qlib_data_poc")), region="cn", kernels=1)
    from egx_mi.features.handlers import Alpha158EGX

    poc = SETTINGS["poc"]
    handler = Alpha158EGX(
        instruments=poc["instruments"],
        start_time=poc["start"], end_time=poc["end"],
        fit_start_time=poc["start"], fit_end_time=poc["end"],
        infer_processors=[], learn_processors=[],
    )
    fields, names = handler.get_feature_config()
    features = handler.fetch(col_set="feature")
    label = handler.fetch(col_set="label")
    return features, label, dict(zip(names, fields))


def feature_dictionary(expressions):
    rows = []
    for name, expr in expressions.items():
        if name in KBAR:
            group, op, window = "kbar (today's candle)", name, ""
        else:
            op, window = re.match(r"^([A-Z]+?)(\d+)$", name).groups()
            group = "price (today)" if op in ("OPEN", "HIGH", "LOW") else "rolling (past d days)"
            window = "" if group.startswith("price") else int(window)
        rows.append({"feature": name, "group": group, "operator": op, "window_days": window,
                     "qlib_expression": expr, "meaning": MEANING.get(op, "")})
    return pd.DataFrame(rows)


def missing_values(features):
    long = features.isna().stack()
    long = long[long]
    if long.empty:
        return pd.DataFrame(columns=["feature", "instrument", "empty_days", "first_date", "last_date"])
    idx = long.index.to_frame(index=False)
    idx.columns = ["instrument", "datetime", "feature"] if idx.columns[0] == "instrument" else \
        ["datetime", "instrument", "feature"]
    out = (idx.groupby(["feature", "instrument"])["datetime"]
              .agg(empty_days="count", first_date="min", last_date="max").reset_index())
    out["first_date"] = out["first_date"].dt.date
    out["last_date"] = out["last_date"].dt.date
    return out.sort_values(["instrument", "feature"])


def main():
    features, label, expressions = load_features()
    start = pd.Timestamp(SETTINGS["poc"]["start"])
    OUT_DATA.mkdir(parents=True, exist_ok=True)
    OUT_DOCS.mkdir(parents=True, exist_ok=True)

    full = features.join(label)
    full = full.reset_index().rename(columns={"datetime": "date"})
    full = full.sort_values(["instrument", "date"])
    full.to_csv(OUT_DATA / "poc_features_all.csv", index=False, float_format="%.6g")

    dictionary = feature_dictionary(expressions)
    dictionary.to_csv(OUT_DOCS / "feature_dictionary.csv", index=False)

    day1 = features.xs(start, level="datetime")
    day1.to_csv(OUT_DOCS / f"features_{start:%Y-%m-%d}.csv", float_format="%.6g")
    day1[["ROC60", "STD60", "MA60"]].round(4).to_csv(OUT_DOCS / "warmup_evidence.csv")

    missing = missing_values(features)
    missing.to_csv(OUT_DOCS / "missing_values.csv", index=False)

    n_rows, n_feat = features.shape
    dates = features.index.get_level_values("datetime")
    groups = dictionary["group"].value_counts().to_dict()
    label_empty = label.isna().any(axis=1)
    summary = f"""# POC features (Alpha158EGX)

Generated by `python -m egx_mi.features.poc_feature_report` from `data/qlib/egx_poc`
(universe `{SETTINGS['poc']['instruments']}`). Raw values: no normalisation or filling.

- Samples: {n_rows:,} ({features.index.get_level_values('instrument').nunique()} stocks,
  {dates.min():%Y-%m-%d} to {dates.max():%Y-%m-%d}); features: {n_feat} (Alpha158 without VWAP0).
- Feature groups: {', '.join(f'{k}: {v}' for k, v in groups.items())}.
- Empty values on {start:%Y-%m-%d}: {int(day1.isna().sum().sum())}
  (all 60-day features filled thanks to the Apr-Jul 2021 warm-up rows, migration V9).
- Empty feature values overall: {int(features.isna().sum().sum())}, listed in `missing_values.csv`.
- Rows without a label (LABEL0 needs the next two closes): {int(label_empty.sum())},
  on {', '.join(sorted({f'{d:%Y-%m-%d}' for d in label[label_empty].index.get_level_values('datetime')}))}.

Files: `feature_dictionary.csv` (what each feature means), `features_{start:%Y-%m-%d}.csv`
(all features on the first day), `warmup_evidence.csv`, `missing_values.csv`.
The full table ({n_rows:,} rows) is written locally to `data/processed/poc_features/poc_features_all.csv`.
"""
    (OUT_DOCS / "README.md").write_text(summary, encoding="utf-8")

    print(summary)
    print(f"Wrote {OUT_DATA / 'poc_features_all.csv'} and 5 files in {OUT_DOCS}")


if __name__ == "__main__":
    main()
