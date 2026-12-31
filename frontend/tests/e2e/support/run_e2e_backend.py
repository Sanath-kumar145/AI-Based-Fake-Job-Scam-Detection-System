"""Isolated E2E Flask server runner for Phase 6J-12 browser integration tests.

Strict isolation guarantees:
- NEVER reads backend/.env or connects to the production/default database.
- Uses an explicit isolated MongoDB test database ONLY when BOTH
  E2E_TEST_MONGO_URI and E2E_TEST_DB_NAME are set and E2E_TEST_DB_NAME is not a
  production/default name (e.g., 'fake_job_detection').
- Otherwise runs the real Flask application (create_app("testing")) with
  ML_ENABLED=True (real active V1 serving_aligned_pipeline.joblib + rules engine)
  backed by a thread-safe in-memory fake MongoDB adapter.
- Seeds ONE synthetic admin account (e2e.admin@jobshield.test) using the
  E2E_ADMIN_PASSWORD env var (or an ephemeral random password). Never prints
  passwords, tokens, URIs, or secrets.
"""

from __future__ import annotations

import copy
import os
import secrets
import sys
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from flask import jsonify, request
from werkzeug.security import generate_password_hash
from werkzeug.serving import make_server

REPO_ROOT = Path(__file__).resolve().parents[4]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

FORBIDDEN_DB_NAMES = {"fake_job_detection", "production", "prod", "main", "default"}
E2E_ADMIN_EMAIL = os.getenv("E2E_ADMIN_EMAIL", "e2e.admin@jobshield.test").strip().lower()
E2E_ADMIN_PASSWORD = os.getenv("E2E_ADMIN_PASSWORD") or ""
E2E_PORT = int(os.getenv("E2E_BACKEND_PORT", "5055"))
E2E_HOST = os.getenv("E2E_BACKEND_HOST", "127.0.0.1")
RUN_ID = os.getenv("E2E_RUN_ID") or f"run_{uuid.uuid4().hex[:10]}"

TEST_MONGO_URI = (os.getenv("E2E_TEST_MONGO_URI") or "").strip()
TEST_DB_NAME = (os.getenv("E2E_TEST_DB_NAME") or "").strip()

if TEST_MONGO_URI or TEST_DB_NAME:
    if not (TEST_MONGO_URI and TEST_DB_NAME):
        raise RuntimeError(
            "Both E2E_TEST_MONGO_URI and E2E_TEST_DB_NAME must be set together."
        )
    if TEST_DB_NAME.lower() in FORBIDDEN_DB_NAMES:
        raise RuntimeError(
            f"Refusing unsafe E2E_TEST_DB_NAME='{TEST_DB_NAME}'. Use an isolated test database."
        )
    MONGO_MODE = "isolated_live_mongodb"
else:
    MONGO_MODE = "isolated_in_memory_harness"

# Set safe env vars BEFORE importing app.config so BaseConfig picks them up cleanly.
os.environ["FLASK_ENV"] = "testing"
os.environ["CORS_ORIGINS"] = "http://127.0.0.1:5173,http://localhost:5173"
os.environ["ML_ENABLED"] = "true"
os.environ["RATELIMIT_ENABLED"] = "false"
if MONGO_MODE == "isolated_live_mongodb":
    os.environ["MONGO_ENABLED"] = "true"
    os.environ["MONGO_URI"] = TEST_MONGO_URI
    os.environ["MONGO_DB_NAME"] = TEST_DB_NAME
else:
    os.environ["MONGO_ENABLED"] = "false"
    os.environ.pop("MONGO_URI", None)
    os.environ["MONGO_DB_NAME"] = "jobshield_e2e_in_memory_harness"

from app import create_app  # noqa: E402
from app.extensions import ensure_mongo_indexes, get_db  # noqa: E402
from app.models.analysis_model import ANALYSES_COLLECTION  # noqa: E402
from app.models.notification_model import NOTIFICATIONS_COLLECTION  # noqa: E402
from app.models.report_model import REPORTS_COLLECTION  # noqa: E402
from app.models.session_model import SESSIONS_COLLECTION  # noqa: E402
from app.models.token_model import (  # noqa: E402
    PASSWORD_RESET_TOKENS_COLLECTION,
    TOKEN_BLOCKLIST_COLLECTION,
)
from app.models.user_model import ROLE_ADMIN, USERS_COLLECTION, build_user_document  # noqa: E402
from app.services.ml_service import _CACHE, _load_artifact  # noqa: E402


