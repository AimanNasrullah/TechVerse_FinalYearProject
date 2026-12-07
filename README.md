# TechVerse

**IT job-market insights for Malaysia: which skills are in demand, what they pay, which skills go together,
and which jobs fit you.**

TechVerse is a Flask web app built on 4,839 IT job advertisements scraped from JobStreet Malaysia. It shows
trending skills and salaries on an interactive dashboard, mines skill associations with FP-Growth, maps jobs by
state, and recommends jobs and skills to learn next from a user's own profile. It started as a final-year
project at Universiti Teknologi MARA (UiTM) in 2024 and was revived and hardened in 2026 (v1.0.0).

| Trending skills | Skill network |
|---|---|
| ![Bar chart of the most requested IT skills](docs/screenshots/trending-skills.png) | ![Network graph of skills that appear together in job ads](docs/screenshots/skill-network.png) |
| **Salaries, skill share and word cloud** | **Job categories and jobs per state** |
| ![Pie and bar charts of top skills, average salaries and a word cloud of job descriptions](docs/screenshots/salaries-wordcloud.png) | ![Treemap of job categories and a map of Malaysia with job counts per state](docs/screenshots/categories-map.png) |
| **Skill association rules** | **Personal recommendations** |
| ![Searchable, sortable table of FP-Growth association rules](docs/screenshots/association-rules.png) | ![Recommended skills to learn and the best-matching jobs for a user](docs/screenshots/recommendations.png) |

## Contents

