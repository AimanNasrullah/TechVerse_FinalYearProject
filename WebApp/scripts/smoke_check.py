"""End-to-end smoke check for the Flask app, using the test client and a throwaway SQLite DB.

Usage (from WebApp/):
    python scripts/smoke_check.py [--skip-populate] [--fast]

--skip-populate  do not load the CSV files (the dashboard needs data, so "GET /" will fail)
--fast           load only the first 300 rows of DataAfterCleanAndPreprocess.csv
"""
import argparse
import csv
import os
import shutil
import sys
import tempfile
import traceback
from pathlib import Path

WEBAPP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WEBAPP_DIR))

# Must be set before `website` is imported (config.py reads it at app creation).
TMP_DIR = Path(tempfile.mkdtemp(prefix="smoke_check_"))
os.environ["DATABASE_URL"] = "sqlite:///" + (TMP_DIR / "smoke.db").as_posix()
os.environ.pop("GEMINI_API_KEY", None)  # make sure /chat is unconfigured

TEST_EMAIL = "smoke@example.com"
TEST_PASSWORD = "Smoke-Test-Pw-123"

results = []  # (name, ok, required, detail)


def check(name, required=False):
    """Decorator: run the function now, record PASS/FAIL, never raise."""
    def wrap(fn):
        try:
            detail = fn()
            ok = True
        except Exception:
            ok = False
            detail = "\n".join(traceback.format_exc().strip().splitlines()[-8:])
        results.append((name, ok, required, detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))
        return fn
    return wrap


def populate(app, fast):
    from website import db, models

    steps = [
        ("dashboard", models.dashboard, models.populateDashboard, models.dashboardFilePath),
        ("dashboardProgLang", models.dashboardProgLang, models.populateDashboardProgLang,
         models.dashboardProgLang_filePath),
        ("JobDetail", models.JobDetail, models.populate_database, models.csv_file_path),
        ("AssociationRules", models.AssociationRules, models.populateAssociationRules,
         models.associationFilePath),
        ("AssociationRulesProgLang", models.AssociationRulesProgLang,
         models.populateAssociationProgLang, models.associationProgLangFilePath),
        ("FrequenItemsets", models.FrequenItemsets, models.populateFrequentItemsets,
         models.frequentItemsetsFilePath),
    ]

    with app.app_context():
        db.create_all()
        for name, model, loader, path in steps:
            path = Path(path)
            if fast and loader is models.populate_database and path.exists():
                path = _truncate_csv(path, 300)

            @check(f"populate {name} ({path.name})")
            def _load():
                loader(path)
                return f"{model.query.count()} rows"

            if not results[-1][1]:
                db.session.rollback()


def _truncate_csv(path, nrows):
    out = TMP_DIR / f"fast_{path.name}"
    with open(path, "r", encoding="utf-8", newline="") as src, \
            open(out, "w", encoding="utf-8", newline="") as dst:
        reader, writer = csv.reader(src), csv.writer(dst)
        writer.writerow(next(reader))
        for i, row in enumerate(reader):
            if i >= nrows:
                break
            writer.writerow(row)
    return out


