"""
Append new daily prices after the historical load (the historical files stop at 2026-11-17).

TODO (team decision first, record it in docs/decisions/)
- Which daily source? It must cover all EGX100 constituents and EGX30, and the price basis
  must match the history (raw vs adjusted), or the PRICE_JUMP_REVIEW check will fire.
- Reuse the cleaning + flag logic from load_quant_data.py; insert with
  ON CONFLICT (company_id, trade_date) DO NOTHING so re-runs are safe.
- New EGX100 rebalancing: add an index_periods row + index_constituents when the list changes.

Owner: <team member>
"""


def main():
    raise NotImplementedError


if __name__ == "__main__":
    main()
