# Getting the quantitative data (for every teammate)

The loader needs exactly **22 files**. Nothing else in `data/raw/quant/` is read.
Data is never in git: get the files from the team drive.

## 1. Put the 22 files in this layout

```
data/raw/quant/
├── EGX30_INDEX/
│   └── EGX30_all_daily.csv
└── stock_prices/
    └── by_period/
        ├── period_manifest.csv
        ├── Pre_Feb_2022_2021-08-01_to_2022-01-31/    daily_stock_prices.csv
        ├── Post_Feb_2022_2022-02-01_to_2022-07-31/   daily_stock_prices.csv + supplemental_price_basis_pending.csv
        ├── Post_Aug_2022_2022-08-01_to_2023-01-31/   daily_stock_prices.csv + supplemental_price_basis_pending.csv
        ├── Post_Feb_2023_2023-02-01_to_2023-07-31/   daily_stock_prices.csv
        ├── Post_Aug_2023_2023-08-01_to_2024-01-31/   daily_stock_prices.csv + supplemental_price_basis_pending.csv
        ├── Post_Feb_2024_2024-02-01_to_2024-07-31/   daily_stock_prices.csv + supplemental_price_basis_pending.csv
        ├── Post_Aug_2024_2024-08-01_to_2025-02-01/   daily_stock_prices.csv + supplemental_price_basis_pending.csv
        ├── Post_Feb_2025_2025-02-02_to_2025-08-02/   daily_stock_prices.csv + supplemental_price_basis_pending.csv
        ├── Post_Aug_2025_2025-08-03_to_2026-01-31/   daily_stock_prices.csv + supplemental_price_basis_pending.csv
        ├── Post_Feb_2026_2026-02-01_to_2026-08-31/   daily_stock_prices.csv + supplemental_price_basis_pending.csv
        └── Post_Sep_2026_2026-09-01_to_2026-11-17/   daily_stock_prices.csv + supplemental_price_basis_pending.csv
```

That is 11 period folders (11 `daily_stock_prices.csv`, 9 `supplemental_price_basis_pending.csv`),
plus `period_manifest.csv` and `EGX30_all_daily.csv`. Folder names must match exactly: the loader
reads the period name from them.

Count check (PowerShell, from the project root) must print `22`:

```powershell
(Get-ChildItem data\raw\quant -Recurse -File).Count
```

## 2. Check the files without touching the database

```powershell
.\.venv\Scripts\python.exe -m egx_mi.ingestion.quant.load_quant_data --csv-only
```

Your "Loaded rows" must be:

| table | rows |
|---|---:|
| data_sources | 5 |
| companies | 153 |
| company_aliases | 640 |
| index_periods | 11 |
| index_constituents | 1,099 |
| trading_calendar | 1,290 |
| stock_prices_daily | 128,321 |
| index_prices_daily | 1,289 |

Different numbers mean you have different files: ask before loading.

## 3. Load

With `.env` set up and `docker compose up -d` done (see `README.md`):

```powershell
.\scripts\load_data.ps1
```

## The archive (optional)

`data/archive/quant_recovery/` holds how the price data was collected and repaired: recovery
attempts and checkpoints per source, download failures, audits, the Pre_Feb_2022 rebuild script,
the old single-date Pre_Feb_2022 folder, and the EGX30 per-period splits and notes. Same folder
structure as `data/raw/quant/`.

You do **not** need it to load or use the data. Keep it only if you want to trace where a price
came from. The loader never reads it.