def get_routes(app):
    """All GET routes with no URL parameters, excluding static and /logout (run last)."""
    paths = set()
    for rule in app.url_map.iter_rules():
        if "GET" in rule.methods and not rule.arguments and rule.endpoint != "static":
            paths.add(rule.rule)
    paths.discard("/logout")
    return sorted(paths)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--skip-populate", action="store_true")
    parser.add_argument("--fast", action="store_true")
    args = parser.parse_args()

    app = None

    @check("create_app", required=True)
    def _create():
        nonlocal app
        from website import create_app
        app = create_app(test_config={"TESTING": True})
        return f"db={os.environ['DATABASE_URL']}"

    if app is None:
        return finish()

    @check("flask db upgrade (empty DB)", required=True)
    def _upgrade():
        from flask_migrate import upgrade
        with app.app_context():
            upgrade()

    if args.skip_populate:
        print("[SKIP] CSV population (--skip-populate)")
    else:
        populate(app, args.fast)

    client = app.test_client()

    @check("GET /login == 200", required=True)
    def _login_page():
        r = client.get("/login")
        assert r.status_code == 200, f"got {r.status_code}"

    @check("sign up test user", required=True)
    def _signup():
        r = client.post("/sign-up", data={
            "email": TEST_EMAIL,
            "firstName": "Smoke",
            "lastName": "Test",
            "phoneNum": "0123456789",
            "address": "1 Test Street",
            "github": "", "instagram": "", "facebook": "", "linkedin": "", "x": "",
            "password1": TEST_PASSWORD,
            "password2": TEST_PASSWORD,
        })
        body = r.get_json(silent=True)
        assert r.status_code == 200 and body and body.get("success"), f"{r.status_code} {body}"

    @check("log out then log in via POST /login", required=True)
    def _login():
        client.get("/logout")
        r = client.post("/login", data={"email": TEST_EMAIL, "password": TEST_PASSWORD})
        assert r.status_code == 302, f"expected 302 redirect, got {r.status_code}"
        assert r.headers["Location"].endswith("/"), f"redirected to {r.headers['Location']}"

    @check("GET / == 200 (logged in)", required=True)
    def _home():
        r = client.get("/")
        assert r.status_code == 200, f"got {r.status_code} {r.headers.get('Location', '')}"

    print("\nGET routes (logged in):")
    rows = []
    for path in get_routes(app):
        if path in ("/login", "/"):
            continue
        try:
            r = client.get(path)
            status, note = r.status_code, r.headers.get("Location", "") if r.status_code in (301, 302, 303, 307, 308) else ""
            err = None
        except Exception:
            status, note = 500, ""
            err = "\n".join(traceback.format_exc().strip().splitlines()[-6:])
        rows.append((path, status, note))
        ok = status != 500
        required = False
        if path in ("/maps", "/Cmaps") and status != 200:
            ok = False
        detail = f"{status}" + (f" -> {note}" if note else "") + (f"\n{err}" if err else "")
        results.append((f"GET {path}", ok, required, detail))

    width = max([len(p) for p, _, _ in rows] + [4])
    print(f"{'PATH'.ljust(width)}  STATUS  RESULT  REDIRECT")
    for (path, status, note), (_, ok, _, detail) in zip(rows, results[-len(rows):] if rows else []):
        print(f"{path.ljust(width)}  {str(status).ljust(6)}  {'PASS' if ok else 'FAIL'}    {note}")
        if not ok and "\n" in detail:
            print("    " + detail.split("\n", 1)[1].replace("\n", "\n    "))
    print()

    @check("POST /chat without key == 503", required=True)
    def _chat():
        r = client.post("/chat", json={"message": "hello"})
        assert r.status_code == 503, f"got {r.status_code}"

    phase2(app, client)

    @check("GET /logout redirects to /login")
    def _logout():
        r = client.get("/logout")
        assert r.status_code == 302 and "/login" in r.headers["Location"], f"got {r.status_code}"

    return finish(app)


