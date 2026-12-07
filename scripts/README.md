# Scripts (Windows PowerShell)

| Script | Does |
|---|---|
| `setup.ps1` | venv, install packages, create `.env`, start the database |
| `load_data.ps1` | load prices, apply corrections, print health checks |
| `reset_db.ps1` | wipe the local database (asks first) |

If PowerShell blocks scripts: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`
