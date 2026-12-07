# TechVerse: detailed setup and maintenance guide

The overview, quick start and configuration table are in the [README](../README.md). This guide covers the
details. All commands run from `WebApp/`. Tested with Python 3.14 on Windows.

## With uv (recommended)

The project is managed with [uv](https://docs.astral.sh/uv/): `pyproject.toml` lists the dependencies,
`uv.lock` pins every package, and `.python-version` selects Python 3.14 (uv downloads it if it is not installed).

- `uv sync` creates `.venv` with the app and the dev tools; `uv sync --no-dev` installs only the runtime packages.
- `uv run <command>` keeps `.venv` in sync with `uv.lock` before running, so there is no need to activate it.
- Optional settings: copy `.env.example` to `.env` (PowerShell: `Copy-Item .env.example .env`) and edit it.

## With pip

`requirements.txt` (app) and `requirements-dev.txt` (app + test tools) pin the same versions as `uv.lock`.

```powershell
cd WebApp
python -m venv .venv
.\.venv\Scripts\Activate.ps1     # bash: source .venv/bin/activate
pip install -r requirements.txt

flask --app website db upgrade
flask --app website seed
python main.py
```

## Loading the data

`flask --app website seed` loads all six data tables from the CSV files in `DATA/` (or `DATA_DIR`) and prints
the row count of each (4,839 job ads with the included data). Until it has run, data pages show a
"No job data loaded yet" page.

- Running it again is safe: tables that already have rows are skipped, nothing is duplicated.
- `seed --reset` deletes the rows in the data tables and loads them again, e.g. after the CSVs changed
  (restart a running server afterwards so it rebuilds its cached maps and word cloud). User accounts and saved
  preferences are kept. Each table is replaced in one transaction, so if a CSV is broken that table keeps its
  old rows.
- It stops with a clear message, before changing anything, if the schema is missing (run `db upgrade` first) or
  a CSV file is missing.
- The older single-table commands (`populate-db`, `populate-dbDashboard`, `populate-dbDashboardProgLang`,
  `populate-associationRules`, `populate-associationProgLang`, `populateFrequentItemsets`) still work, but each
  appends its rows, so running one twice duplicates data. Prefer `seed`.

To start completely fresh (this also deletes user accounts), delete `WebApp/instance/techverse.db` and run
`db upgrade` and `seed` again.

### Updating an existing database

After pulling a new version, run `flask --app website db upgrade` once (it only applies migrations that are missing;
v1.0.0 adds three password-reset columns to the `user` table). Back up `instance/techverse.db` first.

## Testing

`uv sync` installs the dev tools (pytest, pytest-cov, websocket-client) by default; with pip use
`pip install -r requirements-dev.txt` and drop the `uv run` prefix below.

| Check | Command (from `WebApp/`) | Needs a running server? | What it catches |
|---|---|---|---|
| Test suite | `uv run python -m pytest` | no | Regressions in auth, CSRF, data loading, config, every route, the recommender (~80 s, no network) |
| Coverage | `uv run python -m pytest --cov=website` | no | Untested code |
| Smoke check | `uv run python scripts/smoke_check.py --fast` | no | End-to-end run against the real CSVs in a throwaway DB |
| Live HTTP check | `uv run python scripts/live_check.py --db instance/techverse.db` | yes | Broken links/assets on the running server (crawls every page) |
| Browser check | `uv run python scripts/browser_check.py --db instance/techverse.db` | yes | JavaScript errors, charts not drawn, broken images (headless Edge/Chrome; saves screenshots) |

The pytest suite uses small sample CSVs in `tests/fixtures/` and never touches `instance/techverse.db`.
CSRF protection is switched off in most tests and exercised end to end in `tests/test_csrf.py`.
The live and browser checks create a throwaway user and delete it again when `--db` is given.
Run the browser check after any template, CSS or JavaScript change: the pytest suite only sees HTML text.

## README screenshots

`docs/screenshots/*.png` are captured from a running server with the full data loaded (`db upgrade` + `seed`):

```bash
uv run python scripts/readme_screenshots.py --db instance/techverse.db
```

It signs up a temporary "Demo User", saves example preferences, captures one region per page with headless
Edge/Chrome and deletes the user again. Re-run it after visible UI changes and commit the updated images.

## Changing dependencies

Edit `pyproject.toml` (or use `uv add` / `uv remove`), then refresh the lock file and the pip files, which are
generated (do not edit them by hand):

```bash
uv lock
uv export --frozen --no-dev --no-hashes -o requirements.txt
uv export --frozen --no-hashes -o requirements-dev.txt
```

Commit `pyproject.toml`, `uv.lock` and both requirements files together.

## Configuration

Settings come from environment variables or `WebApp/.env` (all variables: see the
[README table](../README.md#configuration) and `.env.example`). Nothing is required:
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

Only needed if Windows Application Control (Smart App Control) blocks files, e.g.
`DLL load failed ... An Application Control policy has blocked this file` or `Failed to spawn: flask ... (os error 4551)`.
Normal machines can ignore this section.

- **SQLAlchemy** C extension blocked: rebuild it as pure Python, once per environment (later `uv sync` / `uv run`
  keep it):
  - uv: `$env:DISABLE_SQLALCHEMY_CEXT = "1"; uv sync --no-binary-package sqlalchemy --reinstall-package sqlalchemy`
  - pip: `$env:DISABLE_SQLALCHEMY_CEXT = "1"; pip install --force-reinstall --no-deps --no-binary sqlalchemy SQLAlchemy==2.1.10`
  - check: `uv run python -c "from sqlalchemy.util import _has_cython as h; print(h.HAS_CYEXTENSION)"` prints `False`.
- **`flask` command blocked** (the `.venv\Scripts\flask.exe` launcher): use `uv run python -m flask --app website ...`
  instead of `uv run flask --app website ...` (with pip: `python -m flask ...`).
- **Python downloaded by uv blocked**: install Python 3.14 from python.org and make uv use it:
  `uv sync --python-preference only-system` (or set `UV_PYTHON_PREFERENCE=only-system`).
- `regex`: an older release such as the pinned `2025.11.3` may be allowed when the newest one is blocked;
  pandas 2.3.3 is pinned for the same reason (pandas 3.x was blocked).
- The uv warning `Failed to hardlink files; falling back to full copy` (cache and project on different drives) is
  harmless; set `UV_LINK_MODE=copy` to silence it.
