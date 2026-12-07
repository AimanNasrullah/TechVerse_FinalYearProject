import os

from conftest import SCRUBBED_ENV_VARS
from website import config, models


def test_developer_environment_is_kept_out():
    # A developer's WebApp/.env must not leak settings or API keys into the test session.
    assert [v for v in SCRUBBED_ENV_VARS if v in os.environ] == []
    assert config.get_config()["SQLALCHEMY_DATABASE_URI"] == "sqlite:///techverse.db"


def test_fixture_database_is_populated(app):
    with app.app_context():
        assert models.JobDetail.query.count() == 50
        assert models.dashboard.query.count() == 50
        assert models.dashboardProgLang.query.count() == 50
        assert models.AssociationRules.query.count() == 50
        assert models.AssociationRulesProgLang.query.count() == 50
        assert models.FrequenItemsets.query.count() == 50


def test_empty_database_has_schema_but_no_rows(empty_app):
    with empty_app.app_context():
        assert models.User.query.count() == 0
        assert models.JobDetail.query.count() == 0


def test_each_test_gets_its_own_database(app, user_id):
    with app.app_context():
        assert models.User.query.count() == 1


def test_previous_test_user_is_not_visible(app):
    with app.app_context():
        assert models.User.query.count() == 0


def test_dashboard_renders_for_logged_in_user(auth_client):
    assert auth_client.get("/").status_code == 200
