# PLAN.md — Revival plan for "TechVerse" (FYP_PROJECT)

> **Status (2026-12-07, v1.0.0 tagged locally):** Job 1 (run), Job 2 (security + fixes) and Job 3 (tests +
> review) are done; see `CHANGELOG.md`. Deviations: Python 3.14 instead of 3.11/3.12 (only version available;
> pins updated), the old migrations were replaced by one baseline. Remaining: Job 4 (push; needs the repo URL
> and a decision on the recruiter emails/phone numbers inside `DATA/DataAfterCleanAndPreprocess.csv`),
> Job 5 (Anthropic API key readiness), Job 6 (Claude chat). Open question 4 is resolved: the state maps use
> open OpenStreetMap boundaries from geoBoundaries (`DATA/malaysia-with-regions_.SOURCE.md`). The notes below describe the state *before* the work.

Written 2026-12-07 by a read-only scoping session. Nothing in the repo was changed, installed, or run;
only this file was created. Every later session should read this file first, then work one job at a time.

---

## 1. Overview

**What it is.** A final-year-project (UiTM, 2024) called *TechVerse*: a Flask web app that analyses
scraped JobStreet Malaysia IT job ads to show trending skills, salaries, keyword association rules
(FP-Growth via `mlxtend`), maps of jobs by state, and a content-based job recommender (TF-IDF + cosine
similarity) for logged-in users. It also has a Gemini-powered "IT career" chatbot (`/chat`).

**Tech stack (as last working, Dec 2024).**
- Python 3.11 (venvs say 3.11.8 and 3.11.2), Windows-only setup.
- Flask 3.1.0, Flask-SQLAlchemy 3.1.1, SQLAlchemy 2.0.36, Flask-Login 0.6.3, Flask-Migrate 4.0.7 / Alembic 1.14.0,
  Werkzeug 3.1.3, psycopg2 2.9.10 → **PostgreSQL** database.
- Data/ML: pandas 2.2.3, numpy 2.2.0, scikit-learn 1.6.0, mlxtend 0.23.3, nltk 3.9.1, wordcloud 1.9.4,
  matplotlib 3.9.3, seaborn 0.13.2, plotly 5.24.1, networkx 3.4.2, geopandas 1.0.1, folium 0.18.0.
- LLM: `google-generativeai` 0.8.3 with model `gemini-1.5-pro`; `python-dotenv` 1.0.1.
- Frontend: Jinja2 templates on an HTML5 UP theme (jQuery, Font Awesome), Chart.js/Plotly in pages.
- Scraper (offline, separate): Selenium + bundled `chromedriver-win64/chromedriver.exe` + requests + BeautifulSoup.

These exact versions come from `WebApp/.venv/Lib/site-packages/*.dist-info` and are the best available
"known good" pin set, because **both `WebApp/requirements.txt` and `WebApp/requirememts.txt` are empty (0 bytes)**.

**Size (rough).**
- The app: `WebApp/website/` = 4 Python files, ~2,100 lines (`views.py` 1,546, `models.py` 224, `auth.py` 213,
  `__init__.py` 109) + 26 Jinja templates (~230 KB) + 8 Alembic migrations.
- Around it: ~15 Jupyter notebooks (research / data prep), ~5 scraper scripts (~450 lines), ~30 CSV data files
  (several 13–45 MB), report PDFs/DOCX, a 47 MB MP4, a 51 MB zip, two committed virtualenvs
  (`WebApp/.venv`, `WebApp/env`, plus `try/venv`, `try/tablesHTML/env`). The folder has >2,000 files, most of them venv/vendor.

