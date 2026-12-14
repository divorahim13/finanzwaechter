"""Staff CSV import preview and idempotent confirmation services (M2-01 / AT02-AT07).

Raw CSV uploads are validated outside database transactions and discarded immediately;
only validated normalized SourceRows are kept for the 30-minute private preview window.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from uuid import UUID

import numpy as np
import pandas as pd
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.idempotency import (
    compute_request_hash,
    lookup_idempotency_record,
    store_idempotency_record,
)
from apps.accounts.models import Account, MembershipRole
from apps.accounts.services import get_user_organization_ids, require_organization_role
from apps.imports.models import (
    DuplicateRowRecord,
    ImportPair,
    ImportPairStatus,
    SourceRow,
    SourceSide,
)
from apps.imports.validator import PairValidationResult, validate_import_pair
from apps.reconciliation.engine import RULE_VERSION_FW1, reconcile_dataframes_fw1
from apps.reconciliation.models import Case, CaseMember, Run, RunStatus
from apps.reconciliation.services import (
    DuplicateApprovalRequiredError,
    ImportValidationFailedError,
)
from apps.reviews.models import Review, ReviewState

PREVIEW_TTL_MINUTES = 30


class PreviewNotFoundError(LookupError):
    """Raised when an import preview does not exist inside the user's organization scope."""


class PreviewExpiredError(ValueError):
    """Raised when a preview passed its 30-minute expiration window (HTTP 410)."""


class PreviewProcessingConflictError(ValueError):
    """Raised when a concurrent confirmation is already processing this preview (HTTP 409)."""


class PreviewVersionConflictError(ValueError):
    """Raised when the supplied preview version does not match current state (HTTP 409)."""


@dataclass(frozen=True)
class PreviewCreationOutcome:
    import_pair: ImportPair
    validation: PairValidationResult


@dataclass(frozen=True)
class ConfirmImportOutcome:
    run: Run
    created: bool
    http_status: int


def create_import_preview(
    *,
    user: Any,
    account: Account,
    period_start: date,
    period_end: date,
    bank_bytes: bytes,
    ledger_bytes: bytes,
    profile: str = "DE-1",
) -> PreviewCreationOutcome:
    """Validate two CSV files and persist a 30-minute private preview for an Analyst."""
    require_organization_role(user, account.organization_id, [MembershipRole.ANALYST])
    if not account.is_active:
        raise PermissionDenied("Target account is not active.")

    # Validate outside any database transaction; raw bytes are never stored.
    validation = validate_import_pair(
        bank_bytes=bank_bytes,
        ledger_bytes=ledger_bytes,
        period_start=period_start,
        period_end=period_end,
    )
    if not validation.is_valid:
        raise ImportValidationFailedError(validation)

    now_utc = timezone.now()
    with transaction.atomic():
        import_pair = ImportPair.objects.create(
            organization_id=account.organization_id,
            account=account,
            owner=user,
            period_start=period_start,
            period_end=period_end,
            profile=profile,
            currency="EUR",
            bank_sha256=validation.bank.sha256,
            ledger_sha256=validation.ledger.sha256,
            bank_input_rows=validation.bank.input_rows,
            ledger_input_rows=validation.ledger.input_rows,
            bank_duplicate_rows=validation.bank.duplicate_rows,
            ledger_duplicate_rows=validation.ledger.duplicate_rows,
            bank_unique_rows=validation.bank.unique_rows,
            ledger_unique_rows=validation.ledger.unique_rows,
            status=ImportPairStatus.PREVIEW,
            version=1,
            expires_at=now_utc + timedelta(minutes=PREVIEW_TTL_MINUTES),
        )

        source_rows: list[SourceRow] = []
        for side_res in (validation.bank, validation.ledger):
            df = side_res.dataframe
            for src_id, ln, b_date, ref, raw_ref, raw_amt, amt_cents, cur in zip(
                df["source_id"].tolist(),
                df["line_number"].tolist(),
                df["booking_date"].tolist(),
                df["reference"].tolist(),
                df["raw_reference"].tolist(),
                df["raw_amount"].tolist(),
                df["amount_cents"].tolist(),
                df["currency"].tolist(),
                strict=True,
            ):
                source_rows.append(
                    SourceRow(
                        import_pair=import_pair,
                        organization_id=account.organization_id,
                        side=side_res.side,
                        source_id=str(src_id),
                        line_number=int(ln),
                        booking_date=b_date,
                        reference=str(ref),
                        raw_reference=str(raw_ref),
                        raw_amount=str(raw_amt),
                        amount_cents=int(amt_cents),
                        currency=str(cur),
                    )
                )
        SourceRow.objects.bulk_create(source_rows, batch_size=2000)

        dup_records = [
            DuplicateRowRecord(
                import_pair=import_pair,
                side=dup.side,
                source_id=dup.source_id,
                line_number=dup.line_number,
                kept_line_number=dup.kept_line_number,
            )
            for dup in (*validation.bank.duplicates, *validation.ledger.duplicates)
        ]
        if dup_records:
            DuplicateRowRecord.objects.bulk_create(dup_records, batch_size=2000)

    return PreviewCreationOutcome(import_pair=import_pair, validation=validation)


