import ast
import csv
from flask import Flask, jsonify, render_template, request
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, current_user
from flask_wtf.csrf import CSRFProtect, CSRFError
from .config import get_config


db = SQLAlchemy()
csrf = CSRFProtect()

def create_app(test_config=None):
    app = Flask(__name__) # flask initialization
    app.config.update(get_config())
    if test_config:
        app.config.update(test_config)
    db.init_app(app)
    # Every POST needs a CSRF token: forms send the hidden csrf_token field, fetch/ajax calls the X-CSRFToken header.
    csrf.init_app(app)

    @app.errorhandler(CSRFError)
    def handle_csrf_error(error):
        message = 'Your session expired or the form was invalid. Please reload the page and try again.'
        if request.is_json or request.path in ('/chat', '/sign-up'):
            return jsonify({'success': False, 'error': message, 'message': message}), 400
        return render_template('error.html', user=current_user, message=message), 400

    migrate=Migrate(app,db)

    from .views import views
    from .auth import auth
    app.register_blueprint(views, url_prefix='/')
    app.register_blueprint(auth, url_prefix='/')

    # models must be imported so Alembic/SQLAlchemy know the tables; schema is created with `flask db upgrade`
    from .models import User,userDetails,JobDetail,dashboardProgLang,dashboard

    login_manager = LoginManager()
    login_manager.login_view = 'auth.login' # where we go if we're not login
    login_manager.init_app(app)  # telling LoginManager which app we're using

    # telling flask, how we load a user
    @login_manager.user_loader
    def load_user(id):
      return db.session.get(User, int(id))  # telling flask what user we're looking for using user id

    from .seed import seed_command
    app.cli.add_command(seed_command)  # `flask seed`: loads every data table, safe to repeat

    # Single-table loaders kept for compatibility; each appends, so running one twice duplicates rows.
    from .models import populate_database, csv_file_path, populateDashboardProgLang, dashboardProgLang_filePath, populateDashboard, dashboardFilePath, populateAssociationProgLang ,associationProgLangFilePath, populateAssociationRules,associationFilePath, frequentItemsetsFilePath,populateFrequentItemsets
    @app.cli.command("populate-db")   # only run if run in terminal
    def populate_db_command():
          """Populate the database with initial data."""
          populate_database(csv_file_path)
          print('Database populated successfully.')

    @app.cli.command('populate-dbDashboardProgLang')
    def populate_dbDashboardProgLang_command():
      populateDashboardProgLang(dashboardProgLang_filePath)
      print('Database populated successfully.')

    @app.cli.command('populate-dbDashboard')
    def populate_dbDashboard_command():
      populateDashboard(dashboardFilePath)
      print('Database populated successfully.')

    @app.cli.command('populate-associationProgLang')
    def populate_associationProgLang_command():
        populateAssociationProgLang(associationProgLangFilePath)
        print('Database populated successfully.')

    @app.cli.command('populate-associationRules')
    def populate_associationRules():
        populateAssociationRules(associationFilePath)
        print('Database populated successfully.')

    @app.cli.command('populateFrequentItemsets')
    def populate_frequentItemsets():
        populateFrequentItemsets(frequentItemsetsFilePath)
        print('Database populated successfully.')

    # Custom filter to format frozensets
    def format_frozenset(value):
    # Safely parse the string representation of the frozenset
      try:
          text = value.strip()
          # literal_eval cannot evaluate the frozenset(...) call itself, so unwrap it to a set literal
          if text.startswith('frozenset(') and text.endswith(')'):
              text = text[len('frozenset('):-1]
          # Safely evaluate the string representation to a Python object
          evaluated_value = ast.literal_eval(text)
          # Ensure it's a frozenset or set
          if isinstance(evaluated_value, (frozenset, set)):
              return ', '.join(sorted(evaluated_value))
          else:
              return value  # Return the original value if it's not a frozenset or set
      except (ValueError, SyntaxError, TypeError, AttributeError):
          return value  # Return the original value if there's a parsing error

    app.jinja_env.filters['format_frozenset'] = format_frozenset

    @app.template_filter()
    def badge_class(frequency):
      if frequency <= 300:
          return 'badge bg-dark'
      elif frequency <= 600:
          return 'badge bg-primary'
      elif frequency <= 800:
          return 'badge bg-danger'
      elif frequency > 801:
          return 'badge bg-success'
      else:
          return 'badge bg-dark'

    app.jinja_env.filters['badge_class'] = badge_class

    @app.template_filter('percent')
    def percent_filter(value):
        return "{:.2f}%".format(value * 100)
    
    app.jinja_env.filters['percent'] = percent_filter

    return app