**How it is meant to run** (from `req.txt`, `ImportantForProjects.txt`, `WebApp/main.py`; PowerShell):
```
cd WebApp
python -m venv .venv ; .\.venv\Scripts\activate ; pip install ...
$env:FLASK_APP = "website"
flask db upgrade                       # Alembic migrations in WebApp/migrations
flask populate-db                      # loads DATA/DataAfterCleanAndPreprocess.csv  -> job_detail
flask populate-dbDashboard             # DATA/new_df_dashboard.csv
flask populate-dbDashboardProgLang     # DATA/new_df_dashboard_programmingLanguage.csv
flask populate-associationRules        # DATA/newAssociationRules.csv
flask populate-associationProgLang     # DATA/new_associationRulesProgLang.csv
flask populateFrequentItemsets         # DATA/newFrequentItemsets.csv
python main.py                         # serves on 0.0.0.0:5000
```
Entry point: `WebApp/main.py` → `website.create_app()` (`WebApp/website/__init__.py`).
Blueprints: `views` (`WebApp/website/views.py`) and `auth` (`WebApp/website/auth.py`), both at `/`.

**Git state.** The local folder is **not a git repository** (no `.git`). A public GitHub repo
`AimanNasrullah/TechVerse_FinalYearProject` exists but only holds an old 11-file skeleton
(last push 2024-09-10, `main` branch only, includes a committed `__pycache__`). Per the owner, the revived
project goes to a **new, empty** repo instead (URL to be provided).

---

## 2. Current state

### Strengths
- Clear app structure: app factory (`create_app`), blueprints, SQLAlchemy models, Alembic migrations.
- Passwords hashed with Werkzeug `scrypt` (`auth.py:89`, `auth.py:209`).
- Upload filenames sanitised with `secure_filename` (`auth.py:115`).
- The processed data the app needs already exists as CSVs in `DATA/` (no scraping needed to revive).
- A complete, version-pinned dependency set can be recovered from `WebApp/.venv` (listed above).
- `ast.literal_eval` (not `eval`) is used to parse frozenset strings (`__init__.py`, `format_frozenset`).
- No raw SQL string building found; DB access goes through the ORM (low SQL-injection risk).

### Problems (things that will stop it running on a fresh machine)
1. **No dependency manifest**: `WebApp/requirements.txt` and `WebApp/requirememts.txt` (typo) are empty.
   `req.txt` (root) is a notes file, not installable (lists `re`, `req`, both `psycopg2` and `psycopg2-binary`).
2. **Hardcoded absolute Windows paths** to data files:
   - `WebApp/website/models.py:36, 59, 82, 143, 176, 209` → `D:/FYP_PROJECT/DATA/*.csv`
     (the folder is now `D:\LAPTOP GIGABYTE\FYP_PROJECT`, so these are already wrong).
   - `WebApp/website/views.py:540, 618` → `C:/Users/emann/Documents/malaysia-with-regions_.geojson`
     — **this GeoJSON file is not in the repo at all**; `/Cmaps` and `/maps` will 500.
   - Scraper: `Scraping/jobstreet_scrape.py:23` chromedriver path; `README.txt:1-2`.
3. **Config hardcoded** in `create_app` (`WebApp/website/__init__.py:13-14`): secret key and a PostgreSQL URI.
   No env-based config, no test config, `db.create_all()` runs on every app start alongside Alembic.
4. **Heavy work at import time** in `views.py`: `load_dotenv()` + `genai.configure(...)` + model construction
   at module import (`views.py:41-78`). Importing the app needs `google-generativeai` installed and blocks testing.
   NLTK `stopwords` corpus must be downloaded separately (`views.py:24-25`).
