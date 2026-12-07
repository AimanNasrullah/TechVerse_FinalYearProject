"""Shared fixtures for the TechVerse test suite.

The schema is built once per session with `flask db upgrade` (the real migration path) and filled from the
small CSVs in tests/fixtures through the app's own populate* loaders. Every test then gets a private copy
of that database file, so tests can write freely without affecting each other.

Nothing here touches the network, the real DATA/ folder, WebApp/instance/ or the repo's static folder.
"""
import os
import shutil
import sys
from pathlib import Path

import pytest
from werkzeug.security import generate_password_hash

WEBAPP_DIR = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"

if str(WEBAPP_DIR) not in sys.path:
    sys.path.insert(0, str(WEBAPP_DIR))

# Keep the real environment out of the tests. website.config calls load_dotenv(WebApp/.env) at import time,
# which would re-inject a developer's settings/API keys after the scrub, so it is disabled for that import.
MAIL_ENV_VARS = ("MAIL_SERVER", "MAIL_PORT", "MAIL_USE_TLS", "MAIL_USERNAME", "MAIL_PASSWORD", "MAIL_SENDER")
SCRUBBED_ENV_VARS = ("DATABASE_URL", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "SECRET_KEY", "DATA_DIR", "GEOJSON_PATH",
                     "MAX_CONTENT_LENGTH") + MAIL_ENV_VARS
for var in SCRUBBED_ENV_VARS:
    os.environ.pop(var, None)

import dotenv  # noqa: E402

_real_load_dotenv = dotenv.load_dotenv
dotenv.load_dotenv = lambda *args, **kwargs: False
try:
    from website import create_app, db  # noqa: E402
    from website import models  # noqa: E402
finally:
    dotenv.load_dotenv = _real_load_dotenv

FIXTURE_FILES = {
    "jobs": FIXTURES / "DataAfterCleanAndPreprocess.csv",
    "dashboard": FIXTURES / "new_df_dashboard.csv",
    "dashboard_prog_lang": FIXTURES / "new_df_dashboard_programmingLanguage.csv",
    "association_rules": FIXTURES / "newAssociationRules.csv",
    "association_prog_lang": FIXTURES / "new_associationRulesProgLang.csv",
    "frequent_itemsets": FIXTURES / "newFrequentItemsets.csv",
}

TEST_PASSWORD = "Test-Password-123"


def _make_app(db_file, static_dir, extra=None):
    config = {
        "TESTING": True,
        "SECRET_KEY": "test-secret-key",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{Path(db_file).as_posix()}",
        "GEOJSON_PATH": str(Path(static_dir) / "does-not-exist.geojson"),
        # CSRF is exercised end to end in tests/test_csrf.py; elsewhere it would only add token plumbing.
        "WTF_CSRF_ENABLED": False,
    }
    config.update(extra or {})
    app = create_app(test_config=config)
    # Views write generated files (wordcloud.png, Cmap.html, ...) into the static folder; keep them out of the repo.
    app.static_folder = str(static_dir)
    return app


def populate_all(paths=FIXTURE_FILES):
    models.populate_database(paths["jobs"])
    models.populateDashboard(paths["dashboard"])
    models.populateDashboardProgLang(paths["dashboard_prog_lang"])
    models.populateAssociationRules(paths["association_rules"])
    models.populateAssociationProgLang(paths["association_prog_lang"])
    models.populateFrequentItemsets(paths["frequent_itemsets"])


