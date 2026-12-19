"""One-time final test of the frozen risk ranker. See docs/risk_ranker_final_test.md.

Uses daily prices only; the R5/R6 split files are never opened. Nothing may be changed
in response to the result, and an existing result is never overwritten.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from egx_mi.models import risk_ranker as rr
from egx_mi.models.train_ranker import ROOT, sha256_file

FINAL_START = "2022-04-17"   # first session after the development prices end
FINAL_LAST_PRICE = "2022-07-31"
OUTPUT = ROOT / "data" / "processed" / "ranking" / "risk_ranker_final_test"
FROZEN_FILES = [
    "src/egx_mi/models/risk_ranker.py", "src/egx_mi/models/risk_ranker_final_test.py",
    "src/egx_mi/models/volatility_experiment.py", "src/egx_mi/models/business_criteria_experiment.py",
    "src/egx_mi/features/volatility_features.py", "config/volatility_experiment.yaml",
    "docs/risk_ranker_final_test.md",
]


def frozen_hashes() -> dict[str, str]:
    return {name: sha256_file(ROOT / name) for name in FROZEN_FILES}


def final_report(start: str, last_price: str) -> dict:
    """Score dates from ``start`` on, whose 20-session targets end by ``last_price``."""
    frame, features = rr.build_frame(last_date=last_price)
    if not (frame.groupby("trade_date").size() == 15).all():
        raise ValueError("Every date needs all 15 companies.")
    dates = np.sort(frame["trade_date"].unique())
    first = int(np.searchsorted(dates, np.datetime64(pd.Timestamp(start))))
    if first >= len(dates):
        raise ValueError("No test dates with complete targets.")
    report = rr.evaluate(frame, {
        "risk_ranker": rr.walk_forward_ridge(frame, features, first=first),
        "baseline_vol_20": frame["vol_20"], "baseline_vol_all_history": frame["vol_all_history"],
    })
    low = report["scores"]["risk_ranker"]["ci95"][0]
    score = report["scores"]["risk_ranker"]["ndcg_at_3"]
    report["better_than_random"] = bool(low > report["random_ndcg_at_3"])
    report["reached_0_70"] = bool(score >= 0.70)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--rehearse", action="store_true", help="same code on development dates only")
    group.add_argument("--freeze", action="store_true", help="record the hashes of the frozen files")
    group.add_argument("--run-once", action="store_true", help="the real test; needs --freeze first")
    args = parser.parse_args()
    freeze_path: Path = OUTPUT / "freeze.json"
    result_path: Path = OUTPUT / "result.json"
    if args.rehearse:
        print(json.dumps(final_report("2022-01-16", "2022-04-14"), indent=1))
        return
    if args.freeze:
        if freeze_path.exists():
            raise FileExistsError("Already frozen.")
        OUTPUT.mkdir(parents=True, exist_ok=True)
        freeze_path.write_text(json.dumps(frozen_hashes(), indent=2), encoding="utf-8")
        print("frozen")
        return
    if result_path.exists():
        raise FileExistsError("The final test has already been run.")
    if json.loads(freeze_path.read_text(encoding="utf-8")) != frozen_hashes():
        raise RuntimeError("Frozen files changed after the freeze.")
    report = final_report(FINAL_START, FINAL_LAST_PRICE)
    result_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
