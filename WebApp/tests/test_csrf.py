"""CSRF protection, exercised with Flask-WTF enabled (the rest of the suite turns it off)."""
import re
import shutil
from pathlib import Path

import pytest
from werkzeug.security import check_password_hash

from conftest import TEST_PASSWORD, _make_app, create_user
from website import db, models

TOKEN_FIELD = re.compile(r'<input type="hidden" name="csrf_token" value="([^"]+)">')
TOKEN_META = re.compile(r'<meta name="csrf-token" content="([^"]+)" />')
POST_FORM = re.compile(r"<form\b[^>]*method=[\"']post[\"'][^>]*>(.*?)</form>", re.IGNORECASE | re.DOTALL)


@pytest.fixture
def csrf_app(template_dbs, tmp_path):
    db_file = tmp_path / "csrf.db"
    shutil.copy(template_dbs["full"], db_file)
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    app = _make_app(db_file, static_dir, extra={"WTF_CSRF_ENABLED": True})
    yield app
    with app.app_context():
        db.session.remove()
        db.engine.dispose()


@pytest.fixture
def csrf_client(csrf_app):
    create_user(csrf_app)
    return csrf_app.test_client()


def _token(client, page):
    body = client.get(page).get_data(as_text=True)
    match = TOKEN_FIELD.search(body) or TOKEN_META.search(body)
    assert match, f"no CSRF token on {page}"
    return match.group(1)


def _login(client):
    return client.post("/login", data={"email": "user@example.com", "password": TEST_PASSWORD,
                                       "csrf_token": _token(client, "/login")})


def test_login_without_token_is_rejected(csrf_client):
    resp = csrf_client.post("/login", data={"email": "user@example.com", "password": TEST_PASSWORD})
    assert resp.status_code == 400
    assert "session expired" in resp.get_data(as_text=True)
    assert csrf_client.get("/").status_code == 302  # still logged out


def test_login_with_token_works(csrf_client):
    resp = _login(csrf_client)
    assert resp.status_code == 302 and resp.headers["Location"] == "/"


def test_login_with_forged_token_is_rejected(csrf_client):
    resp = csrf_client.post("/login", data={"email": "user@example.com", "password": TEST_PASSWORD,
                                            "csrf_token": "forged"})
    assert resp.status_code == 400


def test_profile_update_without_token_is_rejected_and_changes_nothing(csrf_app, csrf_client):
    assert _login(csrf_client).status_code == 302
    resp = csrf_client.post("/update_profile", data={"firstName": "Hacked", "lastName": "X",
                                                     "email": "attacker@example.com", "phoneNum": "1",
                                                     "address": "a"})
    assert resp.status_code == 400
    with csrf_app.app_context():
        user = models.User.query.one()
        assert (user.firstName, user.email) == ("Test", "user@example.com")


def test_profile_update_with_token_from_profile_page_works(csrf_app, csrf_client):
    assert _login(csrf_client).status_code == 302
    token = _token(csrf_client, "/profile")
    resp = csrf_client.post("/update_profile", data={"firstName": "Changed", "lastName": "User",
                                                     "email": "user@example.com", "phoneNum": "1",
                                                     "address": "a", "csrf_token": token})
    assert resp.status_code == 302
    with csrf_app.app_context():
        assert models.User.query.one().firstName == "Changed"


def test_sign_up_without_token_returns_json_error(csrf_app, csrf_client):
    resp = csrf_client.post("/sign-up", data={"email": "new@example.com", "firstName": "New",
                                              "password1": "Long-Password-1", "password2": "Long-Password-1"})
    assert resp.status_code == 400
    assert resp.get_json()["success"] is False
    with csrf_app.app_context():
        assert models.User.query.filter_by(email="new@example.com").first() is None


def test_sign_up_with_token_from_page_works(csrf_app, csrf_client):
    token = _token(csrf_client, "/sign-up")
    resp = csrf_client.post("/sign-up", data={"email": "new@example.com", "firstName": "New",
                                              "password1": "Long-Password-1", "password2": "Long-Password-1",
                                              "csrf_token": token})
    assert resp.get_json()["success"] is True


def test_chat_requires_csrf_header(csrf_client):
    assert _login(csrf_client).status_code == 302
    assert csrf_client.post("/chat", json={"message": "hi"}).status_code == 400
    token = _token(csrf_client, "/profile")
    # With a valid token the request reaches the view (503: no LLM configured in tests).
    assert csrf_client.post("/chat", json={"message": "hi"}, headers={"X-CSRFToken": token}).status_code == 503


def test_password_reset_flow_forms_carry_tokens(csrf_app, csrf_client, monkeypatch):
    from website import auth as auth_module
    sent = []
    monkeypatch.setattr(auth_module, "generate_verification_code", lambda: "135790")
    monkeypatch.setattr(auth_module, "send_email", lambda *a, **k: sent.append(a))

    resp = csrf_client.post("/forgot_password", data={"email": "user@example.com",
                                                      "csrf_token": _token(csrf_client, "/forgot_password")})
    assert resp.status_code == 302 and len(sent) == 1
    verify_url = resp.headers["Location"]
    resp = csrf_client.post(verify_url, data={"code": "135790", "csrf_token": _token(csrf_client, verify_url)})
    assert resp.status_code == 302 and resp.headers["Location"] == "/reset_password"
    resp = csrf_client.post("/reset_password", data={"password": "Brand-New-Pass-1",
                                                     "confirm_password": "Brand-New-Pass-1",
                                                     "csrf_token": _token(csrf_client, "/reset_password")})
    assert resp.status_code == 302 and resp.headers["Location"] == "/login"
    with csrf_app.app_context():
        assert check_password_hash(models.User.query.one().password, "Brand-New-Pass-1")


TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "website" / "templates"


@pytest.mark.parametrize("template", sorted(p.name for p in TEMPLATES_DIR.glob("*.html")))
def test_every_post_form_in_templates_has_a_csrf_field(template):
    source = (TEMPLATES_DIR / template).read_text(encoding="utf-8")
    for form_body in POST_FORM.findall(source):
        assert 'name="csrf_token"' in form_body, f"{template}: POST form without csrf_token"


def test_fetch_and_ajax_posts_send_the_token():
    sign_up = (TEMPLATES_DIR / "sign_up.html").read_text(encoding="utf-8")
    base = (TEMPLATES_DIR / "base.html").read_text(encoding="utf-8")
    # sign-up gathers FormData from #form-front, which carries the hidden csrf_token field
    front = re.search(r'<form id="form-front".*?</form>', sign_up, re.DOTALL).group(0)
    assert 'name="csrf_token"' in front
    assert "'X-CSRFToken'" in base and 'name="csrf-token"' in base
