"""Tests for `flask seed` (website/seed.py): load every data table, skip loaded ones, --reset reloads."""
import csv

import pytest

import conftest
from conftest import FIXTURE_FILES, create_user
from website import config, db, models, seed

# fixture key per models path variable, in SEED_TABLES order
FIXTURE_KEYS = {
    "csv_file_path": "jobs",
    "dashboardFilePath": "dashboard",
    "dashboardProgLang_filePath": "dashboard_prog_lang",
    "associationFilePath": "association_rules",
    "associationProgLangFilePath": "association_prog_lang",
    "frequentItemsetsFilePath": "frequent_itemsets",
}
DATA_MODELS = [model for _, model, _, _ in seed.SEED_TABLES]
LABELS = [label for label, _, _, _ in seed.SEED_TABLES]


@pytest.fixture
def fixture_paths(monkeypatch):
    """Point every default data path at the 50-row fixture CSVs."""
    for path_var, key in FIXTURE_KEYS.items():
        monkeypatch.setattr(models, path_var, FIXTURE_FILES[key])


@pytest.fixture
def seed_app(make_cli_app, fixture_paths):
    return make_cli_app()


def run_seed(app, *args):
    return app.test_cli_runner().invoke(args=["seed", *args])


def counts(app):
    with app.app_context():
        return [model.query.count() for model in DATA_MODELS]


def output_rows(result):
    """{label: (action, rows)} parsed from the per-table lines of the seed output."""
    rows = {}
    for line in result.output.splitlines():
        for label in LABELS:
            if line.startswith(label + " "):
                action, number, _ = line[len(label):].split()
                rows[label] = (action, int(number))
    return rows


def first_fixture_job_link():
    with open(FIXTURE_FILES["jobs"], encoding="utf-8", newline="") as fh:
        return next(csv.DictReader(fh))["Job_Link"]


def test_seed_table_list_covers_every_loader_and_data_model():
    assert [path_var for _, _, _, path_var in seed.SEED_TABLES] == list(FIXTURE_KEYS)
    assert {loader for _, _, loader, _ in seed.SEED_TABLES} == {
        "populate_database", "populateDashboard", "populateDashboardProgLang",
        "populateAssociationRules", "populateAssociationProgLang", "populateFrequentItemsets"}
    assert len(set(DATA_MODELS)) == 6 and models.User not in DATA_MODELS and models.userDetails not in DATA_MODELS


def test_seed_command_is_registered_next_to_the_old_populate_commands(empty_app):
    commands = set(empty_app.cli.commands)
    assert "seed" in commands
    assert {"populate-db", "populate-dbDashboard", "populate-dbDashboardProgLang", "populate-associationRules",
            "populate-associationProgLang", "populateFrequentItemsets"} <= commands


def test_seed_help_mentions_reset(empty_app):
    result = empty_app.test_cli_runner().invoke(args=["seed", "--help"])
    assert result.exit_code == 0
    assert "--reset" in result.output and "skips tables that already have rows" in result.output


def test_seed_loads_every_table_into_an_empty_database(seed_app):
    result = run_seed(seed_app)

    assert result.exit_code == 0, result.output
    assert counts(seed_app) == [50] * 6
    assert output_rows(result) == {label: ("loaded", 50) for label in LABELS}
    assert "Seeding complete." in result.output


def test_seed_twice_skips_everything_and_does_not_duplicate(seed_app):
    assert run_seed(seed_app).exit_code == 0

    result = run_seed(seed_app)

    assert result.exit_code == 0, result.output
    assert counts(seed_app) == [50] * 6
    assert output_rows(result) == {label: ("skipped", 50) for label in LABELS}
    assert "6 table(s) already had data" in result.output and "--reset" in result.output
    assert "Seeding complete." not in result.output


def test_seed_fills_only_the_tables_that_are_still_empty(seed_app):
    with seed_app.app_context():
        models.populateDashboard(FIXTURE_FILES["dashboard"])
        models.populateDashboard(FIXTURE_FILES["dashboard"])  # legacy command run twice: 100 rows

    result = run_seed(seed_app)

    assert result.exit_code == 0, result.output
    rows = output_rows(result)
    assert rows.pop("skill salaries") == ("skipped", 100)
    assert set(rows.values()) == {("loaded", 50)}
    assert counts(seed_app) == [50, 100, 50, 50, 50, 50]
    assert "1 table(s) already had data" in result.output