@pytest.fixture(scope="session")
def template_dbs(tmp_path_factory):
    """Two pre-built database files: schema only, and schema + fixture data."""
    from flask_migrate import upgrade

    base = tmp_path_factory.mktemp("template")
    static_dir = tmp_path_factory.mktemp("template_static")
    empty_db, full_db = base / "empty.db", base / "full.db"

    app = _make_app(empty_db, static_dir)
    with app.app_context():
        upgrade(directory=str(WEBAPP_DIR / "migrations"))
        db.engine.dispose()

    shutil.copy(empty_db, full_db)
    app = _make_app(full_db, static_dir)
    with app.app_context():
        populate_all()
        db.engine.dispose()

    return {"empty": empty_db, "full": full_db}


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    """Per-test safety net: no LLM key, no mail credentials, no NLTK download, uploads go to a temp dir."""
    from website import views, auth

    for var in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY") + MAIL_ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(views, "_chat_model", None)
    monkeypatch.setattr(views, "_chat_histories", {}, raising=False)
    monkeypatch.setattr(views, "_stopwords_cache", {"the", "and", "a", "to", "of", "in", "for", "with"})
    monkeypatch.setattr(auth.auth, "root_path", str(tmp_path / "upload_root"))

    def _no_network_download(*args, **kwargs):
        raise AssertionError("tests must not download NLTK data")

    monkeypatch.setattr(views.nltk, "download", _no_network_download)


def _app_from_template(template, tmp_path):
    db_file = tmp_path / "test.db"
    shutil.copy(template, db_file)
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    app = _make_app(db_file, static_dir)
    yield app
    with app.app_context():
        db.session.remove()
        db.engine.dispose()


@pytest.fixture
def app(template_dbs, tmp_path):
    """App backed by a private copy of the populated fixture database."""
    yield from _app_from_template(template_dbs["full"], tmp_path)


@pytest.fixture
def empty_app(template_dbs, tmp_path):
    """App backed by a private copy of a migrated but empty database."""
    yield from _app_from_template(template_dbs["empty"], tmp_path)


@pytest.fixture
def make_cli_app(template_dbs, tmp_path):
    """Build a fresh app on an empty DB copy *after* the caller has patched models.

    create_app() imports the loaders and path constants from website.models at call time, so patches to
    those module attributes must be in place before the app is built.
    """
    built = []

    def _build():
        db_file = tmp_path / f"cli{len(built)}.db"
        shutil.copy(template_dbs["empty"], db_file)
        static_dir = tmp_path / f"cli_static{len(built)}"
        static_dir.mkdir()
        app = _make_app(db_file, static_dir)
        built.append(app)
        return app

    yield _build
    for app in built:
        with app.app_context():
            db.session.remove()
            db.engine.dispose()


@pytest.fixture
def client(app):
    return app.test_client()


def create_user(app, email="user@example.com", password=TEST_PASSWORD, first_name="Test", last_name="User"):
    with app.app_context():
        user = models.User(
            email=email,
            firstName=first_name,
            lastName=last_name,
            phoneNum="0123456789",
            address="1 Test Street",
            password=generate_password_hash(password, method="scrypt"),
        )
        db.session.add(user)
        db.session.commit()
        return user.id


def login(client, email="user@example.com", password=TEST_PASSWORD):
    return client.post("/login", data={"email": email, "password": password})


@pytest.fixture
def user_id(app):
    return create_user(app)


@pytest.fixture
def auth_client(app, client, user_id):
    """Test client logged in as user@example.com (no saved job preferences)."""
    resp = login(client)
    assert resp.status_code == 302, "fixture login failed"
    return client


@pytest.fixture
def sample_job(app):
    """A real row from the fixture job data, as a dict of the fields used for preferences."""
    with app.app_context():
        job = models.JobDetail.query.filter(
            models.JobDetail.states.isnot(None), models.JobDetail.keyword.isnot(None)
        ).first()
        return {
            "id": job.id,
            "states": job.states,
            "employment_type": job.employment_type,
            "role": job.role,
            "subclass_description": job.subclass_description,
            "keyword": job.keyword,
        }


@pytest.fixture
def details_client(app, auth_client, user_id, sample_job):
    """Logged-in client whose user has saved preferences that match at least one fixture job."""
    first_skill = sample_job["keyword"].split(",")[0].strip()
    with app.app_context():
        db.session.add(models.userDetails(
            user_id=user_id,
            skills=first_skill,
            fieldOfStudy="Computer Science",
            location=sample_job["states"],
            role=sample_job["role"],
            category=sample_job["subclass_description"],
            employmentType=sample_job["employment_type"],
            qualification="Bachelor",
            yearsOfExp=2,
        ))
        db.session.commit()
    return auth_client
