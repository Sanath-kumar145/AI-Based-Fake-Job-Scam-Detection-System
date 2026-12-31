"""Gunicorn production configuration (Linux / Docker deployments)."""

import os

host = os.getenv("FLASK_HOST", "0.0.0.0")
port = os.getenv("FLASK_PORT", "5000")

bind = os.getenv("GUNICORN_BIND", f"{host}:{port}")
workers = max(1, int(os.getenv("GUNICORN_WORKERS", "2")))
threads = max(1, int(os.getenv("GUNICORN_THREADS", "4")))
timeout = max(10, int(os.getenv("GUNICORN_TIMEOUT", "60")))
graceful_timeout = 30
keepalive = 5

accesslog = "-"
errorlog = "-"
loglevel = os.getenv("LOG_LEVEL", "info").lower()
capture_output = True
