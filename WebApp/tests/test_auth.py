"""Tests for the auth blueprint: login/logout, sign-up, profile picture upload and password reset."""
import base64
import io
import re
import socket
from pathlib import Path

import pytest
from werkzeug.routing import BuildError
from werkzeug.security import check_password_hash

from conftest import TEST_PASSWORD, WEBAPP_DIR, create_user, login
from website import auth as auth_module
from website import models

# A real 1x1 PNG.
PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
REPO_PROPIC_DIR = WEBAPP_DIR / "website" / "static" / "images" / "propic"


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
        FakeSMTP.instances.append(self)

    def starttls(self, *, context=None):
        self.calls.append("starttls")

    def login(self, user, password, *, initial_response_ok=True):
        self.calls.append("login")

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


@pytest.mark.parametrize("name", ["__init__", "starttls", "login", "sendmail", "quit"])
def test_fake_smtp_matches_real_signatures(name):
    import inspect
    import smtplib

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


def test_login_wrong_password_stays_on_login_with_flash(client, user_id):
    resp = login(client, password="wrong-password")
    assert resp.status_code == 200
    assert b"Log In" in resp.data
    assert b"Incorrect password, try again." in resp.data
    with client.session_transaction() as sess:
        assert "_user_id" not in sess
    assert client.get("/").status_code == 302


def test_login_unknown_email_shows_flash(client, user_id):
    resp = login(client, email="nobody@example.com")
    assert resp.status_code == 200
    assert b"Email does not exist." in resp.data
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


def test_sign_up_with_image_stores_file_in_upload_root(app, client, tmp_path):
    filename = "pytest_signup_avatar.png"
    data = signup_form()
    data["image"] = (io.BytesIO(PNG_BYTES), filename)

    resp = client.post("/sign-up", data=data, content_type="multipart/form-data")

    assert resp.get_json()["success"] is True
    user = get_user(app, data["email"])
    assert user.image_path == f"../static/images/propic/{filename}"

    saved = tmp_path / "upload_root" / "static" / "images" / "propic" / filename
    assert saved.read_bytes() == PNG_BYTES
    assert not (REPO_PROPIC_DIR / filename).exists()


def test_sign_up_image_filename_is_sanitised(app, client, tmp_path):
    data = signup_form()
    data["image"] = (io.BytesIO(PNG_BYTES), "../../evil name.png")

    resp = client.post("/sign-up", data=data, content_type="multipart/form-data")

    assert resp.get_json()["success"] is True
    assert get_user(app, data["email"]).image_path == "../static/images/propic/evil_name.png"
    assert (tmp_path / "upload_root" / "static" / "images" / "propic" / "evil_name.png").exists()


def test_sign_up_failed_image_save_creates_no_user(app, client, monkeypatch):
    def _broken_save(self, *args, **kwargs):
        raise OSError("disk full")

    from werkzeug.datastructures import FileStorage
    monkeypatch.setattr(FileStorage, "save", _broken_save)
    data = signup_form()
    data["image"] = (io.BytesIO(PNG_BYTES), "avatar.png")

    resp = client.post("/sign-up", data=data, content_type="multipart/form-data")

    assert resp.get_json() == {"success": False, "message": "Failed to upload image."}
    assert user_count(app) == 0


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
    assert get_user(app, "user@example.com").image_path == f"../static/images/propic/{filename}"
    assert (tmp_path / "upload_root" / "static" / "images" / "propic" / filename).read_bytes() == PNG_BYTES
    assert not (REPO_PROPIC_DIR / filename).exists()


@pytest.mark.parametrize(
    "data, expected_flash",
    [
        ({}, "No file part"),
        ({"profile_pic": (io.BytesIO(b""), "")}, "No selected file"),
        ({"profile_pic": (io.BytesIO(b"MZ"), "malware.exe")}, "Invalid file type"),
    ],
    ids=["no-file-part", "empty-filename", "bad-extension"],
)
def test_update_profile_pic_rejects_bad_uploads(app, auth_client, tmp_path, data, expected_flash):
    resp = auth_client.post("/update_profilePic", data=data, content_type="multipart/form-data")

    assert resp.status_code == 302
    assert ("error", expected_flash) in flashes(auth_client)
    assert get_user(app, "user@example.com").image_path is None
    assert not (tmp_path / "upload_root" / "static" / "images" / "propic").exists()


@pytest.mark.parametrize("name, expected", [
    ("a.png", True), ("a.JPG", True), ("a.jpeg", True), ("a.gif", True),
    ("a.exe", False), ("a.html", False), ("png", False), ("a.png.exe", False),
])
def test_allowed_file(name, expected):
    assert auth_module.allowed_file(name) is expected


