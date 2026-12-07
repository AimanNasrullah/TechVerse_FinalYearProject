"""Tests for the auth blueprint: login/logout, sign-up, profile picture upload and password reset."""
import base64
import html
import io
import logging
import re
import smtplib
import socket
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from werkzeug.security import check_password_hash

from conftest import TEST_PASSWORD, WEBAPP_DIR, create_user, login
from website import auth as auth_module
from website import models

# A real 1x1 PNG.
PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
REPO_PROPIC_DIR = WEBAPP_DIR / "website" / "static" / "images" / "propic"
STORED_IMAGE_RE = re.compile(r"^\.\./static/images/propic/([0-9a-f]{32})\.(png|jpg|jpeg|gif)$")


def signup_form(**overrides):
    form = {
        "email": "new.user@example.com",
        "firstName": "New",
        "lastName": "User",
        "phoneNum": "0198765432",
        "address": "2 Signup Road",
        "github": "https://github.com/newuser",
        "instagram": "",
        "facebook": "",
        "linkedin": "",
        "x": "",
        "password1": "Sign-up-Pass-1",
        "password2": "Sign-up-Pass-1",
    }
    form.update(overrides)
    return form


def shown(resp, message):
    """The flash message is displayed on the rendered page (rendering consumes it from the session)."""
    return html.escape(message) in resp.get_data(as_text=True)


def flashes(client):
    with client.session_transaction() as sess:
        return list(sess.get("_flashes", []))


def get_user(app, email):
    with app.app_context():
        user = models.User.query.filter_by(email=email).first()
        if user is not None:
            models.db.session.expunge(user)
        return user


def user_count(app):
    with app.app_context():
        return models.User.query.count()


def propic_dir(tmp_path):
    return tmp_path / "upload_root" / "static" / "images" / "propic"


def stored_image_file(tmp_path, image_path):
    """Check image_path has the random-name format and return the saved file."""
    match = STORED_IMAGE_RE.match(image_path or "")
    assert match, image_path
    return propic_dir(tmp_path) / f"{match.group(1)}.{match.group(2)}"


@pytest.fixture
def no_network(monkeypatch):
    """Fail loudly if anything tries to open a socket."""
    def _blocked(*args, **kwargs):
        raise AssertionError("tests must not open network connections")

    monkeypatch.setattr(socket, "create_connection", _blocked)
    monkeypatch.setattr(socket.socket, "connect", _blocked)


class FakeSMTP:
    """Stand-in for smtplib.SMTP. Method signatures mirror the real class (checked by
    test_fake_smtp_matches_real_signatures) so that wrong calls fail here exactly as they would in production."""
    instances = []

    def __init__(self, host="", port=0, local_hostname=None, timeout=None, source_address=None):
        self.host, self.port = host, port
        self.calls = []
        self.sent = []
        self.login_args = None
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        # the real SMTP.__exit__ sends QUIT and closes the connection
        self.calls.append("quit")

    def starttls(self, *, context=None):
        self.calls.append("starttls")

    def login(self, user, password, *, initial_response_ok=True):
        self.calls.append("login")
        self.login_args = (user, password)

    def sendmail(self, from_addr, to_addrs, msg, mail_options=(), rcpt_options=()):
        self.calls.append("sendmail")
        self.sent.append((from_addr, to_addrs, msg))

    def quit(self):
        self.calls.append("quit")


@pytest.fixture
def fake_smtp(monkeypatch, no_network):
    monkeypatch.setattr(FakeSMTP, "instances", [])
    monkeypatch.setattr(auth_module.smtplib, "SMTP", FakeSMTP)
    return FakeSMTP


MAIL_SETTINGS = {
    "MAIL_SERVER": "smtp.example.com",
    "MAIL_PORT": 2525,
    "MAIL_USE_TLS": True,
    "MAIL_USERNAME": "mailer@example.com",
    "MAIL_PASSWORD": "test-mail-password",
    "MAIL_SENDER": "noreply@example.com",
}


@pytest.fixture
def mail_config(app):
    app.config.update(MAIL_SETTINGS)
    return app


@pytest.mark.parametrize("name", ["__init__", "__enter__", "__exit__", "starttls", "login", "sendmail", "quit"])
def test_fake_smtp_matches_real_signatures(name):
    import inspect

    def shape(func):
        return [(p.name, p.kind) for p in inspect.signature(func).parameters.values()]

    assert shape(getattr(FakeSMTP, name)) == shape(getattr(smtplib.SMTP, name))


# --------------------------------------------------------------------------- login / logout

def test_login_page_renders(client):
    resp = client.get("/login")
    assert resp.status_code == 200
    assert b"Log In" in resp.data
    assert b'name="email"' in resp.data and b'name="password"' in resp.data


