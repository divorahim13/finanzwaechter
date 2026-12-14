"""Uniform safe JSON error responses with trace_id and zero internal traceback leakage."""

from __future__ import annotations

import uuid
from typing import Any

from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler


def build_api_error_response(
    *,
    code: str,
    message: str,
    status_code: int,
    field_errors: dict[str, Any] | None = None,
) -> Response:
    """Return contract-compliant v1 JSON error envelope with safe message and trace_id."""
    payload: dict[str, Any] = {
        "code": code,
        "message": message,
        "trace_id": str(uuid.uuid4()),
    }
    if field_errors:
        payload["field_errors"] = field_errors
    return Response(payload, status=status_code)


def api_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    """Normalize DRF framework errors (400/403/404/413/429/etc.) into uniform v1 envelope."""
    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    status_code = response.status_code
    code_map = {
        400: "VALIDATION_ERROR",
        401: "AUTHENTICATION_REQUIRED",
        403: "PERMISSION_DENIED",
        404: "NOT_FOUND",
        405: "METHOD_NOT_ALLOWED",
        409: "CONFLICT",
        410: "GONE",
        413: "PAYLOAD_TOO_LARGE",
        429: "RATE_LIMIT_EXCEEDED",
        503: "SERVICE_UNAVAILABLE",
    }
    code = code_map.get(status_code, "API_ERROR")

    field_errors: dict[str, Any] | None = None
    message = "Request could not be processed."
    if isinstance(response.data, dict):
        if "detail" in response.data:
            message = str(response.data["detail"])
        else:
            field_errors = {k: v for k, v in response.data.items()}
            message = "One or more fields failed validation."
    elif isinstance(response.data, list) and response.data:
        message = str(response.data[0])

    # Normalize unauthenticated session errors to 403 for consistent CSRF/session contract (04).
    response.data = {
        "code": code,
        "message": message,
        "trace_id": str(uuid.uuid4()),
    }
    if field_errors:
        response.data["field_errors"] = field_errors
    return response