# --------------------------------------------------------------------------- password reset pages

@pytest.mark.parametrize("url, heading", [
    ("/forgot_password", b"Forgot Password"),
    ("/verify_code?email=user@example.com", b"Verify Code"),
    ("/verify_code", b"Verify Code"),
    ("/reset_password?email=user@example.com", b"Reset Password"),
])
def test_password_reset_pages_render(client, user_id, url, heading):
    resp = client.get(url)
    assert resp.status_code == 200
    assert heading in resp.data


def test_forgot_password_known_email_redirects_and_contacts_smtp(app, client, user_id, fake_smtp, monkeypatch):
    monkeypatch.setattr(auth_module.random, "randint", lambda a, b: 4321)

    resp = client.post("/forgot_password", data={"email": "user@example.com"})

    assert resp.status_code == 302
    assert resp.headers["Location"] == "/verify_code?email=user@example.com"
    assert len(fake_smtp.instances) == 1
    server = fake_smtp.instances[0]
    assert (server.host, server.port) == ("smtp.gmail.com", 587)
    assert server.calls[:1] == ["starttls"]


def test_send_email_builds_message_when_smtp_accepts_it(monkeypatch, no_network):
    # Message construction only; login is made permissive here because the real call is broken (see known issue).
    class PermissiveSMTP(FakeSMTP):
        def login(self, *args, **kwargs):
            self.calls.append("login")

    monkeypatch.setattr(FakeSMTP, "instances", [])
    monkeypatch.setattr(auth_module.smtplib, "SMTP", PermissiveSMTP)

    assert auth_module.send_email("user@example.com", "Your Verification Code", "<b>4321</b>") == \
        "Email sent successfully"
    server, = FakeSMTP.instances
    assert server.calls == ["starttls", "login", "sendmail", "quit"]
    (_, to_addr, message), = server.sent
    assert to_addr == "user@example.com"
    assert "4321" in message
    assert "Your Verification Code" in message


def test_forgot_password_unknown_email_sends_nothing(client, user_id, fake_smtp):
    resp = client.post("/forgot_password", data={"email": "nobody@example.com"})

    assert resp.status_code == 200
    assert b"Forgot Password" in resp.data
    assert fake_smtp.instances == []
    assert ("danger", "Email does not exist") in flashes(client)


def test_send_email_reports_errors_instead_of_raising(monkeypatch, no_network):
    class ExplodingSMTP(FakeSMTP):
        def starttls(self, *args, **kwargs):
            raise OSError("boom")

    monkeypatch.setattr(FakeSMTP, "instances", [])
    monkeypatch.setattr(auth_module.smtplib, "SMTP", ExplodingSMTP)
    assert auth_module.send_email("x@example.com", "s", "c") == "boom"


def test_verify_code_wrong_code_for_known_user_does_not_redirect(client, user_id, monkeypatch):
    # The in-memory code set by /forgot_password is not visible here (see known issues), so emulate a stored one.
    monkeypatch.setattr(models.User, "verification_code", 1111, raising=False)

    resp = client.post("/verify_code?email=user@example.com", data={"code": "2222"})

    assert resp.status_code == 200
    assert b"Verify Code" in resp.data
    assert ("danger", "Invalid verification code") in flashes(client)


# ===========================================================================
# KNOWN ISSUES (fixed in Job 2)
# Each test asserts the correct, secure behaviour and is expected to fail today.
# strict=True makes the suite flag the moment a fix lands, so the marker can be removed.
# ===========================================================================

@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="Known issue, fixed in Job 2: /reset_password changes any account's password "
                                       "without a verified code")
def test_known_issue_reset_password_requires_verified_code(app, client, user_id):
    try:
        client.post("/reset_password?email=user@example.com", data={"password": "Attacker-Pass-1"})
    except Exception:
        pass  # the redirect also crashes today; what matters here is the stored password
    user = get_user(app, "user@example.com")
    assert check_password_hash(user.password, TEST_PASSWORD)
    assert not check_password_hash(user.password, "Attacker-Pass-1")


@pytest.mark.xfail(strict=True, raises=BuildError,
                   reason="Known issue, fixed in Job 2: /reset_password redirects to url_for('login') "
                                       "which raises BuildError (should be 'auth.login')")
def test_known_issue_reset_password_post_does_not_crash(client, user_id):
    resp = client.post("/reset_password?email=user@example.com", data={"password": "Another-Pass-1"})
    assert resp.status_code < 500


@pytest.mark.xfail(strict=True, raises=AttributeError,
                   reason="Known issue, fixed in Job 2: /reset_password with an unknown email crashes "
                                       "(user is None)")
