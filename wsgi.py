"""Entry point for a production WSGI server (the Docker image runs it with gunicorn).

Locally, keep using ``python -m app``: it binds to 127.0.0.1 and runs Flask's
development server. Here the host server chooses the address and port.
"""

from app import create_app, init_databases, missing_assets

if missing_assets():
    raise RuntimeError(f"Browser assets not built: {missing_assets()}. See README.md.")
init_databases()
application = create_app()
