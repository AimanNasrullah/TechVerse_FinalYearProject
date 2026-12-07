# Running TechVerse locally

Tested with Python 3.14 on Windows. Other recent Python versions (3.11+) should work, but you may need to
adjust the versions in `requirements.txt` if a package has no wheel for your Python.

## PowerShell

```powershell
cd WebApp
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

Copy-Item .env.example .env      # optional; defaults work without it

$env:FLASK_APP = "website"
flask db upgrade
flask populate-db
flask populate-dbDashboard
flask populate-dbDashboardProgLang
flask populate-associationRules
flask populate-associationProgLang
flask populateFrequentItemsets

python main.py                   # http://127.0.0.1:5000
```

## bash

```bash
cd WebApp
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env             # optional; defaults work without it

export FLASK_APP=website
flask db upgrade
flask populate-db
flask populate-dbDashboard
flask populate-dbDashboardProgLang
flask populate-associationRules
flask populate-associationProgLang
flask populateFrequentItemsets

python main.py
```

Run each `populate-*` command once per database; running it twice inserts duplicate rows.
Until they have run, data pages show a "No job data loaded yet" page with these commands.
To start over, delete `WebApp/instance/techverse.db` and repeat the steps.

### Updating an existing database

After pulling a new version, run `flask db upgrade` once (it only applies migrations that are missing;
v1.0.0 adds three password-reset columns to the `user` table). Back up `instance/techverse.db` first.

## Testing

Install the dev tools once: `pip install -r requirements-dev.txt`.

| Check | Command (from `WebApp/`) | Needs a running server? | What it catches |
|---|---|---|---|
| Test suite | `python -m pytest` | no | Regressions in auth, CSRF, data loading, config, every route, the recommender (~80 s, no network) |
| Coverage | `python -m pytest --cov=website` | no | Untested code |
| Smoke check | `python scripts/smoke_check.py --fast` | no | End-to-end run against the real CSVs in a throwaway DB |
| Live HTTP check | `python scripts/live_check.py --db instance/techverse.db` | yes | Broken links/assets on the running server (crawls every page) |
| Browser check | `python scripts/browser_check.py --db instance/techverse.db` | yes | JavaScript errors, charts not drawn, broken images (headless Edge/Chrome; saves screenshots) |

The pytest suite uses small sample CSVs in `tests/fixtures/` and never touches `instance/techverse.db`.
CSRF protection is switched off in most tests and exercised end to end in `tests/test_csrf.py`.
The live and browser checks create a throwaway user and delete it again when `--db` is given.
Run the browser check after any template, CSS or JavaScript change: the pytest suite only sees HTML text.

## Configuration

Settings come from environment variables or `WebApp/.env` (see `.env.example`). Nothing is required:
the defaults are a SQLite database in `WebApp/instance/`, CSVs from `<repo>/DATA`, and a random
`SECRET_KEY` per start (set a fixed one to keep sessions across restarts).

- The state maps (`/maps`, `/Cmaps`, dashboard) use `DATA/malaysia-with-regions_.geojson` (OpenStreetMap / geoBoundaries, ODbL; see `DATA/malaysia-with-regions_.SOURCE.md`). Set `GEOJSON_PATH` to use another file; without one those pages show a "map data missing" message.
- `/chat` needs the legacy `GEMINI_API_KEY` and the `google-generativeai` package (not in `requirements.txt`); otherwise it returns 503 and the chat widget is hidden.
- NLTK stopwords are downloaded automatically the first time the dashboard needs them.
- Password reset ("Forgot password?" on the login page) emails a 6-digit code valid for 15 minutes. Set the
  `MAIL_*` variables to send real mail. Without them no mail is sent; when `FLASK_DEBUG=1` the code is written
  to the server log instead, so resets still work locally.
- Set a fixed `SECRET_KEY` outside local development: with the random default every restart logs users out
  and invalidates open forms (CSRF tokens).
- The dashboard word cloud is generated once (a few seconds on first load) and reused until the job data changes.

## Locked-down Windows machines

If Windows Application Control blocks a compiled package (e.g. `DLL load failed ... Application Control policy`):

- SQLAlchemy: `$env:DISABLE_SQLALCHEMY_CEXT = "1"; pip install --force-reinstall --no-deps --no-binary sqlalchemy SQLAlchemy==2.1.10` (pure-Python build).
- `regex`: an older release such as the pinned `2025.11.3` may be allowed when the newest one is blocked.
