# Running TechVerse locally

Requires Python 3.11 or 3.12 (the pinned numpy/pandas/scikit-learn versions have no wheels for 3.13+).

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

## Configuration

Settings come from environment variables or `WebApp/.env` (see `.env.example`). Nothing is required:
the defaults are a SQLite database in `WebApp/instance/`, CSVs from `<repo>/DATA`, and a random
`SECRET_KEY` per start (set a fixed one to keep sessions across restarts).

- `/maps` and `/Cmaps` need `malaysia-with-regions_.geojson`. It is not in the repo; put it in `DATA/` or set `GEOJSON_PATH`. Without it those pages show a "map data missing" message.
- `/chat` needs the legacy `GEMINI_API_KEY` and the `google-generativeai` package (not in `requirements.txt`); otherwise it returns 503.
- NLTK stopwords are downloaded automatically the first time the dashboard needs them.
