"""Tests for configuration, Jinja filters, lazy NLTK/Gemini helpers, the /chat endpoint and main.py."""
import importlib
import os
import runpy
import sys
import types
from pathlib import Path

import dotenv
import pytest

import website
from conftest import MAIL_ENV_VARS, WEBAPP_DIR, login
from website import config, views

# --------------------------------------------------------------------------- config


def test_get_config_defaults(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("SECRET_KEY", raising=False)

    for var in MAIL_ENV_VARS + ("MAX_CONTENT_LENGTH",):
        monkeypatch.delenv(var, raising=False)

    cfg = config.get_config()

    assert set(cfg) == {"SECRET_KEY", "SQLALCHEMY_DATABASE_URI", "DATA_DIR", "GEOJSON_PATH", "MAX_CONTENT_LENGTH",
                        *MAIL_ENV_VARS}
    assert cfg["SQLALCHEMY_DATABASE_URI"] == "sqlite:///techverse.db"
    assert cfg["DATA_DIR"] == str(config.DATA_DIR)
    assert cfg["GEOJSON_PATH"] == str(config.GEOJSON_PATH)
    assert cfg["MAX_CONTENT_LENGTH"] == 2 * 1024 * 1024
    assert cfg["MAIL_PORT"] == 587
    assert cfg["MAIL_USE_TLS"] is True
    for key in ("MAIL_SERVER", "MAIL_USERNAME", "MAIL_PASSWORD", "MAIL_SENDER"):
        assert cfg[key] is None, key


def test_get_config_mail_and_upload_env_overrides(monkeypatch):
    monkeypatch.setenv("MAIL_SERVER", "smtp.example.com")
    monkeypatch.setenv("MAIL_PORT", "2525")
    monkeypatch.setenv("MAIL_USE_TLS", "false")
    monkeypatch.setenv("MAIL_USERNAME", "mailer@example.com")
    monkeypatch.setenv("MAIL_PASSWORD", "not-a-real-password")
    monkeypatch.setenv("MAIL_SENDER", "noreply@example.com")
    monkeypatch.setenv("MAX_CONTENT_LENGTH", "1024")

    cfg = config.get_config()

    assert cfg["MAIL_SERVER"] == "smtp.example.com"
    assert cfg["MAIL_PORT"] == 2525
    assert cfg["MAIL_USE_TLS"] is False
    assert cfg["MAIL_USERNAME"] == "mailer@example.com"
    assert cfg["MAIL_PASSWORD"] == "not-a-real-password"
    assert cfg["MAIL_SENDER"] == "noreply@example.com"
    assert cfg["MAX_CONTENT_LENGTH"] == 1024


@pytest.mark.parametrize("value, expected", [
    ("1", True), ("true", True), ("Yes", True), ("on", True), ("0", False), ("false", False), ("no", False),
    ("", True),  # empty means unset -> default
])
def test_get_config_mail_use_tls_parsing(monkeypatch, value, expected):
    monkeypatch.setenv("MAIL_USE_TLS", value)
    assert config.get_config()["MAIL_USE_TLS"] is expected


def test_get_config_empty_mail_values_are_none_and_sender_defaults_to_username(monkeypatch):
    for var in MAIL_ENV_VARS:
        monkeypatch.setenv(var, "")
    monkeypatch.setenv("MAX_CONTENT_LENGTH", "")

    cfg = config.get_config()
    for key in ("MAIL_SERVER", "MAIL_USERNAME", "MAIL_PASSWORD", "MAIL_SENDER"):
        assert cfg[key] is None, key
    assert cfg["MAIL_PORT"] == 587
    assert cfg["MAX_CONTENT_LENGTH"] == 2 * 1024 * 1024

    monkeypatch.setenv("MAIL_USERNAME", "mailer@example.com")
    assert config.get_config()["MAIL_SENDER"] == "mailer@example.com"


def test_app_has_upload_limit(app):
    assert app.config["MAX_CONTENT_LENGTH"] == 2 * 1024 * 1024


def test_get_config_generates_random_secret_key_when_unset(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)

    first, second = config.get_config()["SECRET_KEY"], config.get_config()["SECRET_KEY"]

    assert first != second
    assert len(first) == 64
    int(first, 16)  # hex


def test_get_config_env_overrides(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/db")
    monkeypatch.setenv("SECRET_KEY", "from-env")

    cfg = config.get_config()

    assert cfg["SQLALCHEMY_DATABASE_URI"] == "postgresql://u:p@localhost/db"
    assert cfg["SECRET_KEY"] == "from-env"


def test_get_config_empty_env_values_fall_back_to_defaults(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("SECRET_KEY", "")

    cfg = config.get_config()

    assert cfg["SQLALCHEMY_DATABASE_URI"] == "sqlite:///techverse.db"
    assert len(cfg["SECRET_KEY"]) == 64


def test_repo_paths():
    assert config.WEBAPP_DIR == WEBAPP_DIR
    assert config.REPO_ROOT == WEBAPP_DIR.parent


@pytest.fixture
def reload_config(monkeypatch):
    """Re-execute website/config.py under a patched environment, restoring the module afterwards.

    load_dotenv is neutralised so a developer's WebApp/.env cannot leak into the result.
    """
    for name in ("DATA_DIR", "GEOJSON_PATH", "get_config", "load_dotenv", "WEBAPP_DIR", "REPO_ROOT"):
        monkeypatch.setattr(config, name, getattr(config, name))
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    return lambda: importlib.reload(config)


def test_data_dir_defaults_to_repo_data(monkeypatch, reload_config):
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.delenv("GEOJSON_PATH", raising=False)

    cfg_module = reload_config()

    assert cfg_module.DATA_DIR == WEBAPP_DIR.parent / "DATA"
    assert cfg_module.GEOJSON_PATH == WEBAPP_DIR.parent / "DATA" / "malaysia-with-regions_.geojson"
    assert cfg_module.get_config()["DATA_DIR"] == str(WEBAPP_DIR.parent / "DATA")


def test_data_dir_and_geojson_env_overrides(monkeypatch, reload_config, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("GEOJSON_PATH", raising=False)

    cfg_module = reload_config()
    assert cfg_module.DATA_DIR == tmp_path / "data"
    assert cfg_module.GEOJSON_PATH == tmp_path / "data" / "malaysia-with-regions_.geojson"

    monkeypatch.setenv("GEOJSON_PATH", str(tmp_path / "map.geojson"))
    cfg_module = reload_config()
    assert cfg_module.GEOJSON_PATH == tmp_path / "map.geojson"
    assert cfg_module.get_config()["GEOJSON_PATH"] == str(tmp_path / "map.geojson")


def test_config_reads_only_webapp_dotenv(monkeypatch, reload_config):
    # conftest suppresses this call for the test session; here the call itself is checked.
    calls = []
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: calls.append(args) or False)

    reload_config()

    assert calls == [(WEBAPP_DIR / ".env",)]


def test_config_module_is_restored_after_reload_tests():
    # Runs after the reload tests in file order; guards against a leaked reload.
    assert isinstance(config.DATA_DIR, Path)
    assert website.create_app.__globals__["get_config"]()["DATA_DIR"] == str(config.DATA_DIR)


def test_test_config_overrides_defaults(app):
    assert app.config["TESTING"] is True
    assert app.config["SECRET_KEY"] == "test-secret-key"
    assert app.config["SQLALCHEMY_DATABASE_URI"].endswith("test.db")


def test_website_imports_and_builds_without_gemini_key(empty_app):
    assert "GEMINI_API_KEY" not in os.environ
    assert callable(website.create_app)
    assert views.get_chat_model() is None
    assert views._chat_model is None
    assert "views" in empty_app.blueprints and "auth" in empty_app.blueprints


# --------------------------------------------------------------------------- Jinja filters

@pytest.fixture
def filters(empty_app):
    return empty_app.jinja_env.filters


@pytest.mark.parametrize("value, expected", [
    ("frozenset({'python', 'sql'})", "python, sql"),
    ("frozenset({'sql', 'python'})", "python, sql"),
    ("frozenset({'html'})", "html"),
    ("{'b', 'a'}", "a, b"),
])
def test_format_frozenset_formats_sets(filters, value, expected):
    assert filters["format_frozenset"](value) == expected


@pytest.mark.parametrize("value", [
    "['python', 'sql']",        # list, not a set
    "plain text",               # not a literal
    "frozenset({'python'",      # malformed
    "frozenset()",              # empty call, nothing to evaluate
    "{1, 'a'}",                 # unsortable mixed types
    "",
    42,
    None,
])
def test_format_frozenset_returns_other_input_unchanged(filters, value):
    assert filters["format_frozenset"](value) == value


def test_format_frozenset_in_template(empty_app):
    rendered = empty_app.jinja_env.from_string("{{ v|format_frozenset }}").render(v="frozenset({'css', 'html'})")
    assert rendered == "css, html"


@pytest.mark.parametrize("frequency, expected", [
    (0, "badge bg-dark"),
    (300, "badge bg-dark"),
    (301, "badge bg-primary"),
    (600, "badge bg-primary"),
    (601, "badge bg-danger"),
    (800, "badge bg-danger"),
    # Gap in the thresholds: the branches are `<= 800` and `> 801`, so exactly 801 falls through to the else
    # branch. Current behaviour, documented here; 800.5 lands in the same gap.
    (801, "badge bg-dark"),
    (800.5, "badge bg-dark"),
    (802, "badge bg-success"),
    (10_000, "badge bg-success"),
])
def test_badge_class_thresholds(filters, frequency, expected):
    assert filters["badge_class"](frequency) == expected


@pytest.mark.parametrize("value, expected", [
    (0.1234, "12.34%"),
    (0, "0.00%"),
    (1, "100.00%"),
    (0.78682, "78.68%"),
])
def test_percent_filter(filters, value, expected):
    assert filters["percent"](value) == expected


def test_percent_filter_in_template(empty_app):
    assert empty_app.jinja_env.from_string("{{ v|percent }}").render(v=0.5) == "50.00%"


# --------------------------------------------------------------------------- NLTK stopwords

class FakeStopwords:
    def __init__(self, failures):
        self.failures = failures
        self.calls = []

    def words(self, lang):
        self.calls.append(lang)
        if self.failures:
            self.failures -= 1
            raise LookupError("stopwords corpus not found")
        return ["the", "and", "of"]


def test_stopwords_downloads_once_then_retries(monkeypatch):
    fake = FakeStopwords(failures=1)
    downloads = []
    monkeypatch.setattr(views, "_stopwords_cache", None)
    monkeypatch.setattr(views, "stopwords", fake)
    monkeypatch.setattr(views.nltk, "download", lambda *args, **kwargs: downloads.append((args, kwargs)))

    assert views.get_english_stopwords() == {"the", "and", "of"}
    assert downloads == [(("stopwords",), {"quiet": True})]
    assert fake.calls == ["english", "english"]

    # Cached afterwards: no more corpus lookups or downloads.
    assert views.get_english_stopwords() == {"the", "and", "of"}
    assert fake.calls == ["english", "english"]
    assert len(downloads) == 1


def test_stopwords_no_download_when_corpus_present(monkeypatch):
    fake = FakeStopwords(failures=0)
    monkeypatch.setattr(views, "_stopwords_cache", None)
    monkeypatch.setattr(views, "stopwords", fake)
    # conftest makes nltk.download raise, so any download attempt would fail this test.

    assert views.get_english_stopwords() == {"the", "and", "of"}
    assert fake.calls == ["english"]


def test_stopwords_lookup_error_after_download_propagates(monkeypatch):
    # Current behaviour: if the download does not help, the second LookupError is not handled.
    fake = FakeStopwords(failures=2)
    monkeypatch.setattr(views, "_stopwords_cache", None)
    monkeypatch.setattr(views, "stopwords", fake)
    monkeypatch.setattr(views.nltk, "download", lambda *args, **kwargs: None)

    with pytest.raises(LookupError):
        views.get_english_stopwords()
    assert views._stopwords_cache is None


def test_stopwords_returns_existing_cache(monkeypatch):
    sentinel = {"cached"}
    monkeypatch.setattr(views, "_stopwords_cache", sentinel)
    monkeypatch.setattr(views, "stopwords", FakeStopwords(failures=99))
    assert views.get_english_stopwords() is sentinel


# --------------------------------------------------------------------------- Gemini chat model

def test_get_chat_model_none_without_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert views.get_chat_model() is None


def test_get_chat_model_none_when_package_missing(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    monkeypatch.setitem(sys.modules, "google.generativeai", None)  # makes the import raise ImportError

    assert views.get_chat_model() is None
    assert views._chat_model is None


class FakeChatSession:
    def __init__(self, history):
        self.history = history

    def send_message(self, text):
        return types.SimpleNamespace(text=f"echo: {text}")


class FakeGenerativeModel:
    def __init__(self, **kwargs):
        self.kwargs = kwargs

    def start_chat(self, history):
        return FakeChatSession(history)


@pytest.fixture
def fake_genai(monkeypatch):
    configured = []
    module = types.ModuleType("google.generativeai")
    module.configure = lambda **kwargs: configured.append(kwargs)
    module.GenerativeModel = FakeGenerativeModel
    module.configured = configured
    if "google" in sys.modules:
        monkeypatch.setattr(sys.modules["google"], "generativeai", module, raising=False)
    else:
        package = types.ModuleType("google")
        package.__path__ = []
        package.generativeai = module
        monkeypatch.setitem(sys.modules, "google", package)
    monkeypatch.setitem(sys.modules, "google.generativeai", module)
    return module


def test_get_chat_model_builds_and_caches_model(monkeypatch, fake_genai):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")

    model = views.get_chat_model()

    assert isinstance(model, FakeGenerativeModel)
    assert fake_genai.configured == [{"api_key": "fake-key"}]
    assert model.kwargs["model_name"] == "gemini-1.5-pro"
    assert model.kwargs["system_instruction"] == views.SYSTEM_INSTRUCTION
    assert views.get_chat_model() is model
    assert len(fake_genai.configured) == 1


# --------------------------------------------------------------------------- /chat endpoint

def test_chat_requires_login(client):
    resp = client.post("/chat", json={"message": "What is SQL?"})
    assert resp.status_code == 302
    assert resp.headers["Location"].startswith("/login")


def test_chat_returns_503_without_key(auth_client):
    resp = auth_client.post("/chat", json={"message": "What is SQL?"})
    assert resp.status_code == 503
    assert "not configured" in resp.get_json()["error"]


@pytest.mark.parametrize("kwargs", [
    {"json": {"message": ""}},
    {"json": {"message": "   "}},
    {"json": {"message": 42}},
    {"json": {}},
    {"data": "not json", "content_type": "text/plain"},
], ids=["empty-message", "whitespace-message", "non-string-message", "no-message", "not-json"])
def test_chat_returns_400_without_message(auth_client, kwargs):
    resp = auth_client.post("/chat", **kwargs)
    assert resp.status_code == 400
    assert resp.get_json() == {"error": "No message provided"}


def test_chat_returns_model_reply_and_records_history(auth_client, user_id, monkeypatch, fake_genai):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    monkeypatch.setattr(views, "_chat_histories", {})

    resp = auth_client.post("/chat", json={"message": "What is SQL?"})

    assert resp.status_code == 200
    assert resp.get_json() == {"response": "echo: What is SQL?"}
    assert views._chat_histories[user_id] == [
        {"role": "user", "parts": ["What is SQL?"]},
        {"role": "model", "parts": ["echo: What is SQL?"]},
    ]


@pytest.mark.parametrize("logged_in", [False, True], ids=["anonymous", "logged-in"])
def test_chat_get_not_allowed(client, user_id, logged_in):
    if logged_in:
        login(client)
    assert client.get("/chat").status_code == 405


# --------------------------------------------------------------------------- main.py

class FakeApp:
    def __init__(self):
        self.run_calls = []

    def run(self, **kwargs):
        self.run_calls.append(kwargs)


@pytest.fixture
def run_main(monkeypatch):
    """Execute main.py as __main__ with create_app replaced, so no real app/DB/server is created."""
    for var in ("FLASK_HOST", "FLASK_PORT", "FLASK_DEBUG"):
        monkeypatch.delenv(var, raising=False)

    def _run(run_name="__main__"):
        fake = FakeApp()
        monkeypatch.setattr(website, "create_app", lambda *args, **kwargs: fake)
        namespace = runpy.run_path(str(WEBAPP_DIR / "main.py"), run_name=run_name)
        assert namespace["app"] is fake
        return fake

    return _run


def test_main_defaults(run_main):
    fake = run_main()
    assert fake.run_calls == [{"host": "127.0.0.1", "port": 5000, "debug": False}]


def test_main_env_overrides(run_main, monkeypatch):
    monkeypatch.setenv("FLASK_HOST", "0.0.0.0")
    monkeypatch.setenv("FLASK_PORT", "8080")
    monkeypatch.setenv("FLASK_DEBUG", "true")
    assert run_main().run_calls == [{"host": "0.0.0.0", "port": 8080, "debug": True}]


@pytest.mark.parametrize("value, expected", [
    ("1", True), ("true", True), ("TRUE", True), ("yes", True), ("Yes", True),
    ("0", False), ("false", False), ("no", False), ("", False), ("on", False),
])
def test_main_debug_flag_parsing(run_main, monkeypatch, value, expected):
    monkeypatch.setenv("FLASK_DEBUG", value)
    assert run_main().run_calls[0]["debug"] is expected


def test_main_invalid_port_raises(run_main, monkeypatch):
    monkeypatch.setenv("FLASK_PORT", "not-a-port")
    with pytest.raises(ValueError):
        run_main()


def test_main_import_does_not_start_server(run_main):
    assert run_main(run_name="main").run_calls == []
