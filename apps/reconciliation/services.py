"""Transactional persistence service binding DE-1 validation and FW-1 Pandas output to PostgreSQL.

Validation and Pandas calculations always execute OUTSIDE database transactions;
only verified results are written inside a short atomic transaction.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import Account, Organization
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
from apps.reviews.models import Review, ReviewState


class ImportValidationFailedError(ValueError):
    """Raised when an import pair fails DE-1 validation; nothing is published."""

    def __init__(self, validation: PairValidationResult) -> None:
        super().__init__("Import pair validation failed.")
        self.validation = validation


class DuplicateApprovalRequiredError(ValueError):
    """Raised when exact duplicates exist and explicit approval was not provided."""

    def __init__(self, validation: PairValidationResult | None = None) -> None:
        super().__init__("Duplicate rows require explicit approval before confirmation.")
        self.validation = validation


@dataclass(frozen=True)
class PersistRunOutcome:
    run: Run
    created: bool
    validation: PairValidationResult


def execute_and_persist_reconciliation(
    *,
    organization: Organization,
    account: Account,
    period_start: date,
    period_end: date,
    bank_bytes: bytes,
    ledger_bytes: bytes,
    owner: Any = None,
    approve_duplicates: bool = False,
    is_demo_baseline: bool = False,
    profile: str = "DE-1",
) -> PersistRunOutcome:
    """Validate two CSVs, reconcile via Pandas FW-1, and persist atomically to PostgreSQL.

    If an identical completed Run already exists for (organization, account, period,
    profile, bank_sha256, ledger_sha256, rule_version), returns it idempotently.
    """
    if account.organization_id != organization.id:
        raise ValueError("Account does not belong to the specified organization.")

    started = time.perf_counter()

    # 1. Validate & compute strictly OUTSIDE database transactions (04).
    validation = validate_import_pair(
        bank_bytes=bank_bytes,
        ledger_bytes=ledger_bytes,
        period_start=period_start,
        period_end=period_end,
    )
    if not validation.is_valid:
        raise ImportValidationFailedError(validation)

    if validation.has_duplicates and not approve_duplicates:
        raise DuplicateApprovalRequiredError(validation)

    existing_run = Run.objects.filter(
        organization=organization,
        account=account,
        period_start=period_start,
        period_end=period_end,
        profile=profile,
        bank_sha256=validation.bank.sha256,
        ledger_sha256=validation.ledger.sha256,
        rule_version=RULE_VERSION_FW1,
        status=RunStatus.COMPLETED,
    ).first()
    if existing_run is not None:
        if is_demo_baseline and not existing_run.is_demo_baseline:
            existing_run.is_demo_baseline = True
            existing_run.save(update_fields=["is_demo_baseline"])
        return PersistRunOutcome(run=existing_run, created=False, validation=validation)

    engine_output = reconcile_dataframes_fw1(
        validation.bank.dataframe,
        validation.ledger.dataframe,
    )
    duration_ms = max(1, int(round((time.perf_counter() - started) * 1000)))
    now_utc = timezone.now()

    # 2. Persist verified results inside a short atomic transaction.
    try:
        with transaction.atomic():
            import_pair = ImportPair.objects.create(
                organization=organization,
                account=account,
                owner=owner,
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
                status=ImportPairStatus.CONFIRMED,
                expires_at=now_utc + timedelta(minutes=30),
            )

            source_rows_to_create: list[SourceRow] = []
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
                    source_rows_to_create.append(
                        SourceRow(
                            import_pair=import_pair,
                            organization=organization,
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
            created_source_rows = SourceRow.objects.bulk_create(
                source_rows_to_create, batch_size=2000
            )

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

            if is_demo_baseline:
                Run.objects.filter(
                    organization=organization,
                    is_demo_baseline=True,
                ).update(is_demo_baseline=False)

            run = Run.objects.create(
                organization=organization,
                account=account,
                import_pair=import_pair,
                period_start=period_start,
                period_end=period_end,
                profile=profile,
                currency="EUR",
                bank_sha256=validation.bank.sha256,
                ledger_sha256=validation.ledger.sha256,
                rule_version=engine_output.rule_version,
                status=RunStatus.COMPLETED,
                is_demo_baseline=is_demo_baseline,
                bank_input_rows=validation.bank.input_rows,
                ledger_input_rows=validation.ledger.input_rows,
                bank_duplicate_rows=validation.bank.duplicate_rows,
                ledger_duplicate_rows=validation.ledger.ledger_duplicate_rows
                if hasattr(validation.ledger, "ledger_duplicate_rows")
                else validation.ledger.duplicate_rows,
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

            cases_to_create = [
                Case(
                    run=run,
                    organization=organization,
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
            ]
            created_cases = Case.objects.bulk_create(cases_to_create, batch_size=2000)

            src_lookup: dict[tuple[str, str], SourceRow] = {
                (sr.side, sr.source_id): sr for sr in created_source_rows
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
                            source_row=src_lookup[(SourceSide.BANK, sid)],
                            organization=organization,
                        )
                    )
                for sid in c_res.ledger_source_ids:
                    members_to_create.append(
                        CaseMember(
                            run=run,
                            case=case_obj,
                            source_row=src_lookup[(SourceSide.LEDGER, sid)],
                            organization=organization,
                        )
                    )
            CaseMember.objects.bulk_create(members_to_create, batch_size=2000)

            reviews_to_create = [
                Review(
                    case=case_obj,
                    organization=organization,
                    state=ReviewState.OPEN,
                    version=1,
                )
                for case_obj in created_cases
                if case_obj.is_exception
            ]
            if reviews_to_create:
                Review.objects.bulk_create(reviews_to_create, batch_size=2000)

            expected_members = engine_output.bank_unique_rows + engine_output.ledger_unique_rows
            if len(members_to_create) != expected_members:
                raise RuntimeError("Persisted case member count violates FW-1 invariant.")

            return PersistRunOutcome(run=run, created=True, validation=validation)

    except IntegrityError:
        # Handle concurrent identical run creation gracefully (AT07).
        concurrent_run = Run.objects.filter(
            organization=organization,
            account=account,
            period_start=period_start,
            period_end=period_end,
            profile=profile,
            bank_sha256=validation.bank.sha256,
            ledger_sha256=validation.ledger.sha256,
            rule_version=RULE_VERSION_FW1,
            status=RunStatus.COMPLETED,
        ).first()
        if concurrent_run is not None:
            return PersistRunOutcome(run=concurrent_run, created=False, validation=validation)
        raise


def get_synthetic_data_paths() -> tuple[Any, Any]:
    """Return canonical paths to synthetic reference CSVs inside the project."""
    base = settings.BASE_DIR / "data" / "synthetic"
    return base / "Bank-DE.csv", base / "Hauptbuch-DE.csv"
