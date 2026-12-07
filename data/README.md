# data/ (not in git)

Everything here is git-ignored. Each teammate fills it locally.

```
data/
├── raw/
│   ├── quant/          unzip here: stock_prices/  and  EGX30_INDEX/
│   └── news/           raw HTML/JSON saved by the scrapers, one folder per source
├── interim/            temporary outputs (e.g. --csv-only checks)
├── processed/
│   └── qlib_csv/       one CSV per symbol, exported from PostgreSQL
└── qlib/egx/           Qlib binary data (built by dump_bin)
```

PostgreSQL is the single source of truth. Files in `processed/` and `qlib/` can always be
rebuilt from the database, so never edit them by hand.
