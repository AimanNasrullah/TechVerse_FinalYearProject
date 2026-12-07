"""Tests for the CSV loaders in website/models.py and the flask CLI commands that wrap them."""
import csv
import os
import shutil
from datetime import date, datetime, time
from pathlib import Path

import pytest

import conftest
from conftest import FIXTURE_FILES
from website import config, db, models

# loader name, model, fixture key, module-level default path variable, CLI command
LOADERS = [
    ("populate_database", models.JobDetail, "jobs", "csv_file_path", "populate-db"),
    ("populateDashboard", models.dashboard, "dashboard", "dashboardFilePath", "populate-dbDashboard"),
    ("populateDashboardProgLang", models.dashboardProgLang, "dashboard_prog_lang",
     "dashboardProgLang_filePath", "populate-dbDashboardProgLang"),
    ("populateAssociationRules", models.AssociationRules, "association_rules",
     "associationFilePath", "populate-associationRules"),
    ("populateAssociationProgLang", models.AssociationRulesProgLang, "association_prog_lang",
     "associationProgLangFilePath", "populate-associationProgLang"),
    ("populateFrequentItemsets", models.FrequenItemsets, "frequent_itemsets",
     "frequentItemsetsFilePath", "populateFrequentItemsets"),
]
LOADER_IDS = [entry[0] for entry in LOADERS]

DEFAULT_FILENAMES = {
    "csv_file_path": "DataAfterCleanAndPreprocess.csv",
    "dashboardFilePath": "new_df_dashboard.csv",
    "dashboardProgLang_filePath": "new_df_dashboard_programmingLanguage.csv",
    "associationFilePath": "newAssociationRules.csv",
    "associationProgLangFilePath": "new_associationRulesProgLang.csv",
    "frequentItemsetsFilePath": "newFrequentItemsets.csv",
}


