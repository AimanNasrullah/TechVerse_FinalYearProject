# TechVerse

TechVerse is a web app that analyses IT job advertisements from JobStreet Malaysia to show which skills are
in demand, what they pay, which skills tend to be asked for together, and which jobs fit a user's own skills.
It started as a final-year project at Universiti Teknologi MARA (UiTM), 2024, and was revived and hardened in
2026 as version 1.0.0.

## Features

- **Dashboard:** top trending skills and skill groups, average and median salaries, a word cloud of job
  descriptions, a treemap of job categories, a skill network graph and maps of jobs per state.
- **Trending skills chart** and a searchable list of every skill with its job count.
- **Skill associations:** association rules mined with FP-Growth ("people asking for X also ask for Y"),
  sortable by support and likelihood, plus a detail page per skill.
- **Personal recommendations:** users save their skills and preferences; jobs are ranked with TF-IDF and
  cosine similarity plus location, role and employment-type matching, with suggested skills to learn next.
- **Accounts:** sign-up with optional profile picture, profile and social links, password reset by email code.

## Tech stack

Python, Flask, Flask-SQLAlchemy, Flask-Login, Flask-Migrate (Alembic), Flask-WTF (CSRF), SQLite by default
(PostgreSQL via `DATABASE_URL`), pandas, scikit-learn, NLTK, WordCloud, Plotly, NetworkX, GeoPandas/Folium,
Jinja2 templates with Chart.js and Plotly.js.

## Quick start

Needs [uv](https://docs.astral.sh/uv/getting-started/installation/) (it installs Python 3.14 if missing).

```powershell
cd WebApp
uv sync
uv run flask --app website db upgrade
uv run flask --app website populate-db; uv run flask --app website populate-dbDashboard
uv run flask --app website populate-dbDashboardProgLang; uv run flask --app website populate-associationRules
uv run flask --app website populate-associationProgLang; uv run flask --app website populateFrequentItemsets
uv run python main.py   # http://127.0.0.1:5000, then sign up
```

Full instructions (pip too), configuration and troubleshooting: [`WebApp/RUNNING.md`](WebApp/RUNNING.md).

## Configuration

All settings are optional environment variables (or `WebApp/.env`, see
[`WebApp/.env.example`](WebApp/.env.example)):

| Variable | Purpose | Default |
|---|---|---|
| `SECRET_KEY` | Signs sessions and CSRF tokens; set a fixed value outside local development | random per start |
| `DATABASE_URL` | SQLAlchemy database URL | `sqlite:///techverse.db` (in `WebApp/instance/`) |
| `DATA_DIR` | Folder with the CSV data | `<repo>/DATA` |
| `GEOJSON_PATH` | Malaysia state boundaries for the maps | `<DATA_DIR>/malaysia-with-regions_.geojson` (included) |
| `FLASK_HOST`, `FLASK_PORT`, `FLASK_DEBUG` | Dev server used by `main.py` | `127.0.0.1`, `5000`, off |
| `MAX_CONTENT_LENGTH` | Upload size limit in bytes | 2 MB |
| `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USE_TLS`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_SENDER` | SMTP for password-reset codes | not sent (code logged when `FLASK_DEBUG=1`) |
| `GEMINI_API_KEY` | Legacy chat assistant (needs `google-generativeai`, not installed by default) | chat disabled |

## Testing

```powershell
cd WebApp
uv run python -m pytest          # 529 tests, ~80 s, no network, 99% coverage of website/
```

Plus an end-to-end smoke check, a live HTTP crawler and a real-browser check (headless Edge/Chrome) in
`WebApp/scripts/`; see the table in `WebApp/RUNNING.md`.

## Data

`DATA/` holds the cleaned job dataset (4,839 IT job ads scraped from JobStreet Malaysia in 2024) and the
pre-computed association rules and frequent itemsets the app loads, plus
`malaysia-with-regions_.geojson`: state boundaries ? OpenStreetMap contributors (ODbL 1.0) via
[geoBoundaries](https://www.geoboundaries.org); see `DATA/malaysia-with-regions_.SOURCE.md`. The original scraping and research
notebooks are not part of this repository. Job ads remain the property of their publishers; the data is
included for educational purposes only.

## Project layout

```
DATA/                  CSV data loaded by the populate-* commands
WebApp/main.py         entry point (dev server)
WebApp/pyproject.toml  dependencies (uv.lock pins them; requirements*.txt are generated for pip)
WebApp/website/        Flask app: views.py, auth.py, models.py, config.py, templates/, static/
WebApp/migrations/     Alembic migrations (flask db upgrade)
WebApp/tests/          pytest suite and 50-row fixture CSVs
WebApp/scripts/        smoke, live-HTTP and browser checks
PLAN.md                revival plan and remaining work
CHANGELOG.md           release notes
```
