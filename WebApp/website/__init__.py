import ast
import csv
from flask import Flask
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from .config import get_config


db = SQLAlchemy()

def create_app(test_config=None):
    app = Flask(__name__) # flask initialization
    app.config.update(get_config())
    if test_config:
        app.config.update(test_config)
    db.init_app(app)

    migrate=Migrate(app,db)

    from .views import views
    from .auth import auth
    app.register_blueprint(views, url_prefix='/')
    app.register_blueprint(auth, url_prefix='/')

    # database creation
    from .models import User,userDetails,JobDetail,dashboardProgLang,dashboard

    
    with app.app_context():
        db.create_all()  # This will create the tables if they don't exist

    login_manager = LoginManager()
    login_manager.login_view = 'auth.login' # where we go if we're not login
    login_manager.init_app(app)  # telling LoginManager which app we're using

    # telling flask, how we load a user
    @login_manager.user_loader
    def load_user(id):
      return User.query.get(int(id))  # telling flask what user we're looking for using user id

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
          # Safely evaluate the string representation to a Python object
          evaluated_value = ast.literal_eval(value)
          # Ensure it's a frozenset or set
          if isinstance(evaluated_value, (frozenset, set)):
              return ', '.join(sorted(evaluated_value))
          else:
              return value  # Return the original value if it's not a frozenset or set
      except (ValueError, SyntaxError):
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
