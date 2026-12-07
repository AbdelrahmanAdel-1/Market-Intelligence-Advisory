"""
Run Model A or Model B through Qlib and store the results in PostgreSQL
(model_runs + predictions), so the evaluation and the dashboard read one place.

    python -m egx_mi.models.run_experiment --config qlib_workflows/model_a.yaml --label A_quant_only

Steps
1. qlib.init + run the workflow in the yaml (same as `qrun`)
2. read the recorder: predictions (pred.pkl), IC / RankIC, portfolio analysis
3. insert one model_runs row (config + metrics as JSON) and all predictions with daily ranks

Owner: <team member>
"""
from __future__ import annotations

import argparse


def run_workflow(config_path: str):
    """Return the Qlib recorder of the finished run."""
    raise NotImplementedError("use qlib.workflow (task_train / R) or call qrun, then R.get_recorder()")


def save_run(label: str, config_path: str, recorder) -> int:
    """Write model_runs + predictions; map Qlib symbols (incl. _S1 suffixes) back to company_id."""
    raise NotImplementedError


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--label", required=True, help="e.g. A_quant_only, B_quant_plus_nlp")
    args = ap.parse_args()
    rec = run_workflow(args.config)
    run_id = save_run(args.label, args.config, rec)
    print(f"saved run {run_id}")


if __name__ == "__main__":
    main()