def test_protected_page_redirects_anonymous_user_to_login(client):
    resp = client.get("/")
    assert resp.status_code == 302
    assert resp.headers["Location"].startswith("/login")


def test_login_success_redirects_home_and_keeps_session(client, user_id):
    resp = login(client)
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/"
    assert ("success", "Logged in successfully!") in flashes(client)
    with client.session_transaction() as sess:
        assert sess["_user_id"] == str(user_id)

    assert client.get("/").status_code == 200


LOGIN_FAILED = "Incorrect email or password."
# CSRF tokens embed a per-second timestamp, so two otherwise identical pages can differ in them.
CSRF_TOKEN_RE = re.compile(rb'(name="csrf_token" value="|name="csrf-token" content=")[^"]*"')


def without_csrf_tokens(page):
    return CSRF_TOKEN_RE.sub(rb'\1"', page)


def test_login_wrong_password_stays_on_login_with_flash(client, user_id):
    resp = login(client, password="wrong-password")
    assert resp.status_code == 200
    assert b"Log In" in resp.data
    assert LOGIN_FAILED.encode() in resp.data
    with client.session_transaction() as sess:
        assert "_user_id" not in sess
    assert client.get("/").status_code == 302


def test_login_unknown_email_shows_same_flash_as_wrong_password(client, user_id):
    # One generic message, so the login form does not reveal which emails have accounts.
    unknown = login(client, email="nobody@example.com")
    wrong_password = login(client, password="wrong-password")

    assert unknown.status_code == wrong_password.status_code == 200
    assert LOGIN_FAILED.encode() in unknown.data
    assert without_csrf_tokens(unknown.data) == without_csrf_tokens(wrong_password.data)
    for old_message in (b"Email does not exist", b"Incorrect password, try again."):
        assert old_message not in unknown.data + wrong_password.data
    with client.session_transaction() as sess:
        assert "_user_id" not in sess


@pytest.mark.parametrize("data", [
    {"email": "user@example.com"},
    {"email": "user@example.com", "password": ""},
    {"password": TEST_PASSWORD},
    {"email": "", "password": TEST_PASSWORD},
    {},
], ids=["no-password-field", "empty-password", "no-email-field", "empty-email", "empty-form"])
def test_login_missing_fields_is_a_failed_login_not_500(client, user_id, data):
    resp = client.post("/login", data=data)
    assert resp.status_code == 200
    assert LOGIN_FAILED.encode() in resp.data
    with client.session_transaction() as sess:
        assert "_user_id" not in sess


def test_logout_redirects_to_login_and_ends_session(auth_client):
    assert auth_client.get("/").status_code == 200

    resp = auth_client.get("/logout")
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/login"

    resp = auth_client.get("/")
    assert resp.status_code == 302
    assert resp.headers["Location"].startswith("/login")


def test_logout_requires_login(client):
    resp = client.get("/logout")
    assert resp.status_code == 302
    assert resp.headers["Location"].startswith("/login")


# --------------------------------------------------------------------------- sign-up

def test_sign_up_page_renders(client):
    resp = client.get("/sign-up")
    assert resp.status_code == 200
    for field in ("email", "firstName", "password1", "password2", "image"):
        assert f'name="{field}"'.encode() in resp.data, field


def test_sign_up_success_creates_hashed_user_and_logs_in(app, client):
    form = signup_form()
    resp = client.post("/sign-up", data=form)

    assert resp.status_code == 200
    assert resp.get_json() == {"success": True, "message": "Account created successfully."}

    user = get_user(app, form["email"])
    assert user is not None
    assert user.firstName == "New" and user.lastName == "User"
    assert user.phoneNum == form["phoneNum"] and user.address == form["address"]
    assert user.github == form["github"]
    assert user.image_path is None
    assert user.password != form["password1"]
    assert form["password1"] not in user.password
    assert user.password.startswith("scrypt:")
    assert check_password_hash(user.password, form["password1"])

    assert ("success", "Account created!") in flashes(client)
    with client.session_transaction() as sess:
        assert sess["_user_id"] == str(user.id)
    assert client.get("/").status_code == 200


def test_signed_up_user_can_log_in_again(app, client):
    form = signup_form()
    client.post("/sign-up", data=form)
    client.get("/logout")

    resp = login(client, email=form["email"], password=form["password1"])
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/"


