import os

from website import create_app

app = create_app()

if __name__ == '__main__': # run the web server if run this file
  host = os.environ.get("FLASK_HOST", "127.0.0.1")
  port = int(os.environ.get("FLASK_PORT", "5000"))
  debug = os.environ.get("FLASK_DEBUG", "").lower() in ("1", "true", "yes")
  app.run(host=host, port=port, debug=debug)