def get_scoped_import_preview(*, user: Any, import_pair_id: UUID) -> ImportPair | None:
    """Fetch an ImportPair within user's active organizations, marking expired previews."""
    org_ids = get_user_organization_ids(user)
    if not org_ids:
        return None
    pair = (
        ImportPair.objects.filter(id=import_pair_id, organization_id__in=org_ids)
        .select_related("organization", "account", "owner")
        .first()
    )
    if pair is None:
        return None
    if pair.status == ImportPairStatus.PREVIEW and timezone.now() > pair.expires_at:
        pair.status = ImportPairStatus.EXPIRED
        pair.save(update_fields=["status"])
    return pair


def _build_dataframe_from_row_tuples(
    rows: list[tuple[Any, str, int, str, date, str, str, str, int, str]],
) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(
            {
                "line_number": pd.Series(dtype="int64"),
                "source_id": pd.Series(dtype="string"),
                "booking_date": pd.Series(dtype="object"),
                "reference": pd.Series(dtype="string"),
                "raw_reference": pd.Series(dtype="string"),
                "raw_amount": pd.Series(dtype="string"),
                "amount_cents": pd.Series(dtype="int64"),
                "currency": pd.Series(dtype="string"),
            }
        )
    return pd.DataFrame(
        {
            "line_number": np.array([r[2] for r in rows], dtype=np.int64),
            "source_id": pd.Series([r[3] for r in rows], dtype="string"),
            "booking_date": pd.Series([r[4] for r in rows], dtype="object"),
            "reference": pd.Series([r[5] for r in rows], dtype="string"),
            "raw_reference": pd.Series([r[6] for r in rows], dtype="string"),
            "raw_amount": pd.Series([r[7] for r in rows], dtype="string"),
            "amount_cents": np.array([r[8] for r in rows], dtype=np.int64),
            "currency": pd.Series([r[9] for r in rows], dtype="string"),
        }
    )


