"""M2-01 tests: staff CSV import, preview TTL, idempotent confirm, concurrency, and RBAC."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.utils import timezone

from apps.accounts.idempotency import IdempotencyConflictError
from apps.accounts.models import Account, Membership, MembershipRole, Organization
from apps.imports.models import ImportPair, ImportPairStatus, SourceRow
from apps.imports.services import (
    PreviewExpiredError,
    PreviewNotFoundError,
    PreviewProcessingConflictError,
    confirm_import_preview,
    create_import_preview,
)
from apps.reconciliation.models import Case, CaseMember, Run
from apps.reconciliation.services import DuplicateApprovalRequiredError
from apps.reviews.models import Review, ReviewState

User = get_user_model()
SYNTHETIC_DIR: Path = settings.BASE_DIR / "data" / "synthetic"


def _setup_two_orgs() -> dict[str, object]:
    org_a = Organization.objects.create(slug="org-alpha", name="Alpha GmbH")
    org_b = Organization.objects.create(slug="org-beta", name="Beta GmbH")
    acc_a = Account.objects.create(organization=org_a, code="ALPHA-01", name="Alpha EUR")
    acc_b = Account.objects.create(organization=org_b, code="BETA-01", name="Beta EUR")

    analyst_a = User.objects.create_user(username="analyst_a", password="pw")
    analyst_a2 = User.objects.create_user(username="analyst_a2", password="pw")
    reviewer_a = User.objects.create_user(username="reviewer_a", password="pw")
    operator_a = User.objects.create_user(username="operator_a", password="pw")
    analyst_b = User.objects.create_user(username="analyst_b", password="pw")

    Membership.objects.create(user=analyst_a, organization=org_a, role=MembershipRole.ANALYST)
    Membership.objects.create(user=analyst_a2, organization=org_a, role=MembershipRole.ANALYST)
    Membership.objects.create(user=reviewer_a, organization=org_a, role=MembershipRole.REVIEWER)
    Membership.objects.create(user=operator_a, organization=org_a, role=MembershipRole.OPERATOR)
    Membership.objects.create(user=analyst_b, organization=org_b, role=MembershipRole.ANALYST)

    return {
        "org_a": org_a,
        "org_b": org_b,
        "acc_a": acc_a,
        "acc_b": acc_b,
        "analyst_a": analyst_a,
        "analyst_a2": analyst_a2,
        "reviewer_a": reviewer_a,
        "operator_a": operator_a,
        "analyst_b": analyst_b,
    }


@pytest.mark.django_db
def test_at02_upload_preview_then_confirm_publishes_complete_run() -> None:
    """AT02: upload creates 7+6 row preview with no Run until confirmed; confirm creates Run."""
    env = _setup_two_orgs()
    analyst_a = env["analyst_a"]
    acc_a: Account = env["acc_a"]  # type: ignore[assignment]
    client = Client()
    client.force_login(analyst_a)  # type: ignore[arg-type]

    bank_upload = SimpleUploadedFile(
        "Bank-DE.csv", (SYNTHETIC_DIR / "Bank-DE.csv").read_bytes(), content_type="text/csv"
    )
    ledger_upload = SimpleUploadedFile(
        "Hauptbuch-DE.csv",
        (SYNTHETIC_DIR / "Hauptbuch-DE.csv").read_bytes(),
        content_type="text/csv",
    )

    resp = client.post(
        "/importe/",
        {
            "account": str(acc_a.id),
            "period_start": "2026-12-07",
            "period_end": "2026-12-11",
            "bank_file": bank_upload,
            "ledger_file": ledger_upload,
            "lang": "de",
        },
    )
    assert resp.status_code == 302
    assert "/preview/" in resp["Location"]

    # Before confirm: preview exists with 7 + 6 rows, ZERO published Runs.
    pair = ImportPair.objects.get()
    assert pair.status == ImportPairStatus.PREVIEW
    assert pair.bank_unique_rows == 7
    assert pair.ledger_unique_rows == 6
    assert Run.objects.count() == 0

    # Preview page renders cleanly
    preview_resp = client.get(resp["Location"])
    assert preview_resp.status_code == 200
    preview_html = preview_resp.content.decode("utf-8")
    assert "7 Eindeutig" in preview_html
    assert "6 Eindeutig" in preview_html

    # Confirm publishes complete Run + 7 Cases + 13 CaseMembers + 5 initial OPEN Reviews
    idem_key = str(uuid.uuid4())
    confirm_resp = client.post(
        f"/importe/{pair.id}/confirm/",
        {
            "version": pair.version,
            "idempotency_key": idem_key,
            "lang": "de",
        },
    )
    assert confirm_resp.status_code == 302
    assert Run.objects.count() == 1
    run = Run.objects.get()
    assert run.rule_version == "FW-1"
    assert run.bank_total_cents == 169_600
    assert run.ledger_total_cents == 170_050
    assert run.net_delta_cents == -450
    assert run.abs_delta_sum_cents == 16_450
    assert Case.objects.filter(run=run).count() == 7
    assert CaseMember.objects.filter(run=run).count() == 13
    assert Review.objects.filter(case__run=run, state=ReviewState.OPEN).count() == 5

    # Repeating confirm with the same idempotency_key returns existing Run cleanly (AT07)
    replay_resp = client.post(
        f"/importe/{pair.id}/confirm/",
        {
            "version": 1,
            "idempotency_key": idem_key,
            "lang": "de",
        },
    )
    assert replay_resp.status_code == 302
    assert str(run.id) in replay_resp["Location"]
    assert Run.objects.count() == 1


@pytest.mark.django_db
def test_at03_fehler_csv_rejected_at_upload_and_pure_dup_requires_explicit_consent() -> None:
    """AT03: Bank-Fehler-DE.csv returns 400 with hints & 0 DB rows; pure dup requires checkbox."""
    env = _setup_two_orgs()
    analyst_a = env["analyst_a"]
    acc_a: Account = env["acc_a"]  # type: ignore[assignment]
    client = Client()
    client.force_login(analyst_a)  # type: ignore[arg-type]

    resp_bad = client.post(
        "/importe/",
        {
            "account": str(acc_a.id),
            "period_start": "2026-12-07",
            "period_end": "2026-12-11",
            "bank_file": SimpleUploadedFile(
                "Bank-Fehler-DE.csv",
                (SYNTHETIC_DIR / "Bank-Fehler-DE.csv").read_bytes(),
                content_type="text/csv",
            ),
            "ledger_file": SimpleUploadedFile(
                "Hauptbuch-DE.csv",
                (SYNTHETIC_DIR / "Hauptbuch-DE.csv").read_bytes(),
                content_type="text/csv",
            ),
        },
    )
    assert resp_bad.status_code == 400
    html_bad = resp_bad.content.decode("utf-8")
    assert "Bitte 80,00 eingeben." in html_bad
    assert "SOURCE_ID_CONFLICT" in html_bad
    assert "FORBIDDEN_REFERENCE" in html_bad
    assert ImportPair.objects.count() == 0
    assert SourceRow.objects.count() == 0
    assert Run.objects.count() == 0

    # Pure duplicate pair succeeds into preview, requires approve_duplicates=True on confirm
    bank_lines = (SYNTHETIC_DIR / "Bank-DE.csv").read_text(encoding="utf-8").splitlines()
    dup_bank = "\n".join([bank_lines[0], bank_lines[1], bank_lines[1], *bank_lines[2:]]).encode(
        "utf-8"
    )
    preview = create_import_preview(
        user=analyst_a,
        account=acc_a,
        period_start=date(2026, 12, 7),
        period_end=date(2026, 12, 11),
        bank_bytes=dup_bank,
        ledger_bytes=(SYNTHETIC_DIR / "Hauptbuch-DE.csv").read_bytes(),
    ).import_pair
    assert preview.bank_duplicate_rows == 1
    assert preview.bank_unique_rows == 7

    with pytest.raises(DuplicateApprovalRequiredError):
        confirm_import_preview(
            user=analyst_a,
            import_pair_id=preview.id,
            expected_version=preview.version,
            approve_duplicates=False,
            idempotency_key=str(uuid.uuid4()),
        )

    confirmed = confirm_import_preview(
        user=analyst_a,
        import_pair_id=preview.id,
        expected_version=preview.version,
        approve_duplicates=True,
        idempotency_key=str(uuid.uuid4()),
    )
    assert confirmed.created is True
    assert confirmed.run.bank_unique_rows == 7
    assert confirmed.run.bank_total_cents == 169_600


@pytest.mark.django_db
def test_at07_expired_processing_conflict_idempotency_mismatch_and_failure_rollback() -> None:
    """AT07 & AT14: 410 expired, 409 processing, 409 key payload mismatch, rollback on error."""
    env = _setup_two_orgs()
    analyst_a = env["analyst_a"]
    acc_a: Account = env["acc_a"]  # type: ignore[assignment]
    bank_bytes = (SYNTHETIC_DIR / "Bank-DE.csv").read_bytes()
    ledger_bytes = (SYNTHETIC_DIR / "Hauptbuch-DE.csv").read_bytes()

    # 1. Expired preview (>30 minutes) -> PreviewExpiredError (HTTP 410)
    expired_pair = create_import_preview(
        user=analyst_a,
        account=acc_a,
        period_start=date(2026, 12, 7),
        period_end=date(2026, 12, 11),
        bank_bytes=bank_bytes,
        ledger_bytes=ledger_bytes,
    ).import_pair
    ImportPair.objects.filter(id=expired_pair.id).update(
        expires_at=timezone.now() - timedelta(minutes=1)
    )
    with pytest.raises(PreviewExpiredError):
        confirm_import_preview(
            user=analyst_a,
            import_pair_id=expired_pair.id,
            expected_version=1,
            idempotency_key=str(uuid.uuid4()),
        )

    # 2. Concurrent processing preview -> PreviewProcessingConflictError (HTTP 409)
    proc_pair = create_import_preview(
        user=analyst_a,
        account=acc_a,
        period_start=date(2026, 12, 7),
        period_end=date(2026, 12, 11),
        bank_bytes=bank_bytes,
        ledger_bytes=ledger_bytes,
    ).import_pair
    ImportPair.objects.filter(id=proc_pair.id).update(status=ImportPairStatus.PROCESSING)
    with pytest.raises(PreviewProcessingConflictError):
        confirm_import_preview(
            user=analyst_a,
            import_pair_id=proc_pair.id,
            expected_version=1,
            idempotency_key=str(uuid.uuid4()),
        )

    # 3. Simulated failure during persistence leaves zero partial Run/Case rows & marks FAILED
    fail_pair = create_import_preview(
        user=analyst_a,
        account=acc_a,
        period_start=date(2026, 12, 7),
        period_end=date(2026, 12, 11),
        bank_bytes=bank_bytes,
        ledger_bytes=ledger_bytes,
    ).import_pair
    with (
        patch("apps.imports.services.CaseMember.objects.bulk_create", side_effect=RuntimeError),
        pytest.raises(RuntimeError),
    ):
        confirm_import_preview(
            user=analyst_a,
            import_pair_id=fail_pair.id,
            expected_version=1,
            idempotency_key=str(uuid.uuid4()),
        )
    fail_pair.refresh_from_db()
    assert fail_pair.status == ImportPairStatus.FAILED
    assert Run.objects.count() == 0
    assert Case.objects.count() == 0

    # 4. Idempotency key reused with DIFFERENT payload -> IdempotencyConflictError (409)
    ok_pair = create_import_preview(
        user=analyst_a,
        account=acc_a,
        period_start=date(2026, 12, 7),
        period_end=date(2026, 12, 11),
        bank_bytes=bank_bytes,
        ledger_bytes=ledger_bytes,
    ).import_pair
    key = str(uuid.uuid4())
    confirm_import_preview(
        user=analyst_a,
        import_pair_id=ok_pair.id,
        expected_version=1,
        approve_duplicates=False,
        idempotency_key=key,
    )
    with pytest.raises(IdempotencyConflictError):
        confirm_import_preview(
            user=analyst_a,
            import_pair_id=ok_pair.id,
            expected_version=1,
            approve_duplicates=True,
            idempotency_key=key,
        )


@pytest.mark.django_db
def test_at09_import_role_owner_and_cross_org_boundaries() -> None:
    """AT09 & AT14: demo, reviewer, operator, non-owner analyst, and cross-org users blocked."""
    env = _setup_two_orgs()
    analyst_a = env["analyst_a"]
    analyst_a2 = env["analyst_a2"]
    reviewer_a = env["reviewer_a"]
    operator_a = env["operator_a"]
    analyst_b = env["analyst_b"]
    acc_a: Account = env["acc_a"]  # type: ignore[assignment]

    # Anonymous visitor cannot POST upload (403)
    anon_client = Client()
    assert anon_client.get("/importe/?demo=1").status_code == 200
    assert anon_client.post("/importe/", {}).status_code == 403

    # Reviewer and Operator cannot POST upload (403)
    for role_user in (reviewer_a, operator_a):
        c = Client()
        c.force_login(role_user)  # type: ignore[arg-type]
        assert c.post("/importe/", {}).status_code == 403

    # Create preview owned by analyst_a
    pair = create_import_preview(
        user=analyst_a,
        account=acc_a,
        period_start=date(2026, 12, 7),
        period_end=date(2026, 12, 11),
        bank_bytes=(SYNTHETIC_DIR / "Bank-DE.csv").read_bytes(),
        ledger_bytes=(SYNTHETIC_DIR / "Hauptbuch-DE.csv").read_bytes(),
    ).import_pair

    # Different Analyst in SAME org cannot confirm another owner's preview (403)
    with pytest.raises(PermissionDenied):
        confirm_import_preview(
            user=analyst_a2,
            import_pair_id=pair.id,
            expected_version=1,
            idempotency_key=str(uuid.uuid4()),
        )

    # Analyst in Org B gets 404 (not found, no cross-org leak!) on Org A's preview UUID
    with pytest.raises(PreviewNotFoundError):
        confirm_import_preview(
            user=analyst_b,
            import_pair_id=pair.id,
            expected_version=1,
            idempotency_key=str(uuid.uuid4()),
        )

    client_b = Client()
    client_b.force_login(analyst_b)  # type: ignore[arg-type]
    assert client_b.get(f"/importe/{pair.id}/preview/").status_code == 404
