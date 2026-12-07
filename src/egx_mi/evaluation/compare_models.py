"""
The thesis result: does Model B (quant + news) beat Model A (quant only), and both beat EGX30?

    python -m egx_mi.evaluation.compare_models --a <run_id> --b <run_id> --out docs/thesis/model_comparison.md

Report
- signal quality : IC, RankIC, ICIR (mean / std of daily RankIC), share of days with RankIC > 0
- portfolio      : annual return, excess return vs EGX30, volatility, Sharpe, max drawdown, turnover
- significance   : paired test on daily RankIC (B - A), and a block bootstrap of the
                   excess-return difference (returns are autocorrelated, so no plain t-test)
- robustness     : results per year and on days with vs without news
- charts         : cumulative return A vs B vs EGX30; rolling 60-day RankIC

Owner: <team member>
"""
from __future__ import annotations


def main():
    raise NotImplementedError


if __name__ == "__main__":
    main()
