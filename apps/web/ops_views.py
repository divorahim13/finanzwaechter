"""Operational liveness (/healthz/) and database readiness (/readyz/) endpoints (07)."""

from __future__ import annotations

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import HttpRequest, JsonResponse
from django.views.decorators.http import require_GET

from apps.demo.services import get_demo_baseline_run


@require_GET
def healthz_view(request: HttpRequest) -> JsonResponse:
    """Process liveness probe; intentionally avoids database queries."""
    return JsonResponse(
        {
            "status": "ok",
            "service": "finanzwaechter",
            "version": getattr(settings, "FW_APP_VERSION", "0.1.0"),
        },
        status=200,
    )


@require_GET
def readyz_view(request: HttpRequest) -> JsonResponse:
    """Readiness probe verifying PostgreSQL connectivity and synthetic baseline availability."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1;")
            cursor.fetchone()
        baseline = get_demo_baseline_run()
    except DatabaseError:
        return JsonResponse(
            {
                "status": "unavailable",
                "database": "error",
            },
            status=503,
        )

    if baseline is None:
        return JsonResponse(
            {
                "status": "degraded",
                "database": "ok",
                "demo_baseline": "missing",
            },
            status=503,
        )

    return JsonResponse(
        {
            "status": "ready",
            "database": "ok",
            "demo_baseline": str(baseline.id),
            "rule_version": baseline.rule_version,
        },
        status=200,
    )
