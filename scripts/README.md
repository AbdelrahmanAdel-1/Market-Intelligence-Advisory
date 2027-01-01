# Scripts (Windows PowerShell)

| Script | Does |
|---|---|
| `setup.ps1` | venv, install packages, create `.env`, start the database |
| `load_data.ps1` | load prices, apply corrections, print health checks |
| `start_app.ps1` | start the database, the API (port 8000) and the production dashboard (port 3100); `-SkipBuild` reuses the last build; logs in `.run/` |
| `stop_app.ps1` | stop the API and dashboard that `start_app.ps1` started (the database keeps running) |
| `reset_db.ps1` | wipe the local database (asks first) |
| `build_v9_warmup_rows.py` | rebuild/verify the POC warm-up rows inlined in migration V9 (`--download`, `--check`) |

If PowerShell blocks scripts: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`
