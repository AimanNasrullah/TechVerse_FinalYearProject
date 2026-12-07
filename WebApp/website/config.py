import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

WEBAPP_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = WEBAPP_DIR.parent

# Only WebApp/.env is read; it is optional and never committed.
load_dotenv(WEBAPP_DIR / ".env")

DATA_DIR = Path(os.environ.get("DATA_DIR") or REPO_ROOT / "DATA")
GEOJSON_PATH = Path(os.environ.get("GEOJSON_PATH") or DATA_DIR / "malaysia-with-regions_.geojson")


def get_config():
    return {
        "SECRET_KEY": os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        "SQLALCHEMY_DATABASE_URI": os.environ.get("DATABASE_URL") or "sqlite:///techverse.db",
        "DATA_DIR": str(DATA_DIR),
        "GEOJSON_PATH": str(GEOJSON_PATH),
    }