5. **Gemini model `gemini-1.5-pro` is retired** and the `google-generativeai` SDK is deprecated (assumption based on
   Google's 2025 deprecations — verify). `/chat` will fail even with a key. This is replaced in Job 5/6.
6. **Email sending is broken**: `auth.py:168` calls `server.login(from_email)` with no password, so
   forgot-password never delivers a code.
7. `Flask.run(host="0.0.0.0")` in `main.py:7` exposes the dev server on the LAN.

### Security smells (fix in Job 2; never print secret values)
| Where | Issue |
|---|---|
| `WebApp/website/__init__.py:13` | Hardcoded `SECRET_KEY` value |
| `WebApp/website/__init__.py:14` | Hardcoded `SQLALCHEMY_DATABASE_URI` (PostgreSQL, likely includes user/password) |
| `req.txt:53-54`, `req.txt:124-125` | Copies of the same config values in a notes file |
| `try/.env`, `WebApp/website/.env` | Env files (not opened); assume they hold a Gemini API key. Must never be committed |
| `auth.py:157` | Personal Gmail address hardcoded as sender (personal data, not a secret; move to env) |
| `auth.py:203-214` `/reset_password` | **Account takeover**: resets the password for any `?email=` without checking the verification code was passed |
| `auth.py:181` | 4-digit code from `random.randint` (not `secrets`), no expiry, no attempt limit |
| `auth.py:192-197` `/verify_code` | Crashes (500) if email unknown (`user` is None) |
| `auth.py:213` | `redirect(url_for('login'))` should be `auth.login` → BuildError after reset |
| `auth.py:65`, `auth.py:102` | Debug `print` of form data incl. passwords to stdout |
| `auth.py:131` `/update_profilePic`, `views.py:1456` `/update_profile`, `views.py:1477` `/update_social_links` | No `@login_required`; anonymous call crashes on `current_user.id` |
| `auth.py:113-125` | Uploaded files overwrite by name, no size limit; `/sign-up` path skips `allowed_file` check |
| `views.py:80-93` `/chat` | Unauthenticated, no rate limit, and a **module-global `history` list shared by all users** (privacy leak + unbounded memory) |
| `views.py:1374` | Password hash passed into the `profile.html` template context |
| `views.py:1471` | Bare `except:` |
| No CSRF protection on any form (no Flask-WTF / CSRFProtect) |
| `chromedriver-win64/chromedriver.exe` (17 MB binary) and two virtualenvs live in the tree |

### Risks / unknowns
- **Data size**: `DATA/DataAfterCleanAndPreprocess.csv` (13.7 MB) is the main dataset; bigger copies exist
  (`try.csv`, `Scraping/filtered_jobstreet_data.csv`, `JupyterNoteCode/FP-GROWTH/ecommerce_transaction_dataset.csv` 45 MB).
  GitHub rejects files >100 MB and warns >50 MB; `Documentation/drive-download-*.zip` (51 MB) and
  `Documentation/VIDEO PRESENTATION.mp4` (47 MB) must not be pushed.
- **Personal documents**: `Documentation/` holds report, ethics approval and university forms with the
  student's name/ID — do not publish without the owner's explicit OK (assume: exclude).
- Scraped JobStreet data in a public repo may conflict with their ToS (assume: publish only the derived
  aggregate CSVs the app needs, or keep the repo private — see open questions).
- `views.py` is a 1,546-line file with ~190 comment lines and much commented-out/dead code; several routes
  are scratch pages (`/try`, `/tryForm`, `/mencuba`, `/element`, `/leftSidebar`).
- Untested: there are **zero tests** anywhere.
- Unknown whether the migrations reproduce the current schema exactly (`db.create_all()` may have hidden drift).

### Not in scope (assumption)
Notebooks, `Scraping/`, `demoWebiste/`, `JupyterNoteCode/`, `try/`, `NOTES/`, root `home.html` are research
artefacts. They stay on disk but are **not** revived. Re-scraping JobStreet is out of scope.

---

## 3. Jobs

All jobs work inside `WebApp/` unless stated. Each job starts by creating its own git branch (see §5).
Job 1 must run first; it also initialises git, so later jobs can branch.

### Job 1 — Get it installing and running (REQUIRED, do first)
- **Goal:** a fresh clone installs with one command and serves pages backed by the existing data.
- **Files:** `WebApp/requirements.txt`, `WebApp/website/__init__.py`, `WebApp/website/models.py`,
  `WebApp/website/views.py` (import-time code, paths only), new `WebApp/website/config.py`, new `WebApp/.env.example`,
  root `.gitignore`.
- **Steps:**
  1. `git init` in the repo root on branch `main`; write `.gitignore` FIRST (see Job 4 list) so venvs, `.env`,
     `__pycache__`, large data and `Documentation/` are never staged. Commit only `.gitignore` + `PLAN.md` as the baseline.
     Then `git checkout -b job1-run`.
  2. Write `WebApp/requirements.txt` pinned to the versions in §1 (drop `google-generativeai`,
     `google-api-python-client` and friends if Job 5 will replace Gemini; otherwise keep them). Use
     `psycopg2-binary` only. Delete the empty `requirememts.txt` typo file.
  3. Add `config.py` that reads `SECRET_KEY`, `DATABASE_URL`, `DATA_DIR` from the environment (`python-dotenv`),
     with a dev fallback `DATABASE_URL=sqlite:///techverse.db` so it runs without Postgres. Replace
     `__init__.py:13-14` with it. Do not copy the old values.
  4. Replace the 6 absolute paths in `models.py` with `Path(DATA_DIR) / "<file>.csv"`, `DATA_DIR` defaulting to
     `<repo>/DATA`. For the missing GeoJSON (`views.py:540,618`), make `/maps` and `/Cmaps` render a friendly
     "map data missing" message when the file is absent (owner may supply it later; path via `GEOJSON_PATH`).
  5. Move Gemini setup out of module import into a lazy helper so the app imports without the LLM package/key.
     Wrap `nltk.download('stopwords', quiet=True)` in a one-time helper or document it.
  6. Keep `flask db upgrade` as the schema path; remove `db.create_all()` from `create_app` only if migrations
     produce all tables on an empty SQLite/Postgres DB — otherwise keep it and note it.
  7. `main.py`: `host` and `debug` from env, default `127.0.0.1`.
  8. Write a short `WebApp/RUNNING.md` (or README section) with the exact commands.
- **Done when:** in a fresh venv on Python 3.11 or 3.12: `pip install -r WebApp/requirements.txt` succeeds;
  `flask --app website db upgrade` and all six `populate-*` commands succeed against SQLite;
  `flask --app website run` starts; `GET /login` returns 200; after sign-up + login, `GET /` returns 200
  (check with the Flask test client or `curl`). `python -c "import website"` works with **no** `.env` present.
- **Cost:** medium. **Model:** Sonnet — multi-file but mechanical; needs care with Flask/SQLAlchemy, not deep reasoning.

### Job 2 — Fix what is broken and harden auth (REQUIRED for a public repo)
- **Goal:** remove the security holes and runtime crashes in §2 without changing features.
- **Files:** `WebApp/website/auth.py`, `WebApp/website/views.py`, `WebApp/website/templates/{verify_code,reset_password,profile}.html`.
- **Steps:**
  1. Password reset: store a token/flag in the Flask session after `/verify_code` succeeds, require it in
     `/reset_password`; generate codes with `secrets.randbelow`, 6 digits, 15-min expiry (add `verification_expires`
     column via a new Alembic migration), max 5 attempts.
  2. Handle unknown email in `/verify_code`; fix `url_for('auth.login')` (`auth.py:213`).
  3. SMTP: read `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_SENDER` from env; if unset, log
     the code to the console in dev instead of failing silently.
  4. Add `@login_required` to `/update_profilePic`, `/update_profile`, `/update_social_links`.
  5. Remove password-printing debug lines (`auth.py:65,102`) and the hash from the profile context (`views.py:1374`).
  6. Uploads: enforce `allowed_file` on sign-up too, `MAX_CONTENT_LENGTH = 2 MB`, random filename (uuid).
  7. Add `Flask-WTF` `CSRFProtect` and `{{ csrf_token() }}` in every POST form (sign-up uses fetch/JSON: send the
     header `X-CSRFToken`).
  8. `/chat`: require login; keep history per user in the session (cap ~20 turns) instead of the global list.
  9. Delete scratch routes `/try`, `/tryForm`, `/mencuba`, `/element` (and their templates) only if no template links
     to them (grep `url_for('views.<name>')` first). Replace bare `except:` with `except SQLAlchemyError`.
- **Done when:** the Job 3 test suite (or, if Job 3 is dropped, a manual test-client script) shows: reset without a
  verified code → 302/403, not a password change; anonymous POST to the three profile routes → redirect to login;
  `/verify_code?email=nobody@x` → 200 with flash, not 500; `grep -rn "print(f" WebApp/website/auth.py` finds no password output;
  `pip-audit -r WebApp/requirements.txt` (if available) reports no high-severity issues, or each is listed in the PR.
- **Cost:** medium. **Model:** Sonnet — well-known Flask security fixes; Opus not needed.

### Job 3 — Add tests, then a second agent reviews them (REQUIRED; teaches agent workflows)
- **Goal:** a pytest suite that keeps the app working, built with a two-pass "writer → reviewer" agent workflow.
- **Files:** new `WebApp/tests/` (`conftest.py`, `test_auth.py`, `test_views_smoke.py`, `test_models_populate.py`,
  `test_recommendation.py`), `WebApp/pytest.ini` or `pyproject.toml`, small fixture CSVs in `WebApp/tests/fixtures/`
  (≤ 50 rows each, cut from `DATA/` files).
- **Steps:**
  1. **Pass A — writer (Sonnet):** `conftest.py` builds the app with `TESTING=True`, `DATABASE_URL=sqlite:///:memory:`,
     `WTF_CSRF_ENABLED=False`, runs `db.create_all()`, loads fixture CSVs through the existing `populate*` functions,
     and provides a logged-in client fixture. Mock the LLM client (no network in tests).
     Write tests for: sign-up validation, login/logout, password reset flow (incl. Job 2 fixes if merged),
     each `populate*` loader, a smoke test that every GET route returns 200/302 (not 500) for a logged-in user,
     `format_frozenset`/`badge_class`/`percent` filters, and the TF-IDF recommender returns ranked jobs for a
     user with skills.
  2. **Pass B — reviewer (a separate agent run, fresh context, given only the diff and this job text):** check for
     tests that assert nothing, tests that only pass because of mocks, missing negative cases, flaky ordering,
     and network/file-system leaks. It writes findings to `WebApp/tests/REVIEW.md`, then the writer fixes them.
  3. Add `pytest-cov`; record coverage in the PR description.
  4. Optional: GitHub Actions workflow `.github/workflows/tests.yml` running `pytest` on Python 3.11 (add in Job 4's PR if Job 4 runs first).
- **Done when:** `cd WebApp && pytest -q` passes with no network access; `pytest --cov=website` shows
  `auth.py` ≥ 70% and `models.py` ≥ 70% and overall ≥ 50%; `tests/REVIEW.md` exists and every item is marked fixed or "won't fix + reason".
- **Cost:** large (two passes). **Model:** Sonnet for the writer; **Opus for the reviewer** — a reviewer that is
  stronger than the writer catches weak assertions better, and review is short so the cost is bounded.
  *(Learning note: this is the "generator / critic" pattern. Try the same with Haiku as writer to see the quality gap.)*

### Job 4 — Prepare and push to the new GitHub repo (REQUIRED)
- **Goal:** a clean, secret-free history pushed to the owner's new empty repo.
- **Files:** root `.gitignore`, root `README.md`, `WebApp/.env.example`, optionally `LICENSE`.
- **Steps:**
  1. `.gitignore` must cover at least: `.env`, `*.env`, `**/.venv/`, `**/env/`, `**/venv/`, `__pycache__/`, `*.pyc`,
     `.ipynb_checkpoints/`, `*.db`, `WebApp/website/static/images/propic/*` (user uploads, keep `default.png`),
     `chromedriver-win64/`, `Documentation/`, `*.mp4`, `*.zip`, `*.wbk`, `try/`, `demoWebiste/`, `outputFilePath`, `try.csv`,
     big CSVs not needed by the app (`Scraping/**/*.csv`, `JupyterNoteCode/**/*.csv`, `DATA/DataAfterPreprocess.csv`,
     `DATA/jobstreet_scraped_data.csv`, `demo/job_data_demo.csv`). Keep the six CSVs `models.py` loads (§1) and the
     small `WebApp/website/static/csv/*`.
  2. Secret scan before the first push: `git ls-files | xargs grep -nIiE "secret_key|password|api_key|postgresql://|AIza|sk-ant-"`
     and, if available, `gitleaks detect --no-git` or `detect-secrets scan`. Confirm `__init__.py:13-14` and
     `req.txt:53-54,124-125` no longer contain values (Job 1 removes the first; for `req.txt` either delete the
     values or exclude the file — assume: move useful notes into README and exclude `req.txt`).
  3. Check `git ls-files | xargs du -ch | tail -1` and that no tracked file is > 50 MB
     (`git ls-files -z | xargs -0 du -m | sort -n | tail`).
  4. Write `README.md`: what TechVerse is, screenshot (optional), stack, setup commands from Job 1,
     env vars table (from `.env.example`), data provenance note, "built as a UiTM final-year project, 2024".
  5. `git remote add origin <URL from owner>`; `git push -u origin main` and the job branches.
     **Never force-push**; if the remote is not empty, stop and ask.
  6. **Rotate** the old `SECRET_KEY`, Postgres password and Gemini key regardless (they lived in plain files on disk
     and possibly in the old public repo) — this is the owner's manual step; list it in the PR/README checklist.
- **Done when:** `git status` is clean; the secret-scan command returns no real secrets; largest tracked file < 50 MB;
  `git push` succeeded without `--force`; a fresh `git clone` of the new repo + Job 1's setup commands reaches `GET /login` → 200.
- **Cost:** small. **Model:** Haiku — checklist work; but if a secret is found in history, switch to Sonnet.

### Job 5 — Make it ready for an Anthropic API key (REQUIRED)
- **Goal:** config reads `ANTHROPIC_API_KEY` from the environment; nothing is hardcoded; the app runs fine with no key.
- **Files:** `WebApp/website/config.py`, `WebApp/.env.example`, `WebApp/requirements.txt`, new `WebApp/website/llm.py`, README env table.
- **Steps:**
  1. Add `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` (default: the current Sonnet model id; check
     the Anthropic models docs at implementation time) to `config.py`, read only via `os.environ` / dotenv.
  2. `.env.example` lists every variable with empty or dummy values: `SECRET_KEY=`, `DATABASE_URL=sqlite:///techverse.db`,
     `DATA_DIR=`, `GEOJSON_PATH=`, `MAIL_*=`, `ANTHROPIC_API_KEY=`, `ANTHROPIC_MODEL=`.
  3. `llm.py` exposes `is_llm_enabled()` and `get_client()` (lazy, returns `None` without a key). Add `anthropic`
     to `requirements.txt` (pinned to the version installed at implementation time).
  4. Remove Gemini config from `views.py` (the old key env var name stays unused). `/chat` returns
     `503 {"error": "chat disabled: ANTHROPIC_API_KEY not set"}` when no key.
  5. Startup log line says "LLM: enabled/disabled" — never log the key.
- **Done when:** `grep -rnE "sk-ant-|ANTHROPIC_API_KEY *= *['\"]" WebApp --include=*.py` finds nothing;
  with the variable unset the app starts and `POST /chat` → 503; a unit test sets a fake key via `monkeypatch.setenv`
  and asserts `get_client()` is not None (no network call).
- **Cost:** small. **Model:** Haiku — small config change with exact instructions.

### Job 6 — Optional: Claude-powered career chat (separate, droppable)
- **Goal:** replace the dead Gemini chatbot with Claude, grounded in the app's own data.
- **Files:** `WebApp/website/llm.py`, `/chat` route in `views.py`, the chat widget template(s)
  (grep `fetch('/chat'` in `templates/`), `WebApp/tests/test_chat.py`.
- **Steps:**
  1. Port the system prompt from `views.py:75` (IT careers + FP-Growth explainer) to Claude Messages API,
     `max_tokens` ~1024, temperature 0.3; per-user history from Job 2 (session, capped).
  2. Ground answers: inject the top 10 trending skills and top association rules for the user's chosen skills
     (already computed in `views.py`) into the system prompt, so the bot talks about *this* dataset.
  3. Timeouts (30 s), error handling → friendly message; simple per-user rate limit (e.g. 20 messages/hour in session).
  4. Tests mock the Anthropic client and check prompt contents and error paths.
  5. *(Learning extension)* add one tool the model can call, e.g. `get_skill_stats(skill)` that queries the DB —
     a minimal tool-use agent loop.
- **Done when:** `pytest WebApp/tests/test_chat.py` passes offline; with a real key set, manually
  `POST /chat {"message":"What should I learn after Python?"}` as a logged-in user returns 200 with a reply
  mentioning skills from the dataset.
- **Cost:** medium. **Model:** Sonnet — API integration + prompt design; Opus unnecessary.

---

## 4. Suggested order

1. **Job 1 (run)** — everything depends on a running app and on `git init`.
2. **Job 5 (API-key readiness)** — tiny, and it removes the Gemini import that Job 1 had to work around; do it
   before tests so tests target the final config.
3. **Job 2 (fixes)** — must happen before anything is public.
4. **Job 4 (push)** — after Job 2 so the first public commit is secret-free and not exploitable.
   If time is very short, push to a **private** repo right after Job 1 instead, and make it public later.
5. **Job 3 (tests + review)** — protects the work; can also run before Job 4 if the repo stays private.
6. **Job 6 (Claude chat)** — nice-to-have.

Dependencies: 1 → everything; 5 → 6; 2 should precede public 4; 3 is easier after 2 and 5 (fewer moving parts).

**Budget (~18 h of credit):** rough share 1 ≈ 25%, 5 ≈ 5%, 2 ≈ 20%, 4 ≈ 5%, 3 ≈ 30%, 6 ≈ 15%.
**Drop order if time runs out:** Job 6 first, then Job 3's reviewer pass (keep the writer pass),
then Job 2 steps 6–9 (keep steps 1–5). Never drop Job 1, Job 4's secret scan, or Job 5.

---

## 5. Safety notes

- **One branch per job:** `job1-run`, `job2-fixes`, `job3-tests`, `job4-publish`, `job5-apikey`, `job6-claude-chat`.
  Merge to `main` only after the job's "done" check passes. Never force-push. Never rewrite history after the first push.
- **Never open, print, or commit** `try/.env`, `WebApp/website/.env`, or any value from
  `WebApp/website/__init__.py:13-14` / `req.txt:53-54,124-125`. When referring to them, use file:line only.
- **Do not touch:** `DATA/` contents (source of truth for the app; read only), `Documentation/` (personal
  documents), notebooks, `Scraping/` (never run the scraper — it hits JobStreet), `chromedriver-win64/`.
  Do not delete the old venvs from disk; just ignore them in git.
- **Database:** use SQLite for dev/tests. Do not run migrations or `populate-*` against the owner's existing
  Postgres unless they ask; `populate_*` functions insert rows and may duplicate data if run twice.
- **What could break:**
  - numpy 2.x / pandas 2.2 / scikit-learn 1.6 / geopandas need Python ≥ 3.10; Python 3.13 may lack wheels for some
    pins — use 3.11 or 3.12.
  - `geopandas`/`pyogrio` installs are heavy on Windows; if install fails, make the map routes optional (lazy import).
  - Removing `db.create_all()` can hide missing migrations; verify on an empty DB.
  - CSRF (Job 2) will break the sign-up `fetch` JSON flow unless the header is sent.
  - The frozenset strings in association-rule CSVs are parsed by `ast.literal_eval`; keep it, never switch to `eval`.
- Windows paths: the owner works on Windows (PowerShell). Use `pathlib` everywhere and give both PowerShell and bash commands in docs.

---

## 6. Open questions for the owner

1. **New GitHub repo URL**, and should it be **public or private**? (Assumed: public after Job 2; private earlier if pushed early.)
2. Is it OK to publish the derived job-data CSVs (scraped from JobStreet)? (Assumed: yes for the six aggregate/cleaned
   files the app loads, no for raw scrapes.)
3. Should `Documentation/` (report, forms, video) be in the repo? (Assumed: **no** — personal and too large.)
4. Do you still have `malaysia-with-regions_.geojson`? Without it the two map pages stay disabled.
5. Should the revived app keep **PostgreSQL** as the main DB, or is SQLite fine for a portfolio demo? (Assumed: SQLite default, Postgres via `DATABASE_URL`.)
6. Which features matter most for you — dashboard, association rules, recommender, chat? (Affects what Job 3 tests first.)
7. Keep the forgot-password email feature (needs a Gmail app password) or drop it?
8. Do you want to keep the old public repo `TechVerse_FinalYearProject` as is, archive it, or delete it? It may expose old code; rotate the old secret key / DB password / Gemini key either way.