[Features](#features) · [Tech stack](#tech-stack) · [Prerequisites](#prerequisites) ·
[Quick start](#quick-start) · [Configuration](#configuration) · [Database](#database) · [Testing](#testing) ·
[Project structure](#project-structure) · [Troubleshooting](#troubleshooting) ·
[Data sources and licences](#data-sources-and-licences) · [Acknowledgements](#acknowledgements) ·
[License](#license)

## Features

- **Dashboard** – top trending skills, the most requested skill sets, average low/median/high salaries, a word
  cloud of job descriptions, a treemap of job categories, an interactive skill network and maps of jobs per state.
- **Trending skills chart** – share or count of job ads per skill, plus a searchable list of every skill.
- **Skill associations** – FP-Growth association rules ("jobs asking for X also ask for Y"), searchable and
  sortable by support and likelihood, with a detail page per skill.
- **Personal recommendations** – users save their skills, location, role, category and employment type; jobs
  are ranked with TF-IDF and cosine similarity plus preference matching, with suggested skills to learn next.
- **Accounts** – sign-up with optional profile picture, profile and social links, and password reset by emailed
  one-time code.
- **Security** – CSRF protection on every form, login-protected pages, hashed short-lived reset codes, no account
  enumeration, hardened uploads, configuration from the environment.

## Tech stack

| Area | Tools |
|---|---|
| Web | Python 3.14, Flask 3.1, Jinja2, Flask-Login, Flask-WTF (CSRF) |
| Data | SQLAlchemy 2.1 / Flask-SQLAlchemy, Flask-Migrate (Alembic), SQLite by default, PostgreSQL via `DATABASE_URL` |
| Analysis | pandas, scikit-learn (TF-IDF, cosine similarity), NLTK, NetworkX, WordCloud |
| Charts and maps | Chart.js, Plotly, GeoPandas, Folium (Leaflet) |
| Tooling | uv (dependencies and lock file), pytest + pytest-cov, headless-browser checks over the DevTools protocol |

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/). It installs Python 3.14 automatically if it is
  missing. (Without uv: Python 3.14 and pip, see [`WebApp/RUNNING.md`](WebApp/RUNNING.md#with-pip).)
- Git, to clone the repository.
- Optional: Microsoft Edge or Google Chrome, only for the browser check and for regenerating the screenshots.

Developed and tested on Windows; the commands below work the same in PowerShell and bash.

## Quick start

```bash
git clone https://github.com/AimanNasrullah/TechVerse_FinalYearProject.git
cd TechVerse_FinalYearProject/WebApp

uv sync                                   # create .venv from uv.lock
uv run flask --app website db upgrade     # create the database (SQLite in WebApp/instance/)
uv run flask --app website seed           # load the job data from DATA/ (a few seconds)
uv run python main.py                     # http://127.0.0.1:5000
```

Open http://127.0.0.1:5000, sign up, and save your preferences under **Preferences** to get recommendations.
No configuration is needed for a local run.

## Configuration

All settings are optional environment variables, or a `WebApp/.env` file (copy
[`WebApp/.env.example`](WebApp/.env.example); `.env` is never committed).

| Variable | Purpose | Default |
|---|---|---|
| `SECRET_KEY` | Signs sessions and CSRF tokens; set a fixed value outside local development | random per start |
| `DATABASE_URL` | SQLAlchemy database URL | `sqlite:///techverse.db` (in `WebApp/instance/`) |
| `DATA_DIR` | Folder with the CSV data | `<repo>/DATA` |
| `GEOJSON_PATH` | Malaysia state boundaries for the maps | `<DATA_DIR>/malaysia-with-regions_.geojson` (included) |
| `FLASK_HOST`, `FLASK_PORT`, `FLASK_DEBUG` | Development server used by `main.py` | `127.0.0.1`, `5000`, off |
| `MAX_CONTENT_LENGTH` | Upload size limit in bytes | 2 MB |
| `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USE_TLS`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_SENDER` | SMTP for password-reset codes | no mail sent (code logged when `FLASK_DEBUG=1`) |
| `GEMINI_API_KEY` | Legacy chat assistant (needs `google-generativeai`, not installed by default) | chat disabled |

Behaviour notes (mail, maps, chat, caching) are in [`WebApp/RUNNING.md`](WebApp/RUNNING.md#configuration).

## Database

- **SQLite (default)** – a file at `WebApp/instance/techverse.db`, created by `db upgrade`. Nothing to install.
- **PostgreSQL** – set `DATABASE_URL`, e.g. `postgresql://USER:PASSWORD@localhost:5432/techverse`, then run the
  same `db upgrade` and `seed` commands. The driver (`psycopg2-binary`) is included. SQLite is the tested
  configuration; PostgreSQL has not been verified end to end yet.
- **Migrations** – the schema is managed by Alembic through Flask-Migrate (`WebApp/migrations/`). After pulling
  a new version, run `uv run flask --app website db upgrade` (back up the database first).
- **Seeding** – `uv run flask --app website seed` loads the six data tables from `DATA/` and prints their row
  counts. It is safe to re-run: tables that already have data are skipped. `seed --reset` reloads the data tables
  (for example after the CSVs changed) and keeps user accounts.

Details, including starting from scratch and the older single-table `populate-*` commands:
[`WebApp/RUNNING.md`](WebApp/RUNNING.md#loading-the-data).

## Testing

```bash
cd WebApp
uv run python -m pytest                          # 543 tests, ~80 s, no network, 99% coverage of website/
uv run python scripts/smoke_check.py --fast      # end-to-end run on the real CSVs in a throwaway database
```

The pytest suite uses small fixture CSVs and never touches your database. With the app running, two more
checks crawl it over HTTP (`scripts/live_check.py`) and in a headless browser (`scripts/browser_check.py`,
catches JavaScript errors and charts that fail to draw). See the
[testing table in `WebApp/RUNNING.md`](WebApp/RUNNING.md#testing).

## Project structure

```
DATA/                        job-ad CSVs and state boundaries loaded by `flask seed`
docs/screenshots/            README screenshots (scripts/readme_screenshots.py)
WebApp/
  main.py                    entry point (development server)
  pyproject.toml, uv.lock    dependencies; requirements*.txt are generated from the lock for pip users
  website/
    __init__.py              app factory, CLI commands, template filters
    views.py, auth.py        pages, dashboard, recommender; sign-up, login, profile, password reset
    models.py, seed.py       database models and CSV loaders; `flask seed`
    config.py                settings from the environment / .env
    templates/, static/      Jinja2 templates, CSS, JavaScript, images
  migrations/                Alembic migrations (`flask db upgrade`)
  tests/                     pytest suite and 50-row fixture CSVs
  scripts/                   smoke, live-HTTP and browser checks; screenshot capture
  RUNNING.md                 detailed setup, testing and maintenance guide
CHANGELOG.md                 release notes
PLAN.md                      revival plan and remaining work
```

## Troubleshooting

- **"No job data loaded yet" page** – the database exists but is empty: run `uv run flask --app website seed`.
- **`Missing table(s)` when seeding** – run `uv run flask --app website db upgrade` first.
- **Locked-down Windows (Smart App Control / Application Control)** – if you see `An Application Control policy
  has blocked this file` or `Failed to spawn: flask`, use `uv run python -m flask ...` instead of
  `uv run flask ...` and rebuild SQLAlchemy without its C extension. Step-by-step fixes:
  [`WebApp/RUNNING.md`](WebApp/RUNNING.md#locked-down-windows-machines).
- **Logged out after every restart** – set a fixed `SECRET_KEY`.
- **Password-reset email not arriving** – set the `MAIL_*` variables; locally, run with `FLASK_DEBUG=1` and read
  the code from the server log.

## Data sources and licences

- **Job advertisements** (`DATA/*.csv`) – 4,839 IT job ads scraped from [JobStreet Malaysia](https://my.jobstreet.com)
  in 2024, cleaned and pre-processed, with pre-computed association rules and frequent itemsets. The ads remain
  the property of their publishers; they are included for educational and research purposes only. Recruiter
  email addresses and phone numbers were removed.
- **State boundaries** (`DATA/malaysia-with-regions_.geojson`) – © OpenStreetMap contributors, via
  [geoBoundaries](https://www.geoboundaries.org), under the
  [Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/). The maps credit
  OpenStreetMap under each map; see [`DATA/malaysia-with-regions_.SOURCE.md`](DATA/malaysia-with-regions_.SOURCE.md).
- The original scraper and research notebooks are not part of this repository.

## Acknowledgements

TechVerse was first built as a final-year project at Universiti Teknologi MARA (UiTM), 2024. Thanks to UiTM
and everyone who supported the project, and to the maintainers of the open-source libraries and the
OpenStreetMap and geoBoundaries projects it builds on.

## License

The source code is released under the [MIT License](LICENSE), © 2024-2026 Aiman Nasrullah. The licence covers
the code only: the job-advertisement data and the state boundaries keep their own terms (see
[Data sources and licences](#data-sources-and-licences)).
