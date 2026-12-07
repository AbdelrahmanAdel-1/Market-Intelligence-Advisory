# Getting the quantitative data (for every teammate)

Goal: everyone's database holds **exactly** the same data. You can check this yourself: at the end,
`.\scripts\verify_db.ps1` compares your database with `db/expected_state.json` (in git) and must say **ALL MATCH**.

This covers stored data only: no Qlib export, no training.

## Before you start (both options)

1. Finish **Setup** in `README.md`: Python 3.10 venv, `pip install -e ".[model,dev]"`, `.env` copied from
   `.env.example`, Docker Desktop running.
2. Get the latest code and start the database:
   ```powershell
   git pull
   docker compose up -d                      # PostgreSQL 16, then Flyway builds/updates all tables
   docker compose run --rm flyway info       # every row must say Success
   ```

Then choose **one** option.

---

## Option A: fast (restore a backup)

Use this when a teammate has shared a backup (`egx_gp_<date>.dump` **and** `egx_gp_<date>.schema.txt`)
on the team drive. Backups are never in git.

1. Put both files in `backups\` in the project folder.
2. Your database must be empty. If you have loaded anything before:
   ```powershell
   .\scripts\reset_db.ps1                    # asks first; deletes ALL local data, Flyway rebuilds the tables
   ```
3. Restore:
   ```powershell
   .\scripts\restore_db.ps1 backups\egx_gp_2026-12-07.dump
   ```
   It refuses, without changing anything, if:
   - the backup was made with different migrations (fix: `git pull` + `docker compose up -d`, or ask for a newer backup);
   - any table already has data (fix: step 2).
4. Go to **Last step** below.

How it works: the backup holds **data only** (`pg_dump --data-only`). The tables always come from the
Flyway migrations, so a backup can never change the schema. `restore_db.ps1` checks that the backup's
migrations match yours, checks that the database is empty, and restores in one transaction (all or nothing).

To make a backup for others (from a database that passed `verify_db.ps1`):
```powershell
.\scripts\backup_db.ps1                     # writes backups\egx_gp_<today>.dump + .schema.txt
```

---

## Option B: full (from the raw zips)

Use this if you have no backup, or to prove the data from scratch.

1. Ask for the data zips and unzip them so you have `data\raw\quant\stock_prices\by_period\...` and
   `data\raw\quant\EGX30_INDEX\...`.
2. Check that your files are exactly the agreed ones:
   ```powershell
   .\scripts\check_raw_data.ps1
   ```
   It must say `OK: all 22 input files match db/data_manifest.csv`. If it lists MISSING / EXTRA / CHANGED
   files, re-unzip the original zips. Do not edit the CSVs.
3. Load, apply corrections and verify in one go:
   ```powershell
   .\scripts\load_data.ps1                   # empty database (fresh, or after reset_db.ps1)
   .\scripts\load_data.ps1 -Replace          # you already loaded once: reload in one transaction
   ```
   `-Replace` refuses if news, sentiment or prediction rows point to the companies (they would be deleted).
   Back up first and ask the team.

---

## Last step (both options)

```powershell
.\scripts\verify_db.ps1
```

It prints the row counts, the expected numbers, a fingerprint per table and a spot-check of 5 random stocks x
3 dates against the CSVs (skipped if you have no raw data, which is fine after Option A).

**It must end with `ALL MATCH`.** Otherwise it lists each table that differs (`DIFFERS ...`) and exits
with an error. Don't work on a database that doesn't match. Fix it with Option A or B, or ask in the team chat
and paste the output.

Expected numbers (also in `db/expected_state.json`): 153 companies; 128,321 stock rows (128,097 usable,
224 PENDING_BASIS); 1,289 EGX30 rows; 11 EGX100 periods with 100/97/98/98/100/100/101/101/102/101/101 members;
flags 6 PRICE_JUMP_REVIEW, 86 SERIES_RESTART, 526 MISSING_OPEN, 86 ZERO_VOLUME, 29 INVALID_OHLC_RANGE.

## When the expected state changes

If a pull request changes the loader, `corrections.sql` or a migration in a way that changes data, it also
updates `db/expected_state.json` (rule in `CONTRIBUTING.md`). After you `git pull` such a change, rebuild with
Option B (`.\scripts\load_data.ps1 -Replace`) or restore a new backup, then run `verify_db.ps1` again.