class ThreadSafeE2ECollection:
    """Thread-safe wrapper around AdminFakeCollection for concurrent Playwright requests."""

    def __init__(self, inner: Any, lock: threading.RLock) -> None:
        self._inner = inner
        self._lock = lock

    def create_index(self, keys: Any, **kwargs: Any) -> str:
        with self._lock:
            return self._inner.create_index(keys, **kwargs)

    def insert_one(self, doc: dict[str, Any]) -> Any:
        with self._lock:
            return self._inner.insert_one(doc)

    def find_one(self, query: dict[str, Any], *_args: Any, **_kwargs: Any) -> dict[str, Any] | None:
        with self._lock:
            return self._inner.find_one(query)

    def find(self, query: dict[str, Any], *_args: Any, **_kwargs: Any) -> Any:
        with self._lock:
            return self._inner.find(query)

    def count_documents(self, query: dict[str, Any]) -> int:
        with self._lock:
            return self._inner.count_documents(query)

    def update_one(self, query: dict[str, Any], update: dict[str, Any], **_kwargs: Any) -> Any:
        with self._lock:
            return self._inner.update_one(query, update)

    def update_many(self, query: dict[str, Any], update: dict[str, Any], **_kwargs: Any) -> Any:
        from tests.test_admin import _matches_admin_query
        from tests.test_auth import FakeUpdateResult

        with self._lock:
            matched = 0
            modified = 0
            for doc in self._inner.docs:
                if _matches_admin_query(doc, query):
                    matched += 1
                    if "$set" in update:
                        changed = False
                        for k, v in update["$set"].items():
                            if doc.get(k) != v:
                                doc[k] = copy.deepcopy(v)
                                changed = True
                        if changed:
                            modified += 1
            return FakeUpdateResult(matched, modified)

    def find_one_and_update(self, query: dict[str, Any], update: dict[str, Any], **kwargs: Any) -> Any:
        with self._lock:
            return self._inner.find_one_and_update(query, update, **kwargs)

    def delete_one(self, query: dict[str, Any]) -> Any:
        with self._lock:
            return self._inner.delete_one(query)

    def delete_many(self, query: dict[str, Any]) -> int:
        from tests.test_admin import _matches_admin_query

        with self._lock:
            kept = [d for d in self._inner.docs if not _matches_admin_query(d, query)]
            removed = len(self._inner.docs) - len(kept)
            self._inner.docs[:] = kept
            return removed

    def aggregate(self, pipeline: list[dict[str, Any]]) -> list[dict[str, Any]]:
        with self._lock:
            return self._inner.aggregate(pipeline)

    @property
    def docs(self) -> list[dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._inner.docs)


class ThreadSafeE2EDatabase:
    """Thread-safe in-memory MongoDB stand-in for isolated E2E runs."""

    def __init__(self) -> None:
        from tests.test_admin import AdminFakeCollection

        self._lock = threading.RLock()
        self._col_cls = AdminFakeCollection
        self._collections: dict[str, ThreadSafeE2ECollection] = {}

    def __getitem__(self, name: str) -> ThreadSafeE2ECollection:
        with self._lock:
            if name not in self._collections:
                self._collections[name] = ThreadSafeE2ECollection(
                    self._col_cls(name), self._lock
                )
            return self._collections[name]

    def list_collection_names(self) -> list[str]:
        with self._lock:
            return list(self._collections.keys())


