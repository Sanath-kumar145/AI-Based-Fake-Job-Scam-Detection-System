"""Firebase Admin ID-token verification service (Google provider ONLY).

Verifies Firebase ID tokens issued by Firebase Authentication using the official
Firebase Admin SDK, strictly enforcing:
- Signature, expiry, project audience/issuer, and revocation checks.
- Sign-in provider MUST equal 'google.com' (rejects password/anonymous/other).
- Verified email address required.
- Extracts the original Google subject ID from `firebase.identities['google.com']`
  so existing GIS Google accounts can be linked safely without duplicates.
- Never logs raw ID tokens, private keys, service-account JSON, or raw errors.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import firebase_admin
from firebase_admin import auth as firebase_auth
from firebase_admin import credentials as firebase_credentials
from flask import Flask, current_app

from app.utils.validators import is_valid_email, normalize_email

REQUIRED_SIGN_IN_PROVIDER = "google.com"
_FIREBASE_APP_NAME = "jobshield-firebase-auth"


@dataclass(frozen=True)
class VerifiedFirebaseGoogleIdentity:
    """Validated identity claims extracted solely from a verified Firebase token."""

    firebase_uid: str
    email: str
    full_name: str
    google_sub: str | None = None


@dataclass(frozen=True)
class FirebaseVerificationResult:
    """Outcome of verifying a Firebase ID token."""

    ok: bool
    identity: VerifiedFirebaseGoogleIdentity | None = None
    error: str | None = None
    message: str = ""
    status_code: int = 401


class _FirebaseState:
    """Process-local thread-safe cache for the dedicated Firebase Admin app."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.config_fingerprint: tuple[str, str, str] | None = None
        self.fb_app: firebase_admin.App | None = None


_STATE = _FirebaseState()


def reset_firebase_cache() -> None:
    """Clear cached Firebase Admin app state (primarily for isolated tests)."""
    with _STATE.lock:
        if _STATE.fb_app is not None:
            try:
                firebase_admin.delete_app(_STATE.fb_app)
            except Exception:
                pass
        _STATE.fb_app = None
        _STATE.config_fingerprint = None


def _resolve_app(app: Flask | None) -> Flask:
    return app if app is not None else current_app


def _get_firebase_config(app: Flask) -> tuple[str, str, str]:
    project_id = str(app.config.get("FIREBASE_PROJECT_ID") or "").strip()
    cred_path = str(app.config.get("FIREBASE_CREDENTIALS_PATH") or "").strip()
    cred_json = str(app.config.get("FIREBASE_CREDENTIALS_JSON") or "").strip()
    return project_id, cred_path, cred_json


def is_firebase_configured(app: Flask | None = None) -> bool:
    """Return True when Firebase Admin credentials are supplied via config."""
    target_app = _resolve_app(app)
    _project_id, cred_path, cred_json = _get_firebase_config(target_app)
    return bool(cred_json or cred_path)


def _derive_display_name(raw_name: object, email: str) -> str:
    """Sanitize display name from verified token claims with a safe fallback."""
    if isinstance(raw_name, str):
        cleaned = " ".join(raw_name.strip().split())
        if len(cleaned) >= 2:
            return cleaned[:120]
    local_part = email.split("@", 1)[0].strip()
    fallback = " ".join(
        local_part.replace(".", " ").replace("_", " ").replace("-", " ").split()
    )
    if len(fallback) >= 2:
        return fallback[:120]
    return "Google User"


def _extract_google_sub(firebase_claims: dict[str, Any]) -> str | None:
    """Extract the verified Google provider subject ID if present."""
    identities = firebase_claims.get("identities")
    if not isinstance(identities, dict):
        return None
    google_ids = identities.get(REQUIRED_SIGN_IN_PROVIDER)
    if not isinstance(google_ids, list):
        return None
    for item in google_ids:
        if isinstance(item, str) and item.strip():
            return item.strip()
    return None


def _get_or_init_firebase_app(
    app: Flask,
) -> tuple[firebase_admin.App | None, FirebaseVerificationResult | None]:
    """Lazily initialize the dedicated Firebase Admin app from env config."""
    project_id, cred_path, cred_json = _get_firebase_config(app)
    if not cred_json and not cred_path:
        app.logger.warning(
            "Firebase authentication rejected because service-account credentials are not configured."
        )
        return None, FirebaseVerificationResult(
            ok=False,
            error="Service Unavailable",
            message="Firebase authentication is not configured on this server.",
            status_code=503,
        )

    fingerprint = (project_id, cred_path, cred_json)
    with _STATE.lock:
        if _STATE.fb_app is not None and _STATE.config_fingerprint == fingerprint:
            return _STATE.fb_app, None

        if _STATE.fb_app is not None:
            try:
                firebase_admin.delete_app(_STATE.fb_app)
            except Exception:
                pass
            _STATE.fb_app = None
            _STATE.config_fingerprint = None

        try:
            if cred_json:
                parsed = json.loads(cred_json)
                if not isinstance(parsed, dict) or parsed.get("type") != "service_account":
                    raise ValueError("Invalid service account JSON structure.")
                cred_project_id = str(parsed.get("project_id") or "").strip()
                if project_id and cred_project_id and cred_project_id != project_id:
                    raise ValueError("Firebase project ID does not match credentials.")
                effective_project_id = project_id or cred_project_id
                cred = firebase_credentials.Certificate(parsed)
            else:
                path_obj = Path(cred_path)
                if not path_obj.is_file():
                    raise FileNotFoundError("Firebase credentials file not found.")
                effective_project_id = project_id
                cred = firebase_credentials.Certificate(str(path_obj))

            options = {"projectId": effective_project_id} if effective_project_id else None
            try:
                fb_app = firebase_admin.initialize_app(
                    cred, options=options, name=_FIREBASE_APP_NAME
                )
            except ValueError:
                # Handle an already-registered named app safely after external reset.
                fb_app = firebase_admin.get_app(name=_FIREBASE_APP_NAME)

            _STATE.fb_app = fb_app
            _STATE.config_fingerprint = fingerprint
            return fb_app, None
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            # Never log paths, JSON content, private keys, or raw exception messages.
            app.logger.error(
                "Firebase Admin initialization failed (%s).", type(exc).__name__
            )
            return None, FirebaseVerificationResult(
                ok=False,
                error="Service Unavailable",
                message="Firebase authentication is not properly configured on this server.",
                status_code=503,
            )