def phase2(app, client):
    """Logged-in user with saved details: parameterised and POST routes."""
    import re
    from website import db, models

    print("\nPhase 2 (saved details, URL-parameter and POST routes):")

    def http(label, method, path, expect=None, **kw):
        """Request via test client; FAIL on 500/exception or unexpected status."""
        @check(f"{method} {label}")
        def _req():
            r = getattr(client, method.lower())(path, **kw)
            assert r.status_code != 500, "HTTP 500"
            if expect is not None:
                assert r.status_code in expect, f"got {r.status_code}, expected {expect}"
            loc = r.headers.get("Location", "") if 300 <= r.status_code < 400 else ""
            return f"{r.status_code}" + (f" -> {loc}" if loc else "")

    with app.app_context():
        row = (db.session.query(models.JobDetail)
               .filter(models.JobDetail.states.isnot(None), models.JobDetail.employment_type.isnot(None),
                       models.JobDetail.role.isnot(None), models.JobDetail.subclass_description.isnot(None))
               .first())
        subclasses = [row.subclass_description]
        roles = [row.role]
        locations = [row.states.lower()]
        emp_type = row.employment_type
        job_ids = [r[0] for r in db.session.query(models.JobDetail.id).order_by(models.JobDetail.id).limit(3)]
        keywords = []
        for (ant,) in db.session.query(models.AssociationRules.antecedents).distinct().limit(400):
            m = re.fullmatch(r"frozenset\(\{'([^',]+)'\}\)", ant or "")
            if m:
                keywords.append(m.group(1))
            if len(keywords) >= 3:
                break
        for (kw,) in db.session.query(models.dashboard.keyword).limit(50):
            if kw and kw not in keywords and len(keywords) < 5:
                keywords.append(kw)
    print(f"  data: subclasses={subclasses} roles={roles} locations={locations} "
          f"job_ids={job_ids} keywords={keywords}")

    details_form = {
        "fieldOfStudy": "Computer Science",
        "quali": "Bachelor",
        "location": locations[0] if locations else "Kuala Lumpur",
        "yearsOfExp": "3",
        "employmentType": emp_type,
        "skills": ["python", "sql"],
        "dataSubclass": subclasses,
        "dataRole": roles,
    }

    http("/details (before saving)", "GET", "/details", expect=[200])
    http("/recommendation_page (no details -> redirect)", "GET", "/recommendation_page", expect=[302])
    http("/updateDetails (no details -> redirect)", "GET", "/updateDetails", expect=[302])
    http("/preferences (no details -> redirect)", "GET", "/preferences", expect=[302])
    http("/details (save details)", "POST", "/details", expect=[200], data=details_form)

    @check("userDetails row saved by POST /details", required=True)
    def _saved():
        with app.app_context():
            ud = models.userDetails.query.filter_by(user_id=models.User.query.filter_by(email=TEST_EMAIL).first().id).all()
            assert len(ud) == 1 and ud[0].skills == "python, sql", f"rows={[(u.skills, u.role) for u in ud]}"

    http("/show_details", "GET", "/show_details", expect=[200])
    http("/recommendation_page", "GET", "/recommendation_page", expect=[200])
    http("/preferences (-> /updateDetails)", "GET", "/preferences", expect=[302])
    http("/profile", "GET", "/profile", expect=[200])
    http("/updateDetails", "GET", "/updateDetails", expect=[200])
    updated = dict(details_form, skills=["python", "sql", "java"], yearsOfExp="5")
    http("/updateDetails", "POST", "/updateDetails", expect=[200], data=updated)
    nomatch = dict(details_form, location="nowhere-land")
    http("/updateDetails (no-match location)", "POST", "/updateDetails", expect=[200], data=nomatch)
    http("/recommendation_page (no matching jobs)", "GET", "/recommendation_page", expect=[200])
    noskills = dict(details_form, skills=[""], dataRole=[""], dataSubclass=[""], location="", employmentType="")
    http("/updateDetails (empty preferences)", "POST", "/updateDetails", expect=[200], data=noskills)
    http("/recommendation_page (empty preferences)", "GET", "/recommendation_page", expect=[200])
    http("/jobDetails/<id> (empty preferences)", "GET", f"/jobDetails/{job_ids[0]}", expect=[200])
    http("/profile (empty preferences)", "GET", "/profile", expect=[200])
    http("/updateDetails", "POST", "/updateDetails", expect=[200], data=details_form)
    http("/update_profile", "POST", "/update_profile", expect=[302], data={
        "firstName": "Smoke", "lastName": "Tester", "email": TEST_EMAIL,
        "phoneNum": "0123456789", "address": "2 Test Street"})
    http("/update_social_links", "POST", "/update_social_links", expect=[302], data={
        "github": "https://github.com/smoke", "x": "", "instagram": "", "facebook": "", "linkedin": ""})
    http("/profile (after updates)", "GET", "/profile", expect=[200])
    http("/dropdown?query=a", "GET", "/dropdown?query=a", expect=[200])
    http("/search?query=a", "GET", "/search?query=a", expect=[200])

    for kw in keywords:
        http(f"/keyword_details/{kw}", "GET", f"/keyword_details/{kw}", expect=[200])
    http("/keyword_details/<unknown keyword>", "GET", "/keyword_details/zzz-no-such-keyword", expect=[200])
    for jid in job_ids:
        http(f"/jobDetails/{jid}", "GET", f"/jobDetails/{jid}", expect=[200])
    http("/jobDetails/<missing id>", "GET", "/jobDetails/99999999", expect=[404])

    http("/tryForm", "POST", "/tryForm", expect=[200], data={"dataSubclass": subclasses})
    print()


def finish(app=None):
    failed = [r for r in results if not r[1]]
    required_failed = [r for r in failed if r[2]]
    print(f"\nSUMMARY: {len(results) - len(failed)} passed, {len(failed)} failed "
          f"({len(required_failed)} required failures)")
    for name, _, required, _ in failed:
        print(f"  FAIL{' (required)' if required else ''}: {name}")

    if app is not None:
        try:
            from website import db
            with app.app_context():
                db.session.remove()
                db.engine.dispose()
        except Exception:
            pass
    shutil.rmtree(TMP_DIR, ignore_errors=True)
    return 1 if required_failed else 0


if __name__ == "__main__":
    sys.exit(main())