def _build_app():
    if not E2E_ADMIN_EMAIL.endswith(".test"):
        raise RuntimeError("E2E_ADMIN_EMAIL must use the reserved .test domain.")

    app = create_app("testing")
    app.config["ML_ENABLED"] = True
    app.config["RATELIMIT_ENABLED"] = False
    app.config["CORS_ORIGINS"] = ["http://127.0.0.1:5173", "http://localhost:5173"]
    app.config["JWT_SECRET_KEY"] = os.getenv("E2E_JWT_SECRET") or secrets.token_hex(32)
    # Keep exact production session timeout values unchanged.
    app.config["SESSION_IDLE_TIMEOUT_MINUTES"] = 30
    app.config["SESSION_ABSOLUTE_TIMEOUT_MINUTES"] = 480
    app.config["SESSION_WARNING_SECONDS"] = 120

    if MONGO_MODE == "isolated_in_memory_harness":
        fake_db = ThreadSafeE2EDatabase()
        app.extensions["mongo_db"] = fake_db
        app.extensions["mongo_state"] = "connected"
        ensure_mongo_indexes(fake_db, app=app)  # type: ignore[arg-type]
    else:
        from app.extensions import init_mongo

        app.config["MONGO_ENABLED"] = True
        app.config["MONGO_URI"] = TEST_MONGO_URI
        app.config["MONGO_DB_NAME"] = TEST_DB_NAME
        init_mongo(app)

    # Seed isolated synthetic admin account (never logs password).
    with app.app_context():
        db = get_db(app)
        if db is None:
            raise RuntimeError("E2E database failed to initialize.")
        existing_admin = db[USERS_COLLECTION].find_one({"email": E2E_ADMIN_EMAIL})
        if existing_admin is None and E2E_ADMIN_PASSWORD:
            admin_doc = build_user_document(
                full_name="E2E Synthetic Admin",
                email=E2E_ADMIN_EMAIL,
                password_hash=generate_password_hash(E2E_ADMIN_PASSWORD),
                phone="+1 555 010 0001",
            )
            admin_doc["role"] = ROLE_ADMIN
            admin_doc["e2e_run_id"] = RUN_ID
            db[USERS_COLLECTION].insert_one(admin_doc)

    # Track exact users created during this run for safe, scoped cleanup.
    created_test_user_ids: set[str] = set()

    @app.get("/__e2e__/status")
    def e2e_status():
        with app.app_context():
            db = get_db(app)
            ml_loaded = bool(_load_artifact(app)) if app.config.get("ML_ENABLED") else False
            ml_status = {
                "loaded": ml_loaded,
                "model_version": _CACHE.model_version,
                "validation_f1_threshold": _CACHE.validation_f1_threshold,
                "advisory_threshold": app.config.get("ML_THRESHOLD"),
            }
            counts = {}
            if db is not None and MONGO_MODE == "isolated_in_memory_harness":
                for col in (
                    USERS_COLLECTION,
                    ANALYSES_COLLECTION,
                    REPORTS_COLLECTION,
                    NOTIFICATIONS_COLLECTION,
                    SESSIONS_COLLECTION,
                ):
                    counts[col] = db[col].count_documents({})
            return jsonify(
                {
                    "ok": True,
                    "mongo_mode": MONGO_MODE,
                    "db_name": app.config.get("MONGO_DB_NAME"),
                    "run_id": RUN_ID,
                    "ml_enabled": bool(app.config.get("ML_ENABLED")),
                    "ml_status": ml_status,
                    "session_policy": {
                        "idle_timeout_minutes": app.config["SESSION_IDLE_TIMEOUT_MINUTES"],
                        "absolute_timeout_minutes": app.config["SESSION_ABSOLUTE_TIMEOUT_MINUTES"],
                        "warning_seconds": app.config["SESSION_WARNING_SECONDS"],
                    },
                    "counts": counts,
                }
            )

    @app.post("/__e2e__/track-user")
    def e2e_track_user():
        payload = request.get_json(silent=True) or {}
        email = str(payload.get("email") or "").strip().lower()
        if not email.endswith(".test"):
            return jsonify({"ok": False, "error": "Only .test synthetic emails may be tracked."}), 400
        with app.app_context():
            db = get_db(app)
            user_doc = db[USERS_COLLECTION].find_one({"email": email}) if db is not None else None
            if not user_doc:
                return jsonify({"ok": False, "error": "User not found."}), 404
            created_test_user_ids.add(str(user_doc["_id"]))
            return jsonify({"ok": True, "user_id": str(user_doc["_id"])})

    @app.post("/__e2e__/backdate-session")
    def e2e_backdate_session():
        payload = request.get_json(silent=True) or {}
        email = str(payload.get("email") or "").strip().lower()
        mode = str(payload.get("mode") or "").strip()
        if not email.endswith(".test"):
            return jsonify({"ok": False, "error": "Refusing non-.test email."}), 400
        if mode not in {"warning_idle", "expired_idle", "warning_absolute", "expired_absolute"}:
            return jsonify({"ok": False, "error": "Unsupported backdate mode."}), 400

        with app.app_context():
            db = get_db(app)
            user_doc = db[USERS_COLLECTION].find_one({"email": email}) if db is not None else None
            if not user_doc:
                return jsonify({"ok": False, "error": "User not found."}), 404
            user_id = str(user_doc["_id"])
            sessions = list(db[SESSIONS_COLLECTION].find({"user_id": user_id, "revoked": False}))
            if not sessions:
                return jsonify({"ok": False, "error": "No active session found."}), 404

            now = datetime.now(timezone.utc)
            updated = 0
            for s in sessions:
                updates: dict[str, Any] = {}
                if mode == "warning_idle":
                    # 29m10s idle => 50s remaining before 30m idle expiry (inside 2m warning window)
                    updates["last_activity_at"] = now - timedelta(minutes=29, seconds=10)
                elif mode == "expired_idle":
                    # 31m idle => server MUST reject with 401
                    updates["last_activity_at"] = now - timedelta(minutes=31)
                elif mode == "warning_absolute":
                    # Created 7h59m ago => ~60s left before 8h absolute expiry
                    created = now - timedelta(hours=7, minutes=59)
                    updates["created_at"] = created
                    updates["absolute_expires_at"] = now + timedelta(seconds=60)
                    updates["last_activity_at"] = now - timedelta(minutes=29)
                elif mode == "expired_absolute":
                    created = now - timedelta(hours=8, minutes=5)
                    updates["created_at"] = created
                    updates["absolute_expires_at"] = now - timedelta(minutes=5)
                    updates["last_activity_at"] = now - timedelta(seconds=30)

                db[SESSIONS_COLLECTION].update_one({"_id": s["_id"]}, {"$set": updates})
                updated += 1
            return jsonify({"ok": True, "mode": mode, "sessions_updated": updated})

    @app.post("/__e2e__/cleanup-user")
    def e2e_cleanup_user():
        payload = request.get_json(silent=True) or {}
        email = str(payload.get("email") or "").strip().lower()
        if not email.endswith(".test") or email == E2E_ADMIN_EMAIL:
            return jsonify({"ok": False, "error": "Cleanup refused for non-ephemeral email."}), 400
        with app.app_context():
            db = get_db(app)
            user_doc = db[USERS_COLLECTION].find_one({"email": email}) if db is not None else None
            if not user_doc:
                return jsonify({"ok": True, "deleted": 0})
            uid = str(user_doc["_id"])
            if uid not in created_test_user_ids:
                return jsonify({"ok": False, "error": "User not registered by current test run."}), 403
            deleted = 0
            for col in (
                ANALYSES_COLLECTION,
                REPORTS_COLLECTION,
                NOTIFICATIONS_COLLECTION,
                SESSIONS_COLLECTION,
                TOKEN_BLOCKLIST_COLLECTION,
                PASSWORD_RESET_TOKENS_COLLECTION,
            ):
                if MONGO_MODE == "isolated_in_memory_harness":
                    deleted += db[col].delete_many({"user_id": uid})
                else:
                    res = db[col].delete_many({"user_id": uid})
                    deleted += int(getattr(res, "deleted_count", 0))
            db[USERS_COLLECTION].delete_one({"_id": user_doc["_id"]})
            created_test_user_ids.discard(uid)
            return jsonify({"ok": True, "deleted": deleted + 1})

    @app.post("/__e2e__/shutdown")
    def e2e_shutdown():
        return jsonify({"ok": True})

    return app


def main() -> None:
    app = _build_app()
    server = make_server(E2E_HOST, E2E_PORT, app, threaded=True)
    print(f"E2E_BACKEND_READY mode={MONGO_MODE} url=http://{E2E_HOST}:{E2E_PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
