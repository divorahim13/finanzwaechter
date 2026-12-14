"""M1-02 tests: DE-1 CSV validation, FW-1 Pandas reconciliation, controls, and persistence."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from django.conf import settings

from apps.accounts.models import Account, Organization
from apps.demo.services import (
    DEMO_PERIOD_END,
    DEMO_PERIOD_START,
    ensure_demo_baseline_run,
)
from apps.imports.models import DuplicateRowRecord, ImportPair, SourceRow, SourceSide
from apps.imports.validator import (
    MAX_DATA_ROWS,
    MAX_FILE_BYTES,
    parse_german_amount_to_cents,
    validate_import_pair,
    validate_side_csv,
)
from apps.reconciliation.engine import ReconciliationControlError, reconcile_dataframes_fw1
from apps.reconciliation.models import Case, CaseMember, CaseReason, Run
from apps.reconciliation.services import (
    DuplicateApprovalRequiredError,
    ImportValidationFailedError,
    execute_and_persist_reconciliation,
)

SYNTHETIC_DIR: Path = settings.BASE_DIR / "data" / "synthetic"


def _make_org_and_account(slug: str = "test-org") -> tuple[Organization, Account]:
    org = Organization.objects.create(slug=slug, name="Test Org GmbH")
    account = Account.objects.create(organization=org, code="DEMO-01", name="Test EUR")
    return org, account


def test_parse_german_amount_to_cents_strict_without_floats() -> None:
    assert parse_german_amount_to_cents("1.250,50 €") == 125_050
    assert parse_german_amount_to_cents("1.250,50") == 125_050
    assert parse_german_amount_to_cents("-120,00") == -12_000
    assert parse_german_amount_to_cents("0,00") == 0
    assert parse_german_amount_to_cents("99.999.999,99") == 9_999_999_999
    assert parse_german_amount_to_cents("-99.999.999,99 €") == -9_999_999_999

    # Reject mixed formats, rounding, dot decimals, malformed thousands, overflow.
    for invalid in (
        "80.00",
        "1,250.50",
        "12.34,56",
        "1.250,5",
        "1.250,505",
        "100.000.000,00",
        "1.250,50€",
        "",
        "abc",
    ):
        assert parse_german_amount_to_cents(invalid) is None


@pytest.mark.django_db
def test_reference_synthetic_dataset_produces_exact_fw1_results_and_controls() -> None:
    """AT05 & AT06 baseline check against Bank-DE.csv and Hauptbuch-DE.csv."""
    outcome = ensure_demo_baseline_run()
    run = outcome.run

    assert outcome.created is True
    assert run.control_passed is True
    assert run.rule_version == "FW-1"
    assert run.bank_input_rows == 7
    assert run.ledger_input_rows == 6
    assert run.bank_duplicate_rows == 0
    assert run.ledger_duplicate_rows == 0
    assert run.bank_unique_rows == 7
    assert run.ledger_unique_rows == 6
    assert run.total_cases == 7
    assert run.matched_cases == 2
    assert run.exception_cases == 5
    assert run.bank_total_cents == 169_600
    assert run.ledger_total_cents == 170_050
    assert run.net_delta_cents == -450
    assert run.abs_delta_sum_cents == 16_450
    assert run.processing_duration_ms >= 1
    assert CaseMember.objects.filter(run=run).count() == 13

    cases_by_ref = {c.reference: c for c in Case.objects.filter(run=run)}
    assert set(cases_by_ref.keys()) == {f"FFM-100{i}" for i in range(1, 8)}

    assert cases_by_ref["FFM-1001"].reason == CaseReason.MATCHED
    assert cases_by_ref["FFM-1001"].delta_cents == 0

    assert cases_by_ref["FFM-1002"].reason == CaseReason.MATCHED
    assert cases_by_ref["FFM-1002"].delta_cents == 0

    c1003 = cases_by_ref["FFM-1003"]
    assert c1003.reason == CaseReason.AMOUNT_MISMATCH
    assert c1003.bank_total_cents == 24_550
    assert c1003.ledger_total_cents == 25_000
    assert c1003.delta_cents == -450
    assert c1003.has_date_mismatch is False

    c1004 = cases_by_ref["FFM-1004"]
    assert c1004.reason == CaseReason.BANK_ONLY
    assert c1004.bank_total_cents == 8_000
    assert c1004.ledger_total_cents is None
    assert c1004.delta_cents == 8_000

    c1005 = cases_by_ref["FFM-1005"]
    assert c1005.reason == CaseReason.LEDGER_ONLY
    assert c1005.bank_total_cents is None
    assert c1005.ledger_total_cents == 8_000
    assert c1005.delta_cents == -8_000

    # FFM-1006: two bank rows (-3500 each) + one ledger row (-7000) -> AMBIGUOUS, no double count!
    c1006 = cases_by_ref["FFM-1006"]
    assert c1006.reason == CaseReason.AMBIGUOUS
    assert c1006.bank_row_count == 2
    assert c1006.ledger_row_count == 1
    assert c1006.bank_total_cents == -7_000
    assert c1006.ledger_total_cents == -7_000
    assert c1006.delta_cents == 0
    m1006_ids = sorted(
        CaseMember.objects.filter(case=c1006).values_list("source_row__source_id", flat=True)
    )
    assert m1006_ids == ["B-005", "B-006", "H-005"]

    c1007 = cases_by_ref["FFM-1007"]
    assert c1007.reason == CaseReason.DATE_MISMATCH
    assert c1007.bank_total_cents == 31_000
    assert c1007.ledger_total_cents == 31_000
    assert c1007.delta_cents == 0
    assert c1007.has_date_mismatch is True
    assert c1007.bank_booking_date == date(2026, 12, 11)
    assert c1007.ledger_booking_date == date(2026, 12, 7)


@pytest.mark.django_db
def test_reconciliation_is_invariant_to_input_row_order() -> None:
    """AT05: reversing input rows produces identical totals, deltas, and classifications."""
    org, account = _make_org_and_account("order-test")
    bank_lines = (SYNTHETIC_DIR / "Bank-DE.csv").read_text(encoding="utf-8").splitlines()
    ledger_lines = (SYNTHETIC_DIR / "Hauptbuch-DE.csv").read_text(encoding="utf-8").splitlines()

    reversed_bank = "\n".join([bank_lines[0], *reversed(bank_lines[1:])]).encode("utf-8")
    reversed_ledger = "\n".join([ledger_lines[0], *reversed(ledger_lines[1:])]).encode("utf-8")

    outcome = execute_and_persist_reconciliation(
        organization=org,
        account=account,
        period_start=DEMO_PERIOD_START,
        period_end=DEMO_PERIOD_END,
        bank_bytes=reversed_bank,
        ledger_bytes=reversed_ledger,
    )
    run = outcome.run
    assert run.bank_total_cents == 169_600
    assert run.ledger_total_cents == 170_050
    assert run.net_delta_cents == -450
    assert run.abs_delta_sum_cents == 16_450
    assert run.matched_cases == 2
    assert run.exception_cases == 5
    assert CaseMember.objects.filter(run=run).count() == 13


@pytest.mark.django_db
def test_one_cent_and_date_mismatch_prioritizes_amount_with_date_flag() -> None:
    """AT06: 1-cent difference + different date -> AMOUNT_MISMATCH with has_date_mismatch=True."""
    org, account = _make_org_and_account("at06-test")
    bank_csv = (
        b"source_id;booking_date;reference;amount;currency\n"
        b"B-001;11.12.2026;REF-BOTH;100,01;EUR\n"
        b"B-002;11.12.2026;REF-AMBIG-BANKONLY;10,00;EUR\n"
        b"B-003;11.12.2026;REF-AMBIG-BANKONLY;10,00;EUR\n"
    )
    ledger_csv = (
        b"source_id;booking_date;reference;amount;currency\nH-001;09.12.2026;REF-BOTH;100,00;EUR\n"
    )

    outcome = execute_and_persist_reconciliation(
        organization=org,
        account=account,
        period_start=DEMO_PERIOD_START,
        period_end=DEMO_PERIOD_END,
        bank_bytes=bank_csv,
        ledger_bytes=ledger_csv,
    )
    cases = {c.reference: c for c in Case.objects.filter(run=outcome.run)}
    assert cases["REF-BOTH"].reason == CaseReason.AMOUNT_MISMATCH
    assert cases["REF-BOTH"].delta_cents == 1
    assert cases["REF-BOTH"].has_date_mismatch is True
    # Two rows on one side with missing other side still classifies as AMBIGUOUS (rule 1).
    assert cases["REF-AMBIG-BANKONLY"].reason == CaseReason.AMBIGUOUS
    assert cases["REF-AMBIG-BANKONLY"].ledger_total_cents is None
    assert cases["REF-AMBIG-BANKONLY"].delta_cents == 2_000


@pytest.mark.django_db
def test_bank_fehler_csv_is_fully_rejected_and_distinguishes_all_errors() -> None:
    """AT03: Bank-Fehler-DE.csv detects pure duplicate line 3 + all 7 errors on lines 4-10."""
    org, account = _make_org_and_account("fehler-test")
    bank_bad = (SYNTHETIC_DIR / "Bank-Fehler-DE.csv").read_bytes()
    ledger_ok = (SYNTHETIC_DIR / "Hauptbuch-DE.csv").read_bytes()

    with pytest.raises(ImportValidationFailedError) as exc_info:
        execute_and_persist_reconciliation(
            organization=org,
            account=account,
            period_start=DEMO_PERIOD_START,
            period_end=DEMO_PERIOD_END,
            bank_bytes=bank_bad,
            ledger_bytes=ledger_ok,
        )

    validation = exc_info.value.validation
    assert validation.is_valid is False
    # Line 3 is a pure duplicate of line 2.
    assert len(validation.bank.duplicates) == 1
    assert validation.bank.duplicates[0].line_number == 3
    assert validation.bank.duplicates[0].kept_line_number == 2

    errors_by_line = {e.line_number: e for e in validation.bank.errors}
    assert errors_by_line[4].code == "SOURCE_ID_CONFLICT"
    assert errors_by_line[5].code == "MISSING_REFERENCE"
    assert errors_by_line[6].code == "INVALID_DATE"
    assert errors_by_line[7].code == "INVALID_AMOUNT"
    assert "Bitte 80,00 eingeben." in errors_by_line[7].message_de
    assert errors_by_line[8].code == "INVALID_CURRENCY"
    assert errors_by_line[9].code == "DATE_OUT_OF_PERIOD"
    assert errors_by_line[10].code == "FORBIDDEN_REFERENCE"

    # Whole pair blocked: nothing written to PostgreSQL.
    assert ImportPair.objects.filter(organization=org).count() == 0
    assert SourceRow.objects.filter(organization=org).count() == 0
    assert Run.objects.filter(organization=org).count() == 0


@pytest.mark.django_db
def test_pure_duplicate_requires_approval_and_counts_once() -> None:
    """AT03: repeating line 2 identically requires explicit approval and counts once."""
    org, account = _make_org_and_account("dup-test")
    bank_lines = (SYNTHETIC_DIR / "Bank-DE.csv").read_text(encoding="utf-8").splitlines()
    # Insert exact duplicate of line 2 right after line 2.
    bank_with_dup = "\n".join([bank_lines[0], bank_lines[1], bank_lines[1], *bank_lines[2:]])
    ledger_bytes = (SYNTHETIC_DIR / "Hauptbuch-DE.csv").read_bytes()

    with pytest.raises(DuplicateApprovalRequiredError) as exc_info:
        execute_and_persist_reconciliation(
            organization=org,
            account=account,
            period_start=DEMO_PERIOD_START,
            period_end=DEMO_PERIOD_END,
            bank_bytes=bank_with_dup.encode("utf-8"),
            ledger_bytes=ledger_bytes,
            approve_duplicates=False,
        )
    assert exc_info.value.validation.bank.duplicate_rows == 1
    assert Run.objects.filter(organization=org).count() == 0

    outcome = execute_and_persist_reconciliation(
        organization=org,
        account=account,
        period_start=DEMO_PERIOD_START,
        period_end=DEMO_PERIOD_END,
        bank_bytes=bank_with_dup.encode("utf-8"),
        ledger_bytes=ledger_bytes,
        approve_duplicates=True,
    )
    run = outcome.run
    assert run.bank_input_rows == 8
    assert run.bank_duplicate_rows == 1
    assert run.bank_unique_rows == 7
    assert run.bank_total_cents == 169_600
    assert DuplicateRowRecord.objects.filter(import_pair=run.import_pair).count() == 1


@pytest.mark.django_db
def test_m1_acceptance_card_modified_b003_creates_isolated_run() -> None:
    """M1 acceptance card: changing B-003 to 250,00 yields 3 matched, 4 exceptions, 0c net, €160.

    The original baseline run must remain completely untouched.
    """
    baseline = ensure_demo_baseline_run().run
    bank_text = (SYNTHETIC_DIR / "Bank-DE.csv").read_text(encoding="utf-8")
    modified_bank = bank_text.replace(
        "B-003;11.12.2026;FFM-1003;245,50;EUR", "B-003;11.12.2026;FFM-1003;250,00;EUR"
    )
    ledger_bytes = (SYNTHETIC_DIR / "Hauptbuch-DE.csv").read_bytes()

    modified_outcome = execute_and_persist_reconciliation(
        organization=baseline.organization,
        account=baseline.account,
        period_start=DEMO_PERIOD_START,
        period_end=DEMO_PERIOD_END,
        bank_bytes=modified_bank.encode("utf-8"),
        ledger_bytes=ledger_bytes,
        is_demo_baseline=False,
    )
    mod_run = modified_outcome.run
    assert mod_run.id != baseline.id
    assert mod_run.matched_cases == 3
    assert mod_run.exception_cases == 4
    assert mod_run.net_delta_cents == 0
    assert mod_run.abs_delta_sum_cents == 16_000  # €160,00

    # Re-fetch original baseline from DB to prove full isolation.
    baseline.refresh_from_db()
    assert baseline.matched_cases == 2
    assert baseline.exception_cases == 5
    assert baseline.net_delta_cents == -450
    assert baseline.abs_delta_sum_cents == 16_450


@pytest.mark.django_db
def test_idempotent_rerun_returns_existing_completed_run() -> None:
    """AT07: repeating the exact same pair produces a single Run with zero duplicate records."""
    first = ensure_demo_baseline_run()
    second = ensure_demo_baseline_run()
    assert first.created is True
    assert second.created is False
    assert first.run.id == second.run.id
    assert Run.objects.count() == 1


def test_boundary_and_malformed_file_rejections() -> None:
    """AT04 data boundaries: >5 MiB, >10,000 rows, binary/archive, mid blank line, bad header."""
    # > 5 MiB rejected immediately
    oversized = b"a" * (MAX_FILE_BYTES + 1)
    res_big = validate_side_csv(
        oversized,
        side=SourceSide.BANK,
        period_start=DEMO_PERIOD_START,
        period_end=DEMO_PERIOD_END,
    )
    assert res_big.error_counts.get("FILE_TOO_LARGE") == 1

    # > 10,000 rows rejected
    header = "source_id;booking_date;reference;amount;currency\n"
    too_many = (
        header
        + "".join(f"B-{i:05d};11.12.2026;REF-{i};1,00;EUR\n" for i in range(1, MAX_DATA_ROWS + 2))
    ).encode("utf-8")
    res_rows = validate_side_csv(
        too_many,
        side=SourceSide.BANK,
        period_start=DEMO_PERIOD_START,
        period_end=DEMO_PERIOD_END,
    )
    assert res_rows.error_counts.get("TOO_MANY_ROWS") == 1

    # Binary archive signature rejected
    res_zip = validate_side_csv(
        b"PK\x03\x04fakezip",
        side=SourceSide.BANK,
        period_start=DEMO_PERIOD_START,
        period_end=DEMO_PERIOD_END,
    )
    assert res_zip.error_counts.get("BINARY_OR_ARCHIVE_CONTENT") == 1

    # Header-only CSV rejected
    res_empty_rows = validate_side_csv(
        header.encode("utf-8"),
        side=SourceSide.BANK,
        period_start=DEMO_PERIOD_START,
        period_end=DEMO_PERIOD_END,
    )
    assert res_empty_rows.error_counts.get("NO_DATA_ROWS") == 1

    # Blank line in the middle rejected; trailing blank line allowed
    mid_blank = (
        header + "B-001;11.12.2026;FFM-1;10,00;EUR\n\nB-002;11.12.2026;FFM-2;10,00;EUR\n"
    ).encode("utf-8")
    res_mid = validate_side_csv(
        mid_blank,
        side=SourceSide.BANK,
        period_start=DEMO_PERIOD_START,
        period_end=DEMO_PERIOD_END,
    )
    assert res_mid.error_counts.get("BLANK_LINE") == 1

    trailing_blank = (header + "B-001;11.12.2026;FFM-1;10,00;EUR\n\n").encode("utf-8")
    res_trailing = validate_side_csv(
        trailing_blank,
        side=SourceSide.BANK,
        period_start=DEMO_PERIOD_START,
        period_end=DEMO_PERIOD_END,
    )
    assert res_trailing.is_valid is True

    # Period > 31 days rejected at pair level
    pair_long = validate_import_pair(
        bank_bytes=(SYNTHETIC_DIR / "Bank-DE.csv").read_bytes(),
        ledger_bytes=(SYNTHETIC_DIR / "Hauptbuch-DE.csv").read_bytes(),
        period_start=date(2026, 11, 1),
        period_end=date(2026, 12, 11),
    )
    assert pair_long.error_counts.get("PERIOD_TOO_LONG") == 1


def test_engine_rejects_null_reference_before_merge() -> None:
    bad_df = pd.DataFrame(
        {
            "line_number": [2],
            "source_id": ["B-001"],
            "booking_date": [date(2026, 12, 11)],
            "reference": [""],
            "amount_cents": [100],
            "currency": ["EUR"],
        }
    )
    empty_df = bad_df.iloc[0:0].copy()
    with pytest.raises(ReconciliationControlError):
        reconcile_dataframes_fw1(bad_df, empty_df)
