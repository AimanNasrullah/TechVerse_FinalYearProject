"""`flask --app website seed`: load every data table from the CSV files in DATA/ in one step.

Unlike the single-table populate-* commands, seeding is safe to repeat: a table that already has rows is
skipped. `--reset` empties the data tables and loads them again. User accounts and saved preferences are
never touched.
"""
from pathlib import Path

import click
import sqlalchemy as sa
from flask.cli import with_appcontext

from . import db, models

# label, model, loader name in models, module-level default path variable in models.
# Loaders and paths are looked up at call time so tests (and DATA_DIR) can point them elsewhere.
SEED_TABLES = [
    ("job ads", models.JobDetail, "populate_database", "csv_file_path"),
    ("skill salaries", models.dashboard, "populateDashboard", "dashboardFilePath"),
    ("language salaries", models.dashboardProgLang, "populateDashboardProgLang", "dashboardProgLang_filePath"),
    ("association rules", models.AssociationRules, "populateAssociationRules", "associationFilePath"),
    ("language rules", models.AssociationRulesProgLang, "populateAssociationProgLang",
     "associationProgLangFilePath"),
    ("frequent itemsets", models.FrequenItemsets, "populateFrequentItemsets", "frequentItemsetsFilePath"),
]


def _row_count(model):
    return db.session.scalar(sa.select(sa.func.count()).select_from(model))


def seed_database(reset=False):
    """Load each data table from its CSV and return a list of (label, action, rows) tuples.

    action is "loaded" (table was empty), "reloaded" (--reset) or "skipped" (already had rows).
    Raises click.ClickException, before changing anything, if the schema or a needed CSV file is missing.
    """
    inspector = sa.inspect(db.engine)
    missing_tables = [model.__tablename__ for _, model, _, _ in SEED_TABLES
                      if not inspector.has_table(model.__tablename__)]
    if missing_tables:
        raise click.ClickException(
            f"Missing table(s): {', '.join(missing_tables)}. "
            "Create the schema first: flask --app website db upgrade")

    plan = []
    for label, model, loader_name, path_var in SEED_TABLES:
        existing = _row_count(model)
        plan.append((label, model, getattr(models, loader_name), Path(getattr(models, path_var)), existing))

    missing_files = [str(path) for _, _, _, path, existing in plan
                     if (reset or not existing) and not path.is_file()]
    if missing_files:
        raise click.ClickException(
            "Missing data file(s): " + ", ".join(missing_files) + ". Check DATA_DIR (default: <repo>/DATA).")

    results = []
    for label, model, loader, path, existing in plan:
        if existing and not reset:
            results.append((label, "skipped", existing))
            continue
        try:
            if existing:
                # Not committed here: the loader's commit removes the old rows and adds the new ones together.
                db.session.execute(sa.delete(model))
            loader(path)
        except Exception as error:
            db.session.rollback()
            raise click.ClickException(
                f"Loading {label} from {path.name} failed ({type(error).__name__}: {error}); "
                "that table was left unchanged.") from error
        results.append((label, "reloaded" if existing else "loaded", _row_count(model)))
    return results


@click.command("seed")
@click.option("--reset", is_flag=True,
              help="Delete the rows in the data tables and load them again (user accounts are kept).")
@with_appcontext
def seed_command(reset):
    """Load the job data from DATA/ (skips tables that already have rows)."""
    results = seed_database(reset=reset)
    for label, action, rows in results:
        click.echo(f"{label:<20} {action:<9} {rows:>6} rows")
    skipped = sum(action == "skipped" for _, action, _ in results)
    if skipped:
        click.echo(f"{skipped} table(s) already had data and were skipped; use --reset to reload them.")
    else:
        click.echo("Seeding complete.")
