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


DEFAULT_MAX_CONTENT_LENGTH = 2 * 1024 * 1024


def _env(name):
    """Environment value, with empty strings treated as unset."""
    return os.environ.get(name) or None


def _env_bool(name, default):
    value = _env(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def get_config():
    return {
        "SECRET_KEY": os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        "SQLALCHEMY_DATABASE_URI": os.environ.get("DATABASE_URL") or "sqlite:///techverse.db",
        "DATA_DIR": str(DATA_DIR),
        "GEOJSON_PATH": str(GEOJSON_PATH),
        "MAX_CONTENT_LENGTH": int(_env("MAX_CONTENT_LENGTH") or DEFAULT_MAX_CONTENT_LENGTH),
        "MAIL_SERVER": _env("MAIL_SERVER"),
        "MAIL_PORT": int(_env("MAIL_PORT") or 587),
        "MAIL_USE_TLS": _env_bool("MAIL_USE_TLS", True),
        "MAIL_USERNAME": _env("MAIL_USERNAME"),
        "MAIL_PASSWORD": _env("MAIL_PASSWORD"),
        "MAIL_SENDER": _env("MAIL_SENDER") or _env("MAIL_USERNAME"),
    }