def test_seed_reset_reloads_every_table_without_duplicates(seed_app):
    with seed_app.app_context():
        models.populateDashboard(FIXTURE_FILES["dashboard"])
        models.populateDashboard(FIXTURE_FILES["dashboard"])
    assert run_seed(seed_app).exit_code == 0

    result = run_seed(seed_app, "--reset")

    assert result.exit_code == 0, result.output
    assert counts(seed_app) == [50] * 6
    assert output_rows(result) == {label: ("reloaded", 50) for label in LABELS}
    with seed_app.app_context():
        # Old rows really were replaced: the first job is the first fixture row again.
        first = models.JobDetail.query.order_by(models.JobDetail.id).first()
        assert first.job_link == first_fixture_job_link()


def test_seed_reset_on_an_empty_database_just_loads(seed_app):
    result = run_seed(seed_app, "--reset")
    assert result.exit_code == 0, result.output
    assert output_rows(result) == {label: ("loaded", 50) for label in LABELS}


def test_seed_reset_keeps_users_and_their_preferences(seed_app):
    user_id = create_user(seed_app)
    with seed_app.app_context():
        db.session.add(models.userDetails(user_id=user_id, skills="python", location="selangor"))
        db.session.commit()
    assert run_seed(seed_app).exit_code == 0

    assert run_seed(seed_app, "--reset").exit_code == 0

    with seed_app.app_context():
        assert models.User.query.count() == 1
        assert models.userDetails.query.one().user_id == user_id


def test_seed_reset_failure_leaves_that_table_unchanged(seed_app, monkeypatch, tmp_path):
    assert run_seed(seed_app).exit_code == 0
    bad = tmp_path / "bad_rules.csv"
    bad.write_text("antecedents,consequents\nx,y\n", encoding="utf-8")
    monkeypatch.setattr(models, "associationFilePath", bad)

    result = run_seed(seed_app, "--reset")

    assert result.exit_code == 1
    assert "Loading association rules from bad_rules.csv failed (KeyError" in result.output
    assert "left unchanged" in result.output
    # The failing table still has its old rows; the tables before it were reloaded, the ones after untouched.
    assert counts(seed_app) == [50] * 6
    rows = output_rows(result)
    assert rows == {}  # the summary is only printed when every table succeeded


def test_seed_missing_data_file_fails_before_changing_anything(seed_app, monkeypatch, tmp_path):
    missing = tmp_path / "nope.csv"
    monkeypatch.setattr(models, "frequentItemsetsFilePath", missing)

    result = run_seed(seed_app)

    assert result.exit_code == 1
    assert "Missing data file(s)" in result.output and "nope.csv" in result.output and "DATA_DIR" in result.output
    assert counts(seed_app) == [0] * 6


def test_seed_missing_file_is_fine_for_a_table_that_is_skipped(seed_app, monkeypatch, tmp_path):
    with seed_app.app_context():
        models.populateFrequentItemsets(FIXTURE_FILES["frequent_itemsets"])
    monkeypatch.setattr(models, "frequentItemsetsFilePath", tmp_path / "nope.csv")

    result = run_seed(seed_app)

    assert result.exit_code == 0, result.output
    assert counts(seed_app) == [50] * 6
    # ...but --reset needs every file.
    assert run_seed(seed_app, "--reset").exit_code == 1


def test_seed_without_schema_tells_you_to_run_db_upgrade(tmp_path, fixture_paths):
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    app = conftest._make_app(tmp_path / "no_schema.db", static_dir)
    try:
        result = run_seed(app)
        assert result.exit_code == 1
        assert "Missing table(s)" in result.output and "db upgrade" in result.output
    finally:
        with app.app_context():
            db.engine.dispose()


def test_seed_uses_the_default_data_paths(make_cli_app, monkeypatch):
    calls = []
    for _, _, loader, _ in seed.SEED_TABLES:
        monkeypatch.setattr(models, loader, calls.append)
    app = make_cli_app()

    result = run_seed(app)

    assert result.exit_code == 0, result.output
    assert calls == [config.DATA_DIR / FIXTURE_FILES[key].name for key in FIXTURE_KEYS.values()]
