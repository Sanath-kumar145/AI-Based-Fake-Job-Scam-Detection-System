"""Production WSGI entry point for JobShield AI Flask backend.

Usage:
  Linux / Docker (Gunicorn):
    gunicorn -c gunicorn.conf.py wsgi:app

  Windows / cross-platform (Waitress):
    python wsgi.py

Forces production configuration so Flask's debug server is never used in production.
"""

import os

from app import create_app

app = create_app("production")

if app.config.get("DEBUG"):
    raise RuntimeError("DEBUG mode must be disabled in production WSGI serving.")


def main() -> None:
    from waitress import serve

    host = os.getenv("FLASK_HOST", "127.0.0.1")
    port = int(os.getenv("FLASK_PORT", "5000"))
    threads = max(1, int(os.getenv("WAITRESS_THREADS", "4")))
    serve(app, host=host, port=port, threads=threads)


if __name__ == "__main__":
    main()
