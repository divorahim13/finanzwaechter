"""Synthetic demo seed and isolated visitor demo run lookup."""

from __future__ import annotations

from datetime import date

from django.conf import settings

from apps.accounts.models import Account, Organization
from apps.reconciliation.models import Run, RunStatus
from apps.reconciliation.services import PersistRunOutcome, execute_and_persist_reconciliation

DEMO_ORG_SLUG = "mainblick-demo"
DEMO_ORG_NAME = "Mainblick Demo"
DEMO_ACCOUNT_CODE = "DEMO-01"
DEMO_ACCOUNT_NAME = "Mainblick Geschaeftskonto (Synthetisch)"
DEMO_PERIOD_START = date(2026, 12, 7)
DEMO_PERIOD_END = date(2026, 12, 11)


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
