# 0002 - Microsoft Qlib for features, models and backtesting
Date: 2026-12-07   Status: accepted

## Context
We need features from OHLCV, a stock-ranking model, and a fair backtest against EGX30.

## Decision
Use Qlib as a library: Alpha158 features, LightGBM baseline, TopkDropout backtest.
Model A = Alpha158; Model B = Alpha158 + sentiment features; everything else identical.

## Why
Established open-source platform with ranking metrics (IC/RankIC) and backtesting built in,
custom features are easy to add, and alternative models (LSTM, Transformer, MASTER) share the same configs.

## Consequences
EGX specifics must be configured: trade unit 1, Sunday-Thursday calendar, real fees, price limits.
