"""Consistent JSON API response helpers."""

from typing import Any

from flask import jsonify
from flask.wrappers import Response


def success_response(
    message: str,
    data: dict[str, Any] | list[Any] | None = None,
    status_code: int = 200,
) -> tuple[Response, int]:
    """Build a standardized JSON success response."""
    payload: dict[str, Any] = {
        "success": True,
        "message": message,
    }
    if data is not None:
        payload["data"] = data
    return jsonify(payload), status_code


def error_response(
    message: str,
    error: str,
    status_code: int = 400,
) -> tuple[Response, int]:
    """Build a standardized JSON error response without internal details."""
    return (
        jsonify(
            {
                "success": False,
                "error": error,
                "message": message,
            }
        ),
        status_code,
    )