def fixture_rows(key):
    with open(FIXTURE_FILES[key], encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


# --------------------------------------------------------------------------- loaders

@pytest.mark.parametrize("loader, model, key, _path_var, _cmd", LOADERS, ids=LOADER_IDS)
def test_loader_inserts_every_fixture_row(empty_app, loader, model, key, _path_var, _cmd):
    with empty_app.app_context():
        assert model.query.count() == 0
        getattr(models, loader)(FIXTURE_FILES[key])
        assert model.query.count() == 50 == len(fixture_rows(key))


@pytest.mark.parametrize("loader, model, key, _path_var, _cmd", LOADERS, ids=LOADER_IDS)
def test_running_a_loader_twice_duplicates_rows(empty_app, loader, model, key, _path_var, _cmd):
    # Current behaviour: loaders are not idempotent, they simply append.
    with empty_app.app_context():
        getattr(models, loader)(FIXTURE_FILES[key])
        getattr(models, loader)(FIXTURE_FILES[key])
        assert model.query.count() == 100


def test_populate_database_converts_fields(empty_app):
    source = fixture_rows("jobs")[1]
    with empty_app.app_context():
        models.populate_database(FIXTURE_FILES["jobs"])
        job = db.session.get(models.JobDetail, 2)

        assert job.job_link == source["Job_Link"]
        assert job.job_title == source["cleaned_Job_Title"]
        assert job.company_name == source["Company_Name"]
        assert job.role == source["Role"]
        assert job.subclass_description == source["SubClass_Description"]
        assert job.keyword == source["keyword"]
        assert job.company_rating == 3.5
        assert (job.low_salary, job.high_salary, job.ave_salary) == (2800.0, 4200.0, 3500.0)
        assert all(isinstance(v, float) for v in (job.company_rating, job.low_salary, job.high_salary, job.ave_salary))
        assert job.extra_salarydesc == "per month"
        assert job.states == "kuala lumpur"
        assert job.formatted_date == datetime(2024, 3, 13, 5, 12, 46)
        assert job.date == date(2024, 3, 13)
        assert job.time == time(5, 12, 46)
        assert type(job.date) is date and type(job.time) is time and type(job.formatted_date) is datetime


def test_populate_database_empty_keyword_becomes_none(empty_app):
    rows = fixture_rows("jobs")
    blank_ids = [i + 1 for i, row in enumerate(rows) if not row["keyword"]]
    assert blank_ids, "fixture should contain at least one row without keywords"
    with empty_app.app_context():
        models.populate_database(FIXTURE_FILES["jobs"])
        for job_id in blank_ids:
            assert db.session.get(models.JobDetail, job_id).keyword is None


def test_populate_database_blank_values(empty_app, tmp_path):
    with open(FIXTURE_FILES["jobs"], encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        fieldnames, row = reader.fieldnames, next(reader)
    for field in ("rating", "low_salary", "high_salary", "ave_salary", "extra_salarydesc", "states",
                  "formatted_date", "date", "time", "keyword"):
        row[field] = ""
    path = tmp_path / "blank.csv"
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerow(row)

    with empty_app.app_context():
        models.populate_database(path)
        job = models.JobDetail.query.one()
        assert job.company_rating == 0
        assert (job.low_salary, job.high_salary, job.ave_salary) == (0, 0, 0)
        assert job.extra_salarydesc is None
        assert job.states is None
        assert job.formatted_date is None and job.date is None and job.time is None
        assert job.keyword is None
        assert job.job_link == row["Job_Link"]


def test_populate_dashboard_fields(empty_app):
    with empty_app.app_context():
        models.populateDashboard(FIXTURE_FILES["dashboard"])
        first = db.session.get(models.dashboard, 1)
        assert first.keyword == "sdn"
        assert first.count == 94 and isinstance(first.count, int)
        assert (first.lowSalary, first.highSalary, first.aveSalary) == (0.0, 0.0, 0.0)
        assert isinstance(first.aveSalary, float)


def test_populate_dashboard_prog_lang_fields(empty_app):
    with empty_app.app_context():
        models.populateDashboardProgLang(FIXTURE_FILES["dashboard_prog_lang"])
        first = db.session.get(models.dashboardProgLang, 1)
        assert first.keyword == "sql"
        assert first.noOfJobs == 10 and isinstance(first.noOfJobs, int)
        assert isinstance(first.lowSalary, float)
        # The unnamed pandas index column in the CSV is ignored, ids are assigned by the DB.
        assert first.id == 1


@pytest.mark.parametrize("loader, model, key", [
    ("populateAssociationRules", models.AssociationRules, "association_rules"),
    ("populateAssociationProgLang", models.AssociationRulesProgLang, "association_prog_lang"),
])
def test_association_rule_fields_are_numeric(empty_app, loader, model, key):
    source = fixture_rows(key)[0]
    numeric = {
        "antecedent_support": "antecedent support",
        "consequent_support": "consequent support",
        "support": "support",
        "confidence": "confidence",
        "lift": "lift",
        "leverage": "leverage",
        "conviction": "conviction",
        "zhangs_metric": "zhangs_metric",
    }
    with empty_app.app_context():
        getattr(models, loader)(FIXTURE_FILES[key])
        rule = db.session.get(model, 1)
        assert rule.antecedents == "frozenset({'html'})"
        assert rule.consequents == "frozenset({'css'})"
        for attr, column in numeric.items():
            value = getattr(rule, attr)
            assert isinstance(value, float), attr
            assert value == pytest.approx(float(source[column])), attr
        # Numeric columns must sort numerically in SQL, not as text.
        top = model.query.order_by(model.confidence.desc()).first()
        assert top.confidence == pytest.approx(max(float(r["confidence"]) for r in fixture_rows(key)))


def test_populate_frequent_itemsets_fields(empty_app):
    with empty_app.app_context():
        models.populateFrequentItemsets(FIXTURE_FILES["frequent_itemsets"])
        first = db.session.get(models.FrequenItemsets, 1)
        assert first.itemsets == "frozenset({'english'})"
        assert isinstance(first.support, float)
        assert first.support == pytest.approx(0.207067576)


@pytest.mark.parametrize("loader, header, missing", [
    ("populate_database", "Job_Link,Company_Name", "cleaned_Job_Title"),
    ("populateDashboard", "keyword,low_salary", "high_salary"),
    ("populateDashboardProgLang", "keyword,low_salary,high_salary,ave_salary", "count"),
    ("populateAssociationRules", "antecedents,consequents", "antecedent support"),
    ("populateAssociationProgLang", "antecedents,consequents,antecedent support", "consequent support"),
    ("populateFrequentItemsets", "itemsets", "support"),
])
def test_loader_missing_required_column_raises_key_error(empty_app, tmp_path, loader, header, missing):
    path = tmp_path / "bad.csv"
    values = ",".join("1" for _ in header.split(","))
    path.write_text(f"{header}\n{values}\n", encoding="utf-8")

    with empty_app.app_context():
        with pytest.raises(KeyError) as excinfo:
            getattr(models, loader)(path)
        assert excinfo.value.args[0] == missing
        db.session.rollback()


def test_loader_missing_file_raises(empty_app, tmp_path):
    with empty_app.app_context():
        with pytest.raises(FileNotFoundError):
            models.populateDashboard(tmp_path / "nope.csv")


# --------------------------------------------------------------------------- default paths

@pytest.mark.parametrize("path_var, filename", sorted(DEFAULT_FILENAMES.items()))
def test_default_data_paths_point_to_existing_repo_data_files(path_var, filename):
    path = getattr(models, path_var)
    assert isinstance(path, Path)
    assert path == config.DATA_DIR / filename
    assert path.is_file(), f"{path} is missing"
    if os.environ.get("DATA_DIR"):
        pytest.skip("DATA_DIR overridden in the environment; repo-location check not applicable")
    repo_data = config.REPO_ROOT / "DATA"
    assert path.resolve().parent == repo_data.resolve()
    assert path.resolve().is_relative_to(conftest.WEBAPP_DIR.parent.resolve())


# --------------------------------------------------------------------------- schema / migrations

RESET_COLUMNS = {"reset_code_hash", "reset_code_expires", "reset_attempts"}


def _user_columns():
    import sqlalchemy as sa
    return {c["name"]: c for c in sa.inspect(db.engine).get_columns("user")}


def test_migrated_schema_matches_models(empty_app):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    with empty_app.app_context(), db.engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), db.metadata)
    assert diff == []