@pytest.mark.parametrize(
    "overrides, expected_error",
    [
        ({"email": "a@b"}, "Email must be greater than 3 characters."),
        ({"email": ""}, "Email must be greater than 3 characters."),
        ({"firstName": "A"}, "Name must be greater than 1 character."),
        ({"firstName": ""}, "Name must be greater than 1 character."),
        ({"password2": "Different-Pass-1"}, "Passwords don't match."),
        ({"password1": "short", "password2": "short"}, "Password must be at least 7 characters."),
        ({"password1": "", "password2": ""}, "Password must be at least 7 characters."),
    ],
    ids=["short-email", "missing-email", "short-name", "missing-name", "mismatch", "short-password", "no-password"],
)
def test_sign_up_validation_failures(app, client, overrides, expected_error):
    resp = client.post("/sign-up", data=signup_form(**overrides))

    assert resp.status_code == 200
    assert resp.get_json() == {"success": False, "message": "Validation errors occurred."}
    assert ("error", expected_error) in flashes(client)
    assert user_count(app) == 0
    with client.session_transaction() as sess:
        assert "_user_id" not in sess


def test_validate_form_collects_every_error():
    errors = auth_module.validate_form("a", "", "abc", "xyz")
    assert errors == [
        "Email must be greater than 3 characters.",
        "Name must be greater than 1 character.",
        "Passwords don't match.",
        "Password must be at least 7 characters.",
    ]
    assert auth_module.validate_form("ok@example.com", "Ok", "Long-enough", "Long-enough") == []


def test_sign_up_duplicate_email_is_rejected(app, client, user_id):
    resp = client.post("/sign-up", data=signup_form(email="user@example.com"))

    assert resp.status_code == 200
    assert resp.get_json()["success"] is False
    assert ("error", "Email already exists.") in flashes(client)
    assert user_count(app) == 1
    # The original account is untouched.
    original = get_user(app, "user@example.com")
    assert original.id == user_id
    assert check_password_hash(original.password, TEST_PASSWORD)


def test_sign_up_does_not_log_form_data(client, capsys, caplog):
    caplog.set_level(logging.DEBUG)
    form = signup_form(password1="Very-Secret-Pass-9", password2="Very-Secret-Pass-9")
    client.post("/sign-up", data=form)
    client.post("/sign-up", data=signup_form(email="other@example.com", password1="Very-Secret-Pass-9",
                                             password2="Mismatch-Pass-9"))
    captured = capsys.readouterr()
    output = captured.out + captured.err + caplog.text
    for value in ("Very-Secret-Pass-9", "Mismatch-Pass-9", "0198765432", "2 Signup Road"):
        assert value not in output


def test_sign_up_with_image_stores_file_under_random_name(app, client, tmp_path):
    filename = "pytest_signup_avatar.png"
    data = signup_form()
    data["image"] = (io.BytesIO(PNG_BYTES), filename)

    resp = client.post("/sign-up", data=data, content_type="multipart/form-data")

    assert resp.get_json()["success"] is True
    user = get_user(app, data["email"])
    saved = stored_image_file(tmp_path, user.image_path)
    assert saved.read_bytes() == PNG_BYTES
    assert [p.name for p in propic_dir(tmp_path).iterdir()] == [saved.name]
    assert not (REPO_PROPIC_DIR / filename).exists()
    assert not (REPO_PROPIC_DIR / saved.name).exists()


def test_sign_up_image_client_filename_is_not_used(app, client, tmp_path):
    data = signup_form()
    data["image"] = (io.BytesIO(PNG_BYTES), "../../evil name.PNG")

    resp = client.post("/sign-up", data=data, content_type="multipart/form-data")

    assert resp.get_json()["success"] is True
    saved = stored_image_file(tmp_path, get_user(app, data["email"]).image_path)
    assert saved.suffix == ".png"  # extension kept, lowercased
    assert saved.exists()
    written = [p for p in (tmp_path / "upload_root").rglob("*") if p.is_file()]
    assert written == [saved]


def test_uploads_with_same_name_do_not_overwrite_each_other(app, client, tmp_path):
    paths = []
    for i, content in enumerate((PNG_BYTES, PNG_BYTES + b"second")):
        data = signup_form(email=f"user{i}@example.com")
        data["image"] = (io.BytesIO(content), "avatar.png")
        assert client.post("/sign-up", data=data, content_type="multipart/form-data").get_json()["success"] is True
        client.get("/logout")
        paths.append(stored_image_file(tmp_path, get_user(app, data["email"]).image_path))

    assert paths[0] != paths[1]
    assert paths[0].read_bytes() == PNG_BYTES
    assert paths[1].read_bytes() == PNG_BYTES + b"second"