def verify_firebase_google_id_token(
    raw_token: object,
    app: Flask | None = None,
) -> FirebaseVerificationResult:
    """Verify a Firebase ID token and enforce Google-only provider + verified email.

    Never logs raw tokens, credentials, or underlying exception messages.
    """
    target_app = _resolve_app(app)

    if not isinstance(raw_token, str) or not raw_token.strip():
        return FirebaseVerificationResult(
            ok=False,
            error="Bad Request",
            message="Firebase ID token is required.",
            status_code=400,
        )

    fb_app, init_err = _get_or_init_firebase_app(target_app)
    if init_err is not None or fb_app is None:
        return init_err or FirebaseVerificationResult(
            ok=False,
            error="Service Unavailable",
            message="Firebase authentication is not configured on this server.",
            status_code=503,
        )

    token = raw_token.strip()
    try:
        decoded = firebase_auth.verify_id_token(
            token, app=fb_app, check_revoked=True
        )
    except firebase_auth.ExpiredIdTokenError as exc:
        target_app.logger.warning(
            "Firebase ID token verification failed (%s).", type(exc).__name__
        )
        return FirebaseVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Invalid or expired Firebase ID token.",
            status_code=401,
        )
    except firebase_auth.RevokedIdTokenError as exc:
        target_app.logger.warning(
            "Firebase ID token verification failed (%s).", type(exc).__name__
        )
        return FirebaseVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Authentication token has been revoked. Please sign in again.",
            status_code=401,
        )
    except firebase_auth.UserDisabledError as exc:
        target_app.logger.warning(
            "Firebase ID token rejected (%s).", type(exc).__name__
        )
        return FirebaseVerificationResult(
            ok=False,
            error="Forbidden",
            message="Your account is inactive. Please contact support.",
            status_code=403,
        )
    except firebase_auth.CertificateFetchError as exc:
        target_app.logger.error(
            "Firebase token verification transport error (%s).", type(exc).__name__
        )
        return FirebaseVerificationResult(
            ok=False,
            error="Service Unavailable",
            message="Unable to verify Firebase token at this time.",
            status_code=503,
        )
    except (firebase_auth.InvalidIdTokenError, ValueError) as exc:
        target_app.logger.warning(
            "Firebase ID token verification failed (%s).", type(exc).__name__
        )
        return FirebaseVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Invalid or expired Firebase ID token.",
            status_code=401,
        )
    except Exception as exc:
        target_app.logger.error(
            "Unexpected Firebase verification failure (%s).", type(exc).__name__
        )
        return FirebaseVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Invalid or expired Firebase ID token.",
            status_code=401,
        )

    if not isinstance(decoded, dict):
        return FirebaseVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Invalid or expired Firebase ID token.",
            status_code=401,
        )

    # Defense-in-depth project audience/issuer check when FIREBASE_PROJECT_ID is configured.
    configured_project_id = str(target_app.config.get("FIREBASE_PROJECT_ID") or "").strip()
    if configured_project_id:
        if decoded.get("aud") != configured_project_id:
            return FirebaseVerificationResult(
                ok=False,
                error="Unauthorized",
                message="Invalid Firebase token audience.",
                status_code=401,
            )
        expected_issuer = f"https://securetoken.google.com/{configured_project_id}"
        if decoded.get("iss") != expected_issuer:
            return FirebaseVerificationResult(
                ok=False,
                error="Unauthorized",
                message="Invalid Firebase token issuer.",
                status_code=401,
            )

    # Enforce Google-only provider (Firebase MUST NOT bypass Flask email/password auth).
    firebase_claims = decoded.get("firebase")
    if not isinstance(firebase_claims, dict):
        return FirebaseVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Invalid Firebase authentication provider claims.",
            status_code=401,
        )

    provider = firebase_claims.get("sign_in_provider")
    if provider != REQUIRED_SIGN_IN_PROVIDER:
        return FirebaseVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Only Google Sign-In is supported through Firebase authentication.",
            status_code=401,
        )

    if decoded.get("email_verified") is not True:
        return FirebaseVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Google account email must be verified.",
            status_code=401,
        )

    raw_uid = decoded.get("uid") or decoded.get("sub")
    if not isinstance(raw_uid, str) or not raw_uid.strip():
        return FirebaseVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Invalid Firebase account identifier.",
            status_code=401,
        )

    raw_email = decoded.get("email")
    if not isinstance(raw_email, str) or not raw_email.strip():
        return FirebaseVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Google account email is missing.",
            status_code=401,
        )

    email = normalize_email(raw_email)
    if not is_valid_email(email):
        return FirebaseVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Google account email is invalid.",
            status_code=401,
        )

    full_name = _derive_display_name(decoded.get("name"), email)
    google_sub = _extract_google_sub(firebase_claims)
    return FirebaseVerificationResult(
        ok=True,
        identity=VerifiedFirebaseGoogleIdentity(
            firebase_uid=raw_uid.strip(),
            email=email,
            full_name=full_name,
            google_sub=google_sub,
        ),
        status_code=200,
    )