def confirm_import_preview(
    *,
    user: Any,
    import_pair_id: UUID,
    expected_version: int,
    approve_duplicates: bool = False,
    idempotency_key: str = "",
) -> ConfirmImportOutcome:
    """Confirm a private preview and publish a Run atomically with idempotency and lock safety."""
    org_ids = get_user_organization_ids(user)
    if not org_ids:
        raise PreviewNotFoundError("Import preview not found.")

    preview_meta = (
        ImportPair.objects.filter(id=import_pair_id, organization_id__in=org_ids)
        .select_related("organization", "account")
        .first()
    )
    if preview_meta is None:
        raise PreviewNotFoundError("Import preview not found.")

    require_organization_role(user, preview_meta.organization_id, [MembershipRole.ANALYST])
    if preview_meta.owner_id != user.id:
        raise PermissionDenied("Only the preview owner may confirm this import.")

    action_name = f"confirm_import:{import_pair_id}"
    req_hash = compute_request_hash(
        {
            "import_pair_id": str(import_pair_id),
            "expected_version": expected_version,
            "approve_duplicates": bool(approve_duplicates),
        }
    )

    # Check idempotency record first (raises IdempotencyConflictError if payload differs).
    existing_idem = lookup_idempotency_record(
        organization=preview_meta.organization,
        actor=user,
        action=action_name,
        idempotency_key=idempotency_key,
        request_hash=req_hash,
    )
    if existing_idem is not None and existing_idem.result_object_id is not None:
        prior_run = Run.objects.filter(
            id=existing_idem.result_object_id,
            organization_id=preview_meta.organization_id,
        ).first()
        if prior_run is not None:
            return ConfirmImportOutcome(run=prior_run, created=False, http_status=200)

    # Short lock transaction to reserve processing state (prevents concurrent double execution).
    with transaction.atomic():
        locked_pair = (
            ImportPair.objects.select_for_update()
            .select_related("organization", "account")
            .get(id=import_pair_id, organization_id=preview_meta.organization_id)
        )

        # Re-check idempotency inside lock in case a sibling thread just committed.
        existing_idem = lookup_idempotency_record(
            organization=locked_pair.organization,
            actor=user,
            action=action_name,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
        )
        if existing_idem is not None and existing_idem.result_object_id is not None:
            prior_run = Run.objects.filter(
                id=existing_idem.result_object_id,
                organization_id=locked_pair.organization_id,
            ).first()
            if prior_run is not None:
                return ConfirmImportOutcome(run=prior_run, created=False, http_status=200)

        if locked_pair.status == ImportPairStatus.PROCESSING:
            raise PreviewProcessingConflictError("Import preview is currently being processed.")

        if locked_pair.status == ImportPairStatus.CONFIRMED:
            existing_run = Run.objects.filter(
                organization_id=locked_pair.organization_id,
                account_id=locked_pair.account_id,
                period_start=locked_pair.period_start,
                period_end=locked_pair.period_end,
                profile=locked_pair.profile,
                bank_sha256=locked_pair.bank_sha256,
                ledger_sha256=locked_pair.ledger_sha256,
                rule_version=RULE_VERSION_FW1,
                status=RunStatus.COMPLETED,
            ).first()
            if existing_run is not None:
                return ConfirmImportOutcome(run=existing_run, created=False, http_status=200)

        if (
            locked_pair.status == ImportPairStatus.EXPIRED
            or timezone.now() > locked_pair.expires_at
        ):
            if locked_pair.status != ImportPairStatus.EXPIRED:
                locked_pair.status = ImportPairStatus.EXPIRED
                locked_pair.save(update_fields=["status"])
            raise PreviewExpiredError("Import preview has expired after 30 minutes.")

        if locked_pair.status != ImportPairStatus.PREVIEW:
            raise PreviewVersionConflictError("Import preview is not confirmable in its state.")

        if locked_pair.version != expected_version:
            raise PreviewVersionConflictError("Import preview version mismatch.")

        has_duplicates = (locked_pair.bank_duplicate_rows + locked_pair.ledger_duplicate_rows) > 0
        if has_duplicates and not approve_duplicates:
            raise DuplicateApprovalRequiredError()

        # If an identical completed Run already exists for the same files & period, reuse it!
        identical_run = Run.objects.filter(
            organization_id=locked_pair.organization_id,
            account_id=locked_pair.account_id,
            period_start=locked_pair.period_start,
            period_end=locked_pair.period_end,
            profile=locked_pair.profile,
            bank_sha256=locked_pair.bank_sha256,
            ledger_sha256=locked_pair.ledger_sha256,
            rule_version=RULE_VERSION_FW1,
            status=RunStatus.COMPLETED,
        ).first()
        if identical_run is not None:
            locked_pair.status = ImportPairStatus.CONFIRMED
            locked_pair.version += 1
            locked_pair.save(update_fields=["status", "version"])
            store_idempotency_record(
                organization=locked_pair.organization,
                actor=user,
                action=action_name,
                idempotency_key=idempotency_key,
                request_hash=req_hash,
                response_status=200,
                result_object_id=identical_run.id,
            )
            return ConfirmImportOutcome(run=identical_run, created=False, http_status=200)

        # Reserve processing state and release DB lock before running Pandas.
        locked_pair.status = ImportPairStatus.PROCESSING
        locked_pair.version += 1
        locked_pair.save(update_fields=["status", "version"])

    # Execute Pandas FW-1 strictly OUTSIDE DB transactions (04).
    started = time.perf_counter()
    try:
        all_source_rows: list[tuple[Any, str, int, str, date, str, str, str, int, str]] = list(
            SourceRow.objects.filter(
                import_pair_id=import_pair_id,
                organization_id=preview_meta.organization_id,
            )
            .order_by("side", "line_number")
            .values_list(
                "id",
                "side",
                "line_number",
                "source_id",
                "booking_date",
                "reference",
                "raw_reference",
                "raw_amount",
                "amount_cents",
                "currency",
            )
        )
        bank_rows = [r for r in all_source_rows if r[1] == SourceSide.BANK]
        ledger_rows = [r for r in all_source_rows if r[1] == SourceSide.LEDGER]

        engine_output = reconcile_dataframes_fw1(
            _build_dataframe_from_row_tuples(bank_rows),
            _build_dataframe_from_row_tuples(ledger_rows),
        )
        duration_ms = max(1, int(round((time.perf_counter() - started) * 1000)))
        now_utc = timezone.now()

        with transaction.atomic():
            pair = ImportPair.objects.select_for_update().get(id=import_pair_id)
            run = Run.objects.create(
                organization=pair.organization,
                account=pair.account,
                import_pair=pair,
                period_start=pair.period_start,
                period_end=pair.period_end,
                profile=pair.profile,
                currency=pair.currency,
                bank_sha256=pair.bank_sha256,
                ledger_sha256=pair.ledger_sha256,
                rule_version=engine_output.rule_version,
                status=RunStatus.COMPLETED,
                is_demo_baseline=False,
                bank_input_rows=pair.bank_input_rows,
                ledger_input_rows=pair.ledger_input_rows,
                bank_duplicate_rows=pair.bank_duplicate_rows,
                ledger_duplicate_rows=pair.ledger_duplicate_rows,
                bank_unique_rows=engine_output.bank_unique_rows,
                ledger_unique_rows=engine_output.ledger_unique_rows,
                total_cases=engine_output.total_cases,
                matched_cases=engine_output.matched_cases,
                exception_cases=engine_output.exception_cases,
                bank_total_cents=engine_output.bank_total_cents,
                ledger_total_cents=engine_output.ledger_total_cents,
                net_delta_cents=engine_output.net_delta_cents,
                abs_delta_sum_cents=engine_output.abs_delta_sum_cents,
                control_passed=engine_output.control_passed,
                processing_duration_ms=duration_ms,
                completed_at=now_utc,
            )

            created_cases = Case.objects.bulk_create(
                [
                    Case(
                        run=run,
                        organization=pair.organization,
                        reference=c.reference,
                        reason=c.reason,
                        is_exception=c.is_exception,
                        has_date_mismatch=c.has_date_mismatch,
                        bank_row_count=c.bank_row_count,
                        ledger_row_count=c.ledger_row_count,
                        bank_total_cents=c.bank_total_cents,
                        ledger_total_cents=c.ledger_total_cents,
                        delta_cents=c.delta_cents,
                        bank_booking_date=c.bank_booking_date,
                        ledger_booking_date=c.ledger_booking_date,
                        currency=c.currency,
                    )
                    for c in engine_output.cases
                ],
                batch_size=2000,
            )

            src_lookup: dict[tuple[str, str], Any] = {
                (row[1], row[3]): row[0] for row in all_source_rows
            }
            case_lookup: dict[str, Case] = {c.reference: c for c in created_cases}
            members_to_create: list[CaseMember] = []
            for c_res in engine_output.cases:
                case_obj = case_lookup[c_res.reference]
                for sid in c_res.bank_source_ids:
                    members_to_create.append(
                        CaseMember(
                            run=run,
                            case=case_obj,
                            source_row_id=src_lookup[(SourceSide.BANK, sid)],
                            organization=pair.organization,
                        )
                    )
                for sid in c_res.ledger_source_ids:
                    members_to_create.append(
                        CaseMember(
                            run=run,
                            case=case_obj,
                            source_row_id=src_lookup[(SourceSide.LEDGER, sid)],
                            organization=pair.organization,
                        )
                    )
            CaseMember.objects.bulk_create(members_to_create, batch_size=2000)

            reviews_to_create = [
                Review(
                    case=case_obj,
                    organization=pair.organization,
                    state=ReviewState.OPEN,
                    version=1,
                )
                for case_obj in created_cases
                if case_obj.is_exception
            ]
            if reviews_to_create:
                Review.objects.bulk_create(reviews_to_create, batch_size=2000)

            pair.status = ImportPairStatus.CONFIRMED
            pair.save(update_fields=["status"])

            store_idempotency_record(
                organization=pair.organization,
                actor=user,
                action=action_name,
                idempotency_key=idempotency_key,
                request_hash=req_hash,
                response_status=201,
                result_object_id=run.id,
            )
            return ConfirmImportOutcome(run=run, created=True, http_status=201)

    except IntegrityError:
        concurrent_run = Run.objects.filter(
            organization_id=preview_meta.organization_id,
            account_id=preview_meta.account_id,
            period_start=preview_meta.period_start,
            period_end=preview_meta.period_end,
            profile=preview_meta.profile,
            bank_sha256=preview_meta.bank_sha256,
            ledger_sha256=preview_meta.ledger_sha256,
            rule_version=RULE_VERSION_FW1,
            status=RunStatus.COMPLETED,
        ).first()
        if concurrent_run is not None:
            ImportPair.objects.filter(id=import_pair_id).update(status=ImportPairStatus.CONFIRMED)
            return ConfirmImportOutcome(run=concurrent_run, created=False, http_status=200)
        ImportPair.objects.filter(id=import_pair_id).update(status=ImportPairStatus.FAILED)
        raise
    except Exception:
        # Mark preview failed cleanly so zero partial runs or cases exist (AT07).
        ImportPair.objects.filter(id=import_pair_id).update(status=ImportPairStatus.FAILED)
        raise