@pytest.mark.parametrize("filename", ["page.html", "malware.exe", "avatar.png.exe", "noextension"])
def test_sign_up_rejects_disallowed_image_type(app, client, tmp_path, filename):
    data = signup_form()
    data["image"] = (io.BytesIO(b"<script>alert(1)</script>"), filename)

    resp = client.post("/sign-up", data=data, content_type="multipart/form-data")

    assert resp.status_code == 200
    assert resp.get_json() == {"success": False, "message": "Invalid file type."}
    assert ("error", "Invalid file type. Allowed: png, jpg, jpeg, gif.") in flashes(client)
    assert user_count(app) == 0
    assert not (tmp_path / "upload_root").exists()
    with client.session_transaction() as sess:
        assert "_user_id" not in sess


def test_sign_up_failed_image_save_creates_no_user(app, client, monkeypatch, caplog):
    def _broken_save(self, *args, **kwargs):
        raise OSError("disk full")

    from werkzeug.datastructures import FileStorage
    monkeypatch.setattr(FileStorage, "save", _broken_save)
    data = signup_form()
    data["image"] = (io.BytesIO(PNG_BYTES), "avatar.png")

    resp = client.post("/sign-up", data=data, content_type="multipart/form-data")

    assert resp.get_json() == {"success": False, "message": "Failed to upload image."}
    assert user_count(app) == 0
    assert "disk full" in caplog.text


def test_upload_larger_than_limit_is_rejected_with_413(app, client, tmp_path):
    assert app.config["MAX_CONTENT_LENGTH"] == 2 * 1024 * 1024
    data = signup_form()
    data["image"] = (io.BytesIO(b"\0" * (2 * 1024 * 1024 + 1)), "huge.png")

    resp = client.post("/sign-up", data=data, content_type="multipart/form-data")

    assert resp.status_code == 413
    assert user_count(app) == 0
    assert not (tmp_path / "upload_root").exists()