def test_known_issue_reset_password_unknown_email_does_not_crash(client):
    resp = client.post("/reset_password?email=nobody@example.com", data={"password": "Another-Pass-1"})
    assert resp.status_code < 500


@pytest.mark.xfail(strict=True, raises=AttributeError,
                   reason="Known issue, fixed in Job 2: /verify_code with an unknown email crashes "
                                       "(user is None)")
def test_known_issue_verify_code_unknown_email_does_not_crash(client):
    resp = client.post("/verify_code?email=nobody@example.com", data={"code": "1234"})
    assert resp.status_code < 500


@pytest.mark.xfail(strict=True, raises=(AttributeError, BuildError),
                   reason="Known issue, fixed in Job 2: the verification code is only set as a Python "
                                       "attribute (no DB column), so /verify_code crashes with AttributeError, and its "
                                       "success redirect uses url_for('reset_password') (BuildError)")
def test_known_issue_forgot_then_verify_code_flow_works(client, user_id, fake_smtp, monkeypatch):
    monkeypatch.setattr(auth_module.random, "randint", lambda a, b: 4321)
    client.post("/forgot_password", data={"email": "user@example.com"})

    resp = client.post("/verify_code?email=user@example.com", data={"code": "4321"})
    assert resp.status_code == 302
    assert resp.headers["Location"].startswith("/reset_password")


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="Known issue, fixed in Job 2: verification codes are 4 digits "
                                       "(random.randint(1000, 9999)) and never expire")
def test_known_issue_verification_code_is_strong(client, user_id, monkeypatch):
    sent = []
    monkeypatch.setattr(auth_module, "send_email", lambda to, subject, content: sent.append(content))

    client.post("/forgot_password", data={"email": "user@example.com"})

    assert len(sent) == 1
    digits = re.findall(r"\d+", sent[0])
    assert digits and max(len(d) for d in digits) >= 6


@pytest.mark.xfail(strict=True, raises=AttributeError,
                   reason="Known issue, fixed in Job 2: /update_profilePic lacks @login_required")
def test_known_issue_update_profile_pic_requires_login(client, tmp_path):
    resp = client.post(
        "/update_profilePic",
        data={"profile_pic": (io.BytesIO(PNG_BYTES), "anon.png")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 302
    assert resp.headers["Location"].startswith("/login")
    assert not (tmp_path / "upload_root" / "static" / "images" / "propic" / "anon.png").exists()


@pytest.mark.xfail(strict=True, raises=AttributeError,
                   reason="Known issue, fixed in Job 2: /update_profile lacks @login_required")
def test_known_issue_update_profile_requires_login(client):
    resp = client.post("/update_profile", data={
        "firstName": "X", "lastName": "Y", "email": "x@example.com", "phoneNum": "1", "address": "a",
    })
    assert resp.status_code == 302
    assert resp.headers["Location"].startswith("/login")


@pytest.mark.xfail(strict=True, raises=AttributeError,
                   reason="Known issue, fixed in Job 2: /update_social_links lacks @login_required")
def test_known_issue_update_social_links_requires_login(client):
    resp = client.post("/update_social_links", data={"github": "https://github.com/x"})
    assert resp.status_code == 302
    assert resp.headers["Location"].startswith("/login")


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="Known issue, fixed in Job 2: sign-up prints the submitted passwords to stdout")
def test_known_issue_sign_up_does_not_log_passwords(client, capsys):
    form = signup_form(password1="Very-Secret-Pass-9", password2="Very-Secret-Pass-9")
    client.post("/sign-up", data=form)
    captured = capsys.readouterr()
    assert "Very-Secret-Pass-9" not in captured.out + captured.err


# Found in the test review (tests/REVIEW.md); not yet scheduled for a specific job.

@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="Known issue (found in review): send_email calls SMTP.login(from_email) without a password, "
                          "the TypeError is swallowed, so the verification mail is never sent")
def test_known_issue_forgot_password_actually_sends_mail(client, user_id, fake_smtp, monkeypatch):
    monkeypatch.setattr(auth_module.random, "randint", lambda a, b: 4321)

    client.post("/forgot_password", data={"email": "user@example.com"})

    server, = fake_smtp.instances
    assert "sendmail" in server.calls
    (_, to_addr, message), = server.sent
    assert to_addr == "user@example.com" and "4321" in message


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="Known issue (found in review): rejected /update_profilePic uploads redirect to "
                          "request.url, a POST-only URL, so the browser lands on 405 Method Not Allowed")
def test_known_issue_rejected_profile_pic_redirect_is_usable(auth_client):
    resp = auth_client.post("/update_profilePic", data={}, content_type="multipart/form-data")
    assert resp.status_code == 302
    assert auth_client.get(resp.headers["Location"]).status_code == 200
