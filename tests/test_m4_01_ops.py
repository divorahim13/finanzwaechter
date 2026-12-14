"""M4-01 operational tests: healthz, readyz (200/503), retention cleanup, and 429 recovery."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.db import DatabaseError
from django.test import Client
from django.utils import timezone
from rest_framework.throttling import AnonRateThrottle

from apps.accounts.models import (
    Account,
    IdempotencyRecord,
    Membership,
    MembershipRole,
    Organization,
)
from apps.demo.models import DemoSession
from apps.demo.services import ensure_demo_baseline_run
from apps.imports.models import ImportPair
from apps.imports.services import create_import_preview
from apps.reconciliation.models import Run

User = get_user_model()
SYNTHETIC_DIR: Path = settings.BASE_DIR / "data" / "synthetic"


@pytest.mark.django_db
def test_healthz_and_readyz_separate_liveness_from_database_readiness() -> None:
    """07: /healthz/ checks process only; /readyz/ verifies PostgreSQL and baseline (503)."""
    client = Client()

    # Without seeded baseline, /healthz/ is still 200 while /readyz/ reports 503 degraded
    assert client.get("/healthz/").status_code == 200
    assert client.get("/readyz/").status_code == 503

    # Once seeded, /readyz/ returns 200 with baseline Run ID
    baseline = ensure_demo_baseline_run().run
    ready = client.get("/readyz/")
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"
    assert ready.json()["demo_baseline"] == str(baseline.id)

    # Simulated database failure returns 503 on /readyz/ while /healthz/ remains 200
    with patch("apps.web.ops_views.connection.cursor", side_effect=DatabaseError("db down")):
        assert client.get("/readyz/").status_code == 503
        assert client.get("/healthz/").status_code == 200


@pytest.mark.django_db
def test_cleanup_expired_removes_only_expired_records_and_preserves_active_baseline() -> None:
    """07 retention: removes expired previews/demo sessions/idempotency; keeps active baseline."""
    baseline = ensure_demo_baseline_run().run
    now = timezone.now()

    # Expired & active DemoSession
    DemoSession.objects.create(
        session_key_hash="expired_hash_01",
        expires_at=now - timedelta(minutes=5),
    )
    active_sess = DemoSession.objects.create(
        session_key_hash="active_hash_01",
        expires_at=now + timedelta(minutes=25),
    )

    # Expired & active IdempotencyRecord + expired unconfirmed preview
    org = Organization.objects.create(slug="ops-org", name="Ops Org")
    acc = Account.objects.create(organization=org, code="OPS-01", name="Ops EUR")
    user = User.objects.create_user(username="ops_analyst", password="pw")
    Membership.objects.create(user=user, organization=org, role=MembershipRole.ANALYST)

    IdempotencyRecord.objects.create(
        organization=org,
        actor=user,
        action="test_expired",
        idempotency_key=str(uuid.uuid4()),
        request_hash="abc",
        response_status=201,
        expires_at=now - timedelta(hours=1),
    )
    active_idem = IdempotencyRecord.objects.create(
        organization=org,
        actor=user,
        action="test_active",
        idempotency_key=str(uuid.uuid4()),
        request_hash="def",
        response_status=201,
        expires_at=now + timedelta(hours=12),
    )

    expired_preview = create_import_preview(
        user=user,
        account=acc,
        period_start=date(2026, 12, 7),
        period_end=date(2026, 12, 11),
        bank_bytes=(SYNTHETIC_DIR / "Bank-DE.csv").read_bytes(),
        ledger_bytes=(SYNTHETIC_DIR / "Hauptbuch-DE.csv").read_bytes(),
    ).import_pair
    ImportPair.objects.filter(id=expired_preview.id).update(expires_at=now - timedelta(minutes=5))

    out = StringIO()
    call_command("cleanup_expired", stdout=out)

    # Expired records removed; active records and baseline Run remain intact!
    assert DemoSession.objects.count() == 1
    assert DemoSession.objects.filter(id=active_sess.id).exists()
    assert IdempotencyRecord.objects.count() == 1
    assert IdempotencyRecord.objects.filter(id=active_idem.id).exists()
    assert not ImportPair.objects.filter(id=expired_preview.id).exists()
    assert Run.objects.filter(id=baseline.id).exists()


@pytest.mark.django_db
def test_at19_drf_rate_limit_enforces_429_and_recovers_after_window() -> None:
    """AT19 & F06: exceeding throttle limit returns uniform 429 envelope and recovers cleanly."""
    baseline = ensure_demo_baseline_run().run
    cache.clear()
    client = Client()

    with patch.dict(AnonRateThrottle.THROTTLE_RATES, {"anon": "3/minute"}):
        for _ in range(3):
            assert client.get(f"/api/v1/runs/{baseline.id}/").status_code == 200
        throttled = client.get(f"/api/v1/runs/{baseline.id}/")
        assert throttled.status_code == 429
        assert throttled.json()["code"] == "RATE_LIMIT_EXCEEDED"
        assert "trace_id" in throttled.json()
        assert "Retry-After" in throttled.headers

        # Clearing throttle window simulates window reset -> service recovers immediately to 200.
        cache.clear()
        assert client.get(f"/api/v1/runs/{baseline.id}/").status_code == 200
