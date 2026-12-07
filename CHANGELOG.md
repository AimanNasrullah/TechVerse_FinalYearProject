# Changelog

## Unreleased

### Setup
- Managed with uv: `WebApp/pyproject.toml` (same pinned dependencies, dev tools in a `dev` group), `uv.lock`
  and `.python-version` (3.14). `uv sync` creates the environment; `uv run ...` runs commands in it.
- `requirements.txt` / `requirements-dev.txt` are now generated from `uv.lock` with `uv export` and pin every
  package, not only the direct dependencies, so pip installs exactly the tested set.
- Troubleshooting for Windows Application Control extended to uv (pure-Python SQLAlchemy, blocked `flask.exe`
  launcher, system Python).
- New `flask --app website seed` command loads all six data tables in one step and prints their row counts.
  It is safe to re-run (tables that already have rows are skipped); `--reset` reloads the data tables in place,
  one transaction per table, and keeps user accounts. Missing schema or CSV files are reported before anything
  changes. The six `populate-*` commands still work. Fresh setup is now `uv sync`, `db upgrade`, `seed`.
- The "No job data loaded yet" page shows the single `seed` command; the command text was nearly invisible
  (dark on dark) and is now readable.

### Documentation
- Released under the MIT License (`LICENSE`); the README notes that it covers the code, not the data.
- README rewritten: overview with screenshots, features, tech stack, prerequisites, uv quick start,
  configuration, database (SQLite, PostgreSQL, migrations, seeding), testing, project structure,
  troubleshooting, data sources and licences, acknowledgements. `WebApp/RUNNING.md` is now the detailed guide
  and no longer repeats the README.
- `scripts/readme_screenshots.py` captures the README screenshots (`docs/screenshots/`) from a running server.

### Testing
- Tests for `flask seed` (100% coverage of `website/seed.py`).
- Fixed a flaky login test that compared whole pages including the per-second CSRF token timestamp.

## 1.0.0 (2026-12-07)

First release of the revived 2024 final-year project.

### Runs again
- One-command install from a pinned `requirements.txt` (the original was empty); tested on Python 3.14.
- Configuration from environment variables / `.env` instead of hardcoded secrets and absolute Windows paths.
- SQLite by default; one clean baseline Alembic migration (the old migrations could not build a database).
- Data pages explain how to load the data instead of crashing on an empty database.

### Security
- Password reset rebuilt: 6-digit codes from `secrets`, stored hashed, 15-minute expiry, 5-attempt limit,
  one-time use; the new password can only be set after verifying the code in the same session (previously
  anyone could reset any account's password).
- CSRF protection on every form and on the sign-up and chat requests.
- Login required on profile, social-link and profile-picture updates and on every data page.
- Login and forgot-password no longer reveal which emails have accounts.
- Uploads: file-type check on sign-up, random file names, 2 MB limit.
- Email settings from `MAIL_*` variables; no hardcoded sender address; mail actually authenticates.
- Chat history is per user (was shared by all users); chat messages are rendered as text (XSS fix);
  the chat widget is hidden when no LLM is configured.
- No more passwords in server logs or the browser console; password hash no longer passed to templates.

### Fixes
- Charts not drawn (Chart.js ES-module build), JavaScript errors on every page, broken images and dead links.
- Crashes: job details and recommendations without saved preferences, duplicate-email sign-up, state map
  scale, missing password field on login, password-reset pages, empty recommendation results.
- Saving preferences twice created duplicate rows; blank "years of experience" stored invalid data;
  profile edits accepted empty names and invalid emails.
- State maps work out of the box: the missing boundary file is replaced by open data (OpenStreetMap via
  geoBoundaries, ODbL, credited under each map); all 4,839 jobs are placed, the whole country is in view and
  states without jobs are grey. Maps are built in memory and cached instead of written to `static/`.
- Dashboard search for skills like `c#` (URL encoding); readable "no matching jobs" message.

### Performance
- Dashboard: ~0.5 s and ~90 KB per load (was ~4.8 s and ~4.8 MB): the word cloud is generated once and
  cached, and Plotly.js is loaded once from the CDN instead of being inlined in every response.

### Removed
- Scratch pages `/try`, `/tryForm`, `/mencuba`, `/element`, `/leftSidebar`, unused templates, dead code,
  unused imports and the unused `seaborn` and `mlxtend` dependencies.

### Testing
- 529 pytest tests (99% coverage), plus smoke, live-HTTP and headless-browser check scripts.
