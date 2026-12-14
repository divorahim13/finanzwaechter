"""Synthetic demo seed, baseline lookup, and isolated visitor sandbox actions (AT09)."""

from __future__ import annotations

import hashlib
from datetime import date, timedelta
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.http import HttpRequest
from django.utils import timezone

from apps.accounts.models import Account, Organization
from apps.demo.models import DemoAction, DemoSession
from apps.reconciliation.models import Case, Run, RunStatus
from apps.reconciliation.services import PersistRunOutcome, execute_and_persist_reconciliation
from apps.reviews.services import validate_review_note

DEMO_ORG_SLUG = "mainblick-demo"
DEMO_ORG_NAME = "Mainblick Demo"
DEMO_ACCOUNT_CODE = "DEMO-01"
DEMO_ACCOUNT_NAME = "Mainblick Geschaeftskonto (Synthetisch)"
DEMO_PERIOD_START = date(2026, 12, 7)
DEMO_PERIOD_END = date(2026, 12, 11)

DEMO_SESSION_TTL_MINUTES = 30
DEMO_MAX_ACTIONS_PER_SESSION = 30


class DemoActionLimitError(ValueError):
    """Raised when one visitor demo session exceeds the allowed simulated action quota."""


class DemoCaseNotFoundError(LookupError):
    """Raised when a demo action targets a non-demo or non-exception case."""


def _hash_session_key(session_key: str) -> str:
    return hashlib.sha256(f"fw-demo:{session_key}".encode()).hexdigest()


def ensure_demo_baseline_run() -> PersistRunOutcome:
    """Seed Mainblick Demo / DEMO-01 and compute the reference run via the real FW-1 engine."""
    org, _ = Organization.objects.get_or_create(
        slug=DEMO_ORG_SLUG,
        defaults={"name": DEMO_ORG_NAME, "is_demo": True},
    )
    if not org.is_demo:
        org.is_demo = True
        org.save(update_fields=["is_demo"])

    account, _ = Account.objects.get_or_create(
        organization=org,
        code=DEMO_ACCOUNT_CODE,
        defaults={
            "name": DEMO_ACCOUNT_NAME,
            "currency": "EUR",
            "is_active": True,
        },
    )

    synthetic_dir = settings.BASE_DIR / "data" / "synthetic"
    bank_bytes = (synthetic_dir / "Bank-DE.csv").read_bytes()
    ledger_bytes = (synthetic_dir / "Hauptbuch-DE.csv").read_bytes()

    return execute_and_persist_reconciliation(
        organization=org,
        account=account,
        period_start=DEMO_PERIOD_START,
        period_end=DEMO_PERIOD_END,
        bank_bytes=bank_bytes,
        ledger_bytes=ledger_bytes,
        owner=None,
        approve_duplicates=False,
        is_demo_baseline=True,
    )


def get_demo_baseline_run() -> Run | None:
    """Fetch the active published synthetic demo run (never exposes staff runs)."""
    return (
        Run.objects.filter(
            organization__is_demo=True,
            is_demo_baseline=True,
            status=RunStatus.COMPLETED,
        )
        .select_related("organization", "account", "import_pair")
        .first()
    )


def get_active_demo_session(request: HttpRequest) -> DemoSession | None:
    """Look up this visitor's active DemoSession without creating empty rows on GET."""
    session_key = request.session.session_key
    if not session_key:
        return None
    key_hash = _hash_session_key(session_key)
    now = timezone.now()
    demo_sess = DemoSession.objects.filter(session_key_hash=key_hash).first()
    if demo_sess is None:
        return None
    if demo_sess.expires_at <= now:
        demo_sess.delete()
        return None
    return demo_sess


def get_demo_session_actions_by_case(
    request: HttpRequest,
    run: Run,
) -> dict[UUID, list[DemoAction]]:
    """Return this visitor's simulated demo actions keyed by Case ID (strictly session-scoped)."""
    demo_sess = get_active_demo_session(request)
    if demo_sess is None:
        return {}
    actions = (
        DemoAction.objects.filter(demo_session=demo_sess, case__run=run)
        .select_related("case")
        .order_by("created_at")
    )
    grouped: dict[UUID, list[DemoAction]] = {}
    for act in actions:
        grouped.setdefault(act.case_id, []).append(act)
    return grouped


def start_demo_case_review(
    *,
    request: HttpRequest,
    case_id: UUID,
    note: str,
) -> DemoAction:
    """Record a simulated 'Pruefung starten' note inside this visitor's isolated DemoSession."""
    clean_note = validate_review_note(note)

    run = get_demo_baseline_run()
    if run is None:
        raise DemoCaseNotFoundError("Demo baseline run not available.")

    case = Case.objects.filter(
        id=case_id,
        run=run,
        organization_id=run.organization_id,
        organization__is_demo=True,
        is_exception=True,
    ).first()
    if case is None:
        raise DemoCaseNotFoundError("Demo exception case not found.")

    if not request.session.session_key:
        request.session.create()
    session_key = request.session.session_key
    if not session_key:
        raise RuntimeError("Failed to initialize visitor demo session.")

    key_hash = _hash_session_key(session_key)
    now = timezone.now()
    expires = now + timedelta(minutes=DEMO_SESSION_TTL_MINUTES)

    with transaction.atomic():
        demo_sess, created = DemoSession.objects.select_for_update().get_or_create(
            session_key_hash=key_hash,
            defaults={"expires_at": expires},
        )
        if not created and demo_sess.expires_at <= now:
            demo_sess.actions.all().delete()
        demo_sess.expires_at = expires
        demo_sess.save(update_fields=["expires_at", "last_seen_at"])

        if demo_sess.actions.count() >= DEMO_MAX_ACTIONS_PER_SESSION:
            raise DemoActionLimitError("Demo session action limit reached. Please reset the demo.")

        existing = demo_sess.actions.filter(case=case, action="START_REVIEW").first()
        if existing is not None:
            # Update or keep single start simulation cleanly without duplicating rows.
            existing.note = clean_note
            existing.save(update_fields=["note"])
            return existing

        return DemoAction.objects.create(
            demo_session=demo_sess,
            case=case,
            action="START_REVIEW",
            note=clean_note,
        )


def reset_demo_session(request: HttpRequest) -> int:
    """Clear only this visitor's DemoSession actions without affecting any other session."""
    demo_sess = get_active_demo_session(request)
    if demo_sess is None:
        return 0
    deleted_count = demo_sess.actions.count()
    demo_sess.delete()
    return deleted_count
