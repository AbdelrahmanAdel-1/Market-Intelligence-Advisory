"""Load config/settings.yaml and .env once, from anywhere in the project."""
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]          # project root
load_dotenv(ROOT / ".env")

with open(ROOT / "config" / "settings.yaml", encoding="utf-8") as f:
    SETTINGS = yaml.safe_load(f)


def path(key: str) -> Path:
    """settings.paths.<key> as an absolute path, e.g. path('raw_quant')."""
    return ROOT / SETTINGS["paths"][key]


def pg_dsn() -> str:
    dsn = os.environ.get("PG_DSN")
    if not dsn:
        raise SystemExit("PG_DSN is not set. Copy .env.example to .env and fill it in.")
    return dsn