def test_user_password_reset_columns(empty_app):
    import sqlalchemy as sa

    with empty_app.app_context():
        cols = _user_columns()
        assert RESET_COLUMNS <= set(cols)
        assert all(cols[name]["nullable"] for name in RESET_COLUMNS)
        assert isinstance(cols["reset_code_hash"]["type"], sa.String) and cols["reset_code_hash"]["type"].length == 300
        assert isinstance(cols["reset_code_expires"]["type"], sa.DateTime)
        assert isinstance(cols["reset_attempts"]["type"], sa.Integer)

        user = models.User(email="a@example.com", password="x")
        db.session.add(user)
        db.session.commit()
        assert user.reset_attempts == 0
        assert user.reset_code_hash is None and user.reset_code_expires is None


@pytest.fixture
def keep_logging_config():
    """migrations/env.py calls logging.config.fileConfig, which disables every logger created so far
    (including the app logger other tests read through caplog). Restore them afterwards."""
    import logging

    loggers = [l for l in logging.root.manager.loggerDict.values() if isinstance(l, logging.Logger)]
    disabled = {l: l.disabled for l in loggers}
    root_level, root_handlers = logging.root.level, list(logging.root.handlers)
    yield
    for logger, state in disabled.items():
        logger.disabled = state
    logging.root.setLevel(root_level)
    logging.root.handlers[:] = root_handlers


def test_password_reset_migration_downgrades_and_upgrades(empty_app, keep_logging_config):
    from flask_migrate import downgrade, upgrade

    directory = str(conftest.WEBAPP_DIR / "migrations")
    with empty_app.app_context():
        downgrade(directory=directory, revision="-1")
        cols = set(_user_columns())
        assert not RESET_COLUMNS & cols
        assert {"email", "password", "image_path"} <= cols
        upgrade(directory=directory)
        assert RESET_COLUMNS <= set(_user_columns())


def test_app_logger_still_enabled_after_migrations(empty_app):
    assert not empty_app.logger.disabled


def test_job_detail_has_single_formatted_date_column():
    import inspect

    names = [c.name for c in models.JobDetail.__table__.columns]
    assert names.count("formatted_date") == 1
    assert inspect.getsource(models.JobDetail).count("formatted_date = db.Column") == 1


# --------------------------------------------------------------------------- CLI commands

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
        app = conftest._make_app(db_file, static_dir)
        built.append(app)
        return app

    yield _build
    for app in built:
        with app.app_context():
            db.session.remove()
            db.engine.dispose()


def test_all_populate_commands_are_registered(empty_app):
    expected = {entry[4] for entry in LOADERS}
    assert expected <= set(empty_app.cli.commands)


@pytest.mark.parametrize("loader, model, key, path_var, command", LOADERS, ids=[e[4] for e in LOADERS])
def test_populate_command_loads_patched_path(make_cli_app, monkeypatch, loader, model, key, path_var, command):
    for _, _, other_key, other_var, _ in LOADERS:
        monkeypatch.setattr(models, other_var, FIXTURE_FILES[other_key])
    app = make_cli_app()

    result = app.test_cli_runner().invoke(args=[command])

    assert result.exit_code == 0, result.output
    assert "Database populated successfully." in result.output
    with app.app_context():
        assert model.query.count() == 50
        others = [m for _, m, _, _, _ in LOADERS if m is not model]
        assert all(m.query.count() == 0 for m in others)


@pytest.mark.parametrize("loader, model, key, path_var, command", LOADERS, ids=[e[4] for e in LOADERS])
def test_populate_command_uses_default_data_path(make_cli_app, monkeypatch, loader, model, key, path_var, command):
    calls = []
    monkeypatch.setattr(models, loader, lambda path: calls.append(path))
    app = make_cli_app()

    result = app.test_cli_runner().invoke(args=[command])

    assert result.exit_code == 0, result.output
    assert calls == [config.DATA_DIR / DEFAULT_FILENAMES[path_var]]
