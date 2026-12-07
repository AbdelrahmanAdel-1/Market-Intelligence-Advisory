# Scripts (Windows PowerShell)

| Script | Does |
|---|---|
| `setup.ps1` | venv, install packages, create `.env`, start the database |
| `check_raw_data.ps1` | compare `data/raw/quant/` with `db/data_manifest.csv`: MISSING / EXTRA / CHANGED files |
| `load_data.ps1` | full path: check raw data, load, apply corrections, verify (`-Replace` to reload) |
| `verify_db.ps1` | counts, fingerprints vs `db/expected_state.json`, CSV spot-check; must say ALL MATCH |
| `backup_db.ps1` | data-only backup to `backups\egx_gp_<date>.dump` (+ `.schema.txt`) |
| `restore_db.ps1` | restore a backup into an empty, Flyway-built database |
| `reset_db.ps1` | wipe the local database (asks first); Flyway rebuilds the tables |
| `dump_schema.ps1` | write the current structure to `db/schema_snapshot.sql` (run after adding a migration) |

If PowerShell blocks scripts: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`