def test_profile_pic_larger_than_limit_is_rejected_with_413(app, auth_client, tmp_path):
    resp = auth_client.post(
        "/update_profilePic",
        data={"profile_pic": (io.BytesIO(b"\0" * (2 * 1024 * 1024 + 1)), "huge.png")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 413
    assert get_user(app, "user@example.com").image_path is None
    assert not (tmp_path / "upload_root").exists()


# --------------------------------------------------------------------------- profile picture

def test_update_profile_pic_saves_file_and_updates_user(app, auth_client, user_id, tmp_path):
    filename = "pytest_new_profile_pic.png"
    resp = auth_client.post(
        "/update_profilePic",
        data={"profile_pic": (io.BytesIO(PNG_BYTES), filename)},
        content_type="multipart/form-data",
    )

    assert resp.status_code == 302
    assert resp.headers["Location"] == "/profile"
    assert ("success", "Profile picture updated successfully!") in flashes(auth_client)
    saved = stored_image_file(tmp_path, get_user(app, "user@example.com").image_path)
    assert saved.read_bytes() == PNG_BYTES
    assert not (REPO_PROPIC_DIR / filename).exists()


def test_update_profile_pic_requires_login(app, client, user_id, tmp_path):
    resp = client.post(
        "/update_profilePic",
        data={"profile_pic": (io.BytesIO(PNG_BYTES), "anon.png")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 302
    assert resp.headers["Location"].startswith("/login")
    assert not (tmp_path / "upload_root").exists()
    assert get_user(app, "user@example.com").image_path is None


@pytest.mark.parametrize(
    "data, expected_flash",
    [
        ({}, "No file part"),
        ({"profile_pic": (io.BytesIO(b""), "")}, "No selected file"),
        ({"profile_pic": (io.BytesIO(b"MZ"), "malware.exe")}, "Invalid file type"),
        ({"profile_pic": (io.BytesIO(b"<html>"), "page.html")}, "Invalid file type"),
    ],
    ids=["no-file-part", "empty-filename", "bad-extension", "html"],
)
def test_update_profile_pic_rejects_bad_uploads(app, auth_client, tmp_path, data, expected_flash):
    resp = auth_client.post("/update_profilePic", data=data, content_type="multipart/form-data")

    assert resp.status_code == 302
    assert resp.headers["Location"] == "/profile"
    assert ("error", expected_flash) in flashes(auth_client)
    assert get_user(app, "user@example.com").image_path is None
    assert not (tmp_path / "upload_root" / "static" / "images" / "propic").exists()


def test_update_profile_pic_failed_save_redirects_to_profile(app, auth_client, monkeypatch):
    from werkzeug.datastructures import FileStorage

    def _broken_save(self, *args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(FileStorage, "save", _broken_save)
    resp = auth_client.post("/update_profilePic", data={"profile_pic": (io.BytesIO(PNG_BYTES), "a.png")},
                            content_type="multipart/form-data")

    assert resp.status_code == 302
    assert resp.headers["Location"] == "/profile"
    assert ("error", "Failed to upload image.") in flashes(auth_client)
    assert get_user(app, "user@example.com").image_path is None


def test_rejected_profile_pic_redirect_is_usable(auth_client):
    # Used to redirect to request.url (the POST-only /update_profilePic), which the browser got as 405.
    resp = auth_client.post("/update_profilePic", data={}, content_type="multipart/form-data")
    assert resp.status_code == 302
    assert auth_client.get(resp.headers["Location"]).status_code == 200


@pytest.mark.parametrize("name, expected", [
    ("a.png", True), ("a.JPG", True), ("a.jpeg", True), ("a.gif", True),
    ("a.exe", False), ("a.html", False), ("png", False), ("a.png.exe", False),
])
def test_allowed_file(name, expected):
    assert auth_module.allowed_file(name) is expected


# --------------------------------------------------------------------------- password reset helpers

CODE = "123456"


@pytest.fixture
def fixed_code(monkeypatch):
    monkeypatch.setattr(auth_module, "generate_verification_code", lambda: CODE)
    return CODE


@pytest.fixture
def sent_mail(monkeypatch):
    sent = []
    monkeypatch.setattr(auth_module, "send_email",
                        lambda to, subject, content: sent.append((to, subject, content)) or "Email sent successfully")
    return sent


def request_code(client, email="user@example.com"):
    return client.post("/forgot_password", data={"email": email})


def submit_code(client, code, email="user@example.com"):
    return client.post(f"/verify_code?email={email}", data={"code": code})


def reset_state(app, email="user@example.com"):
    user = get_user(app, email)
    return user.reset_code_hash, user.reset_code_expires, user.reset_attempts


def reset_session(client):
    with client.session_transaction() as sess:
        return sess.get("reset_email"), sess.get("reset_verified_at")


def shift_clock(monkeypatch, delta):
    real_now = auth_module._utcnow()
    monkeypatch.setattr(auth_module, "_utcnow", lambda: real_now + delta)


def password_is(app, password, email="user@example.com"):
    return check_password_hash(get_user(app, email).password, password)


def test_generate_verification_code_is_six_digits_from_secrets(monkeypatch):
    for _ in range(50):
        assert re.fullmatch(r"[0-9]{6}", auth_module.generate_verification_code())

    calls = []
    monkeypatch.setattr(auth_module.secrets, "randbelow", lambda n: calls.append(n) or 42)
    assert auth_module.generate_verification_code() == "000042"
    assert calls == [10**6]
    assert not hasattr(auth_module, "random")


# --------------------------------------------------------------------------- password reset pages

@pytest.mark.parametrize("url, heading", [
    ("/forgot_password", b"Forgot Password"),
    ("/verify_code?email=user@example.com", b"Verify Code"),
    ("/verify_code?email=nobody@example.com", b"Verify Code"),
    ("/verify_code", b"Verify Code"),
])
def test_password_reset_pages_render(client, user_id, url, heading):
    resp = client.get(url)
    assert resp.status_code == 200
    assert heading in resp.data


@pytest.mark.parametrize("method", ["get", "post"])
@pytest.mark.parametrize("url", ["/reset_password", "/reset_password?email=user@example.com"])
def test_reset_password_without_verified_session_redirects(app, client, user_id, method, url):
    # GET /reset_password?email=... used to render the form (and POST changed that account's password).
    resp = getattr(client, method)(url, data={"password": "Attacker-Pass-1"})

    assert resp.status_code == 302
    assert resp.headers["Location"] == "/forgot_password"
    assert password_is(app, TEST_PASSWORD)
    assert not password_is(app, "Attacker-Pass-1")


def test_reset_password_unknown_email_does_not_crash(client):
    resp = client.post("/reset_password?email=nobody@example.com", data={"password": "Another-Pass-1"})
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/forgot_password"


# --------------------------------------------------------------------------- /forgot_password

def test_forgot_password_known_email_stores_hashed_code_and_redirects(app, client, user_id, sent_mail):
    before = auth_module._utcnow()
    resp = request_code(client)

    assert resp.status_code == 302
    assert resp.headers["Location"] == "/verify_code?email=user@example.com"
    assert flashes(client) == [CODE_SENT_FLASH]

    (to, subject, content), = sent_mail
    assert to == "user@example.com" and subject == "Your Verification Code"
    code, = re.findall(r"\d+", content)
    assert len(code) == 6

    code_hash, expires, attempts = reset_state(app)
    assert code_hash and code not in code_hash
    assert check_password_hash(code_hash, code)
    assert attempts == 0
    assert before + timedelta(minutes=15) <= expires <= auth_module._utcnow() + timedelta(minutes=15)


def test_verification_code_is_strong(client, user_id, sent_mail):
    request_code(client)

    assert len(sent_mail) == 1
    digits = re.findall(r"\d+", sent_mail[0][2])
    assert digits and max(len(d) for d in digits) >= 6


CODE_SENT_FLASH = ("info", "If an account exists for that email, a verification code has been sent.")


def test_forgot_password_unknown_email_looks_like_known_but_sends_nothing(app, user_id, fake_smtp, mail_config):
    # Used to render the form with 'Email does not exist' (200); now indistinguishable from a known email.
    known_client, unknown_client = app.test_client(), app.test_client()
    known = request_code(known_client)
    unknown = request_code(unknown_client, "nobody@example.com")

    assert unknown.status_code == known.status_code == 302
    assert unknown.headers["Location"] == "/verify_code?email=nobody@example.com"
    assert flashes(unknown_client) == flashes(known_client) == [CODE_SENT_FLASH]
    assert len(fake_smtp.instances) == 1  # only the known address got mail
    assert fake_smtp.instances[0].sent[0][1] == "user@example.com"

    resp = submit_code(unknown_client, "123456", "nobody@example.com")
    assert resp.status_code == 200
    assert shown(resp, "Invalid verification code")


@pytest.mark.parametrize("data", [{}, {"email": ""}, {"email": "   "}], ids=["no-field", "empty", "blank"])
def test_forgot_password_missing_email_does_not_crash(client, user_id, sent_mail, data):
    resp = client.post("/forgot_password", data=data)
    assert resp.status_code == 200
    assert b"Forgot Password" in resp.data
    assert sent_mail == []
    assert shown(resp, "Please enter your email address.")


def test_forgot_password_new_request_replaces_old_code(app, client, user_id, sent_mail):
    request_code(client)
    for _ in range(3):
        submit_code(client, "000000")
    assert reset_state(app)[2] == 3
    first_hash = reset_state(app)[0]

    request_code(client)

    code_hash, _, attempts = reset_state(app)
    assert attempts == 0 and code_hash != first_hash
    new_code = re.findall(r"\d{6}", sent_mail[-1][2])[0]
    assert submit_code(client, new_code).headers["Location"] == "/reset_password"


# --------------------------------------------------------------------------- mail delivery

def test_forgot_password_sends_mail_with_configured_credentials(client, user_id, fake_smtp, mail_config, fixed_code):
    resp = request_code(client)
    assert resp.status_code == 302

    server, = fake_smtp.instances
    assert (server.host, server.port) == ("smtp.example.com", 2525)
    assert server.calls == ["starttls", "login", "sendmail", "quit"]
    assert server.login_args == ("mailer@example.com", "test-mail-password")
    (from_addr, to_addr, message), = server.sent
    assert from_addr == "noreply@example.com"
    assert to_addr == "user@example.com"
    assert CODE in message
    assert "From: noreply@example.com" in message


def test_send_email_builds_message(app, fake_smtp):
    app.config.update(MAIL_SETTINGS, MAIL_SENDER=None, MAIL_USE_TLS=False)
    with app.app_context():
        assert auth_module.send_email("user@example.com", "Your Verification Code", "<b>4321</b>") == \
            "Email sent successfully"
    server, = fake_smtp.instances
    assert server.calls == ["login", "sendmail", "quit"]  # no STARTTLS when MAIL_USE_TLS is off
    (from_addr, to_addr, message), = server.sent
    assert from_addr == "mailer@example.com"  # sender defaults to the username
    assert to_addr == "user@example.com"
    assert "4321" in message
    assert "Your Verification Code" in message


@pytest.mark.parametrize("error", [OSError("boom"), smtplib.SMTPAuthenticationError(535, b"boom")],
                         ids=["oserror", "smtp-auth"])
def test_send_email_reports_errors_instead_of_raising(app, monkeypatch, no_network, caplog, error):
    class ExplodingSMTP(FakeSMTP):
        def login(self, user, password, *, initial_response_ok=True):
            raise error

    monkeypatch.setattr(FakeSMTP, "instances", [])
    monkeypatch.setattr(auth_module.smtplib, "SMTP", ExplodingSMTP)
    app.config.update(MAIL_SETTINGS)
    with app.app_context():
        assert "boom" in auth_module.send_email("x@example.com", "s", "c")
    server, = FakeSMTP.instances
    assert "quit" in server.calls  # connection closed by the context manager
    assert "boom" in caplog.text
    assert "test-mail-password" not in caplog.text


def test_forgot_password_smtp_failure_still_redirects(client, user_id, monkeypatch, no_network, mail_config):
    class ExplodingSMTP(FakeSMTP):
        def starttls(self, *, context=None):
            raise smtplib.SMTPException("tls failed")

    monkeypatch.setattr(auth_module.smtplib, "SMTP", ExplodingSMTP)
    resp = request_code(client)
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/verify_code?email=user@example.com"


@pytest.mark.parametrize("missing", ["MAIL_SERVER", "MAIL_USERNAME", "MAIL_PASSWORD"])
def test_mail_not_configured_logs_code_in_testing_without_smtp(app, client, user_id, fake_smtp, fixed_code,
                                                               caplog, missing):
    app.config.update(MAIL_SETTINGS)
    app.config[missing] = None
    caplog.set_level(logging.WARNING)

    resp = request_code(client)

    assert resp.status_code == 302
    assert fake_smtp.instances == []
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert any("Mail is not configured" in r.getMessage() and CODE in r.getMessage() for r in warnings)


def test_mail_not_configured_does_not_log_code_in_production(app, client, user_id, fake_smtp, fixed_code, caplog):
    app.config.update(TESTING=False, DEBUG=False)
    caplog.set_level(logging.DEBUG)

    resp = request_code(client)

    assert resp.status_code == 302
    assert fake_smtp.instances == []
    assert "Mail is not configured" in caplog.text
    assert CODE not in caplog.text
    assert "user@example.com" not in caplog.text


def test_mail_not_configured_logs_code_in_debug(app, client, user_id, fake_smtp, fixed_code, caplog):
    app.config.update(TESTING=False, DEBUG=True)
    caplog.set_level(logging.WARNING)

    request_code(client)

    assert fake_smtp.instances == []
    assert CODE in caplog.text


def test_no_personal_mail_address_in_source():
    needle = "g" + "mail"  # split so this file does not match itself
    for folder in ("website", "tests"):
        for path in (WEBAPP_DIR / folder).rglob("*"):
            if path.is_file() and path.suffix in {".py", ".html", ".js", ".css", ".md", ".txt", ".json", ".cfg"}:
                assert needle not in path.read_text(encoding="utf-8", errors="ignore").lower(), path


# --------------------------------------------------------------------------- /verify_code

def test_forgot_then_verify_code_flow_works(app, client, user_id, fixed_code, sent_mail):
    request_code(client)

    resp = submit_code(client, CODE)

    assert resp.status_code == 302
    assert resp.headers["Location"] == "/reset_password"
    email, verified_at = reset_session(client)
    assert email == "user@example.com" and verified_at
    assert reset_state(app) == (None, None, 0)  # one-time code is cleared


def test_verify_code_wrong_code_counts_attempt(app, client, user_id, fixed_code, sent_mail):
    request_code(client)

    resp = submit_code(client, "654321")

    assert resp.status_code == 200
    assert b"Verify Code" in resp.data
    assert shown(resp, "Invalid verification code")
    assert reset_state(app)[2] == 1
    assert reset_session(client) == (None, None)


@pytest.mark.parametrize("data", [{"code": "abc"}, {"code": ""}, {}, {"code": "12345"}, {"code": "1234567"},
                                  {"code": "１２３４５６"}],
                         ids=["letters", "empty", "missing", "too-short", "too-long", "fullwidth-digits"])
def test_verify_code_malformed_code_is_treated_as_wrong(app, client, user_id, fixed_code, sent_mail, data):
    request_code(client)

    resp = client.post("/verify_code?email=user@example.com", data=data)

    assert resp.status_code == 200
    assert shown(resp, "Invalid verification code")
    assert reset_state(app)[2] == 1


@pytest.mark.parametrize("url", ["/verify_code?email=nobody@example.com", "/verify_code"])
def test_verify_code_unknown_or_missing_email_does_not_crash(client, user_id, url):
    resp = client.post(url, data={"code": "123456"})
    assert resp.status_code == 200
    assert b"Verify Code" in resp.data
    assert shown(resp, "Invalid verification code")


def test_verify_code_without_pending_code_is_rejected(client, user_id):
    resp = submit_code(client, "123456")
    assert resp.status_code == 200
    assert shown(resp, "Invalid verification code")
    assert reset_session(client) == (None, None)


def test_verify_code_cannot_be_reused(client, user_id, fixed_code, sent_mail):
    request_code(client)
    assert submit_code(client, CODE).status_code == 302

    other = client.application.test_client()
    resp = submit_code(other, CODE)
    assert resp.status_code == 200
    assert reset_session(other) == (None, None)


def test_verify_code_expires_after_15_minutes(app, client, user_id, fixed_code, sent_mail, monkeypatch):
    request_code(client)
    shift_clock(monkeypatch, timedelta(minutes=15, seconds=1))

    resp = submit_code(client, CODE)

    assert resp.status_code == 302
    assert resp.headers["Location"] == "/forgot_password"
    assert reset_session(client) == (None, None)
    assert any(cat == "danger" and "expired" in msg for cat, msg in flashes(client))


def test_verify_code_still_valid_just_before_expiry(client, user_id, fixed_code, sent_mail, monkeypatch):
    request_code(client)
    shift_clock(monkeypatch, timedelta(minutes=14, seconds=50))
    assert submit_code(client, CODE).headers["Location"] == "/reset_password"


def test_verify_code_locks_after_five_wrong_attempts(app, client, user_id, fixed_code, sent_mail):
    request_code(client)
    for _ in range(5):
        assert submit_code(client, "000000").status_code == 200
    assert reset_state(app)[2] == 5

    resp = submit_code(client, CODE)  # the right code no longer works

    assert resp.status_code == 302
    assert resp.headers["Location"] == "/forgot_password"
    assert reset_session(client) == (None, None)
    assert client.get("/reset_password").headers["Location"] == "/forgot_password"


# --------------------------------------------------------------------------- /reset_password

def verified_client(client, fixed_code_value=CODE, email="user@example.com"):
    request_code(client, email)
    resp = submit_code(client, fixed_code_value, email)
    assert resp.headers["Location"] == "/reset_password"
    return client


def test_full_password_reset_flow(app, client, user_id, fixed_code, sent_mail):
    verified_client(client)
    assert client.get("/reset_password").status_code == 200

    resp = client.post("/reset_password", data={"password": "Brand-New-Pass-1"})

    assert resp.status_code == 302
    assert resp.headers["Location"] == "/login"
    assert ("success", "Password updated successfully") in flashes(client)
    user = get_user(app, "user@example.com")
    assert user.password.startswith("scrypt:")
    assert password_is(app, "Brand-New-Pass-1")
    assert reset_session(client) == (None, None)

    assert login(client, password="Brand-New-Pass-1").headers["Location"] == "/"


def test_reset_password_session_is_single_use(app, client, user_id, fixed_code, sent_mail):
    verified_client(client)
    client.post("/reset_password", data={"password": "Brand-New-Pass-1"})

    resp = client.post("/reset_password", data={"password": "Second-Pass-22"})

    assert resp.headers["Location"] == "/forgot_password"
    assert password_is(app, "Brand-New-Pass-1")


@pytest.mark.parametrize("data", [{"password": "short"}, {"password": ""}, {}], ids=["short", "empty", "missing"])
def test_reset_password_rejects_weak_password(app, client, user_id, fixed_code, sent_mail, data):
    verified_client(client)

    resp = client.post("/reset_password", data=data)

    assert resp.status_code == 200
    assert b"Reset Password" in resp.data
    assert shown(resp, "Password must be at least 7 characters.")
    assert password_is(app, TEST_PASSWORD)
    assert reset_session(client)[0] == "user@example.com"  # can try again


def test_reset_password_session_expires_after_15_minutes(app, client, user_id, fixed_code, sent_mail, monkeypatch):
    verified_client(client)
    shift_clock(monkeypatch, timedelta(minutes=15, seconds=1))

    assert client.get("/reset_password").headers["Location"] == "/forgot_password"
    verified_client(client)
    shift_clock(monkeypatch, timedelta(minutes=31))
    resp = client.post("/reset_password", data={"password": "Too-Late-Pass-1"})

    assert resp.status_code == 302
    assert resp.headers["Location"] == "/forgot_password"
    assert password_is(app, TEST_PASSWORD)
    assert reset_session(client) == (None, None)


def test_reset_password_ignores_email_query_param(app, client, user_id, fixed_code, sent_mail):
    create_user(app, email="victim@example.com", password="Victim-Pass-123")
    verified_client(client)  # verified for user@example.com only

    resp = client.post("/reset_password?email=victim@example.com", data={"password": "Attacker-Pass-1"})

    assert resp.headers["Location"] == "/login"
    assert password_is(app, "Victim-Pass-123", email="victim@example.com")
    assert password_is(app, "Attacker-Pass-1", email="user@example.com")


def test_reset_password_rejects_tampered_session(app, client, user_id):
    for verified_at in ("not-a-date", (auth_module._utcnow() + timedelta(hours=1)).isoformat(), None):
        with client.session_transaction() as sess:
            sess["reset_email"] = "user@example.com"
            sess["reset_verified_at"] = verified_at
        resp = client.post("/reset_password", data={"password": "Attacker-Pass-1"})
        assert resp.headers["Location"] == "/forgot_password"
    assert password_is(app, TEST_PASSWORD)
