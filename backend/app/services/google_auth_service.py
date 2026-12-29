"""Google OAuth ID-token verification service using google-auth."""

from dataclasses import dataclass

from flask import current_app
from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token

from app.utils.validators import is_valid_email, normalize_email

VALID_GOOGLE_ISSUERS = frozenset({"accounts.google.com", "https://accounts.google.com"})


@dataclass(frozen=True)
class VerifiedGoogleIdentity:
    """Validated identity claims extracted exclusively from a Google ID token."""

    google_sub: str
    email: str
    full_name: str


@dataclass(frozen=True)
class GoogleVerificationResult:
    """Result of attempting to verify a Google ID token."""

    ok: bool
    identity: VerifiedGoogleIdentity | None = None
    error: str | None = None
    message: str = ""
    status_code: int = 401


def _derive_display_name(raw_name: object, email: str) -> str:
    """Sanitize display name from verified token claims with a safe fallback."""
    if isinstance(raw_name, str):
        cleaned = " ".join(raw_name.strip().split())
        if len(cleaned) >= 2:
            return cleaned[:120]
    local_part = email.split("@", 1)[0].strip()
    fallback = " ".join(local_part.replace(".", " ").replace("_", " ").replace("-", " ").split())
    if len(fallback) >= 2:
        return fallback[:120]
    return "Google User"


def verify_google_id_token(raw_token: object) -> GoogleVerificationResult:
    """Verify a Google ID token's signature, expiry, issuer, audience, and email.

    Never logs the raw token or underlying verification exception messages.
    """
    client_id = (current_app.config.get("GOOGLE_CLIENT_ID") or "").strip()
    if not client_id:
        current_app.logger.warning(
            "Google authentication rejected because GOOGLE_CLIENT_ID is not configured."
        )
        return GoogleVerificationResult(
            ok=False,
            error="Service Unavailable",
            message="Google authentication is not configured on this server.",
            status_code=503,
        )

    if not isinstance(raw_token, str) or not raw_token.strip():
        return GoogleVerificationResult(
            ok=False,
            error="Bad Request",
            message="Google ID token is required.",
            status_code=400,
        )

    token = raw_token.strip()

    try:
        id_info = google_id_token.verify_oauth2_token(
            token,
            google_requests.Request(),
            audience=client_id,
        )
    except TransportError as exc:
        current_app.logger.error(
            "Google token verification transport error (%s).", type(exc).__name__
        )
        return GoogleVerificationResult(
            ok=False,
            error="Service Unavailable",
            message="Unable to verify Google token at this time.",
            status_code=503,
        )
    except (ValueError, GoogleAuthError) as exc:
        current_app.logger.warning(
            "Google ID token verification failed (%s).", type(exc).__name__
        )
        return GoogleVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Invalid or expired Google ID token.",
            status_code=401,
        )

    if not isinstance(id_info, dict):
        return GoogleVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Invalid or expired Google ID token.",
            status_code=401,
        )

    # Defense-in-depth checks on issuer, audience, email verification, and subject.
    if id_info.get("iss") not in VALID_GOOGLE_ISSUERS:
        return GoogleVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Invalid Google token issuer.",
            status_code=401,
        )

    if id_info.get("aud") != client_id:
        return GoogleVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Invalid Google token audience.",
            status_code=401,
        )

    if id_info.get("email_verified") is not True:
        return GoogleVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Google account email must be verified.",
            status_code=401,
        )

    google_sub = id_info.get("sub")
    if not isinstance(google_sub, str) or not google_sub.strip():
        return GoogleVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Invalid Google account identifier.",
            status_code=401,
        )

    raw_email = id_info.get("email")
    if not isinstance(raw_email, str) or not raw_email.strip():
        return GoogleVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Google account email is missing.",
            status_code=401,
        )

    email = normalize_email(raw_email)
    if not is_valid_email(email):
        return GoogleVerificationResult(
            ok=False,
            error="Unauthorized",
            message="Google account email is invalid.",
            status_code=401,
        )

    full_name = _derive_display_name(id_info.get("name"), email)
    return GoogleVerificationResult(
        ok=True,
        identity=VerifiedGoogleIdentity(
            google_sub=google_sub.strip(),
            email=email,
            full_name=full_name,
        ),
        status_code=200,
    )
