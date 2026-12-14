"""Immutable reconciliation run, case classification, and member trace models."""

from __future__ import annotations

import uuid

from django.db import models
from django.db.models import F, Q

from apps.accounts.models import Account, Organization
from apps.imports.models import ImportPair, SourceRow


class RunStatus(models.TextChoices):
    PROCESSING = "PROCESSING", "Processing"
    COMPLETED = "COMPLETED", "Completed"
    FAILED = "FAILED", "Failed"


class CaseReason(models.TextChoices):
    MATCHED = "MATCHED", "Abgeglichen"
    AMOUNT_MISMATCH = "AMOUNT_MISMATCH", "Betrag abweichend"
    BANK_ONLY = "BANK_ONLY", "Nur Bank"
    LEDGER_ONLY = "LEDGER_ONLY", "Nur Hauptbuch"
    AMBIGUOUS = "AMBIGUOUS", "Mehrdeutig"
    DATE_MISMATCH = "DATE_MISMATCH", "Datum abweichend"


class Run(models.Model):
    """Published reconciliation run keyed by org, account, period, hashes, and rule version."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="reconciliation_runs",
    )
    account = models.ForeignKey(
        Account,
        on_delete=models.PROTECT,
        related_name="reconciliation_runs",
    )
    import_pair = models.OneToOneField(
        ImportPair,
        on_delete=models.PROTECT,
        related_name="run",
    )
    period_start = models.DateField()
    period_end = models.DateField()
    profile = models.CharField(max_length=16, default="DE-1")
    currency = models.CharField(max_length=3, default="EUR")
    bank_sha256 = models.CharField(max_length=64)
    ledger_sha256 = models.CharField(max_length=64)
    rule_version = models.CharField(max_length=16, default="FW-1")
    status = models.CharField(
        max_length=16,
        choices=RunStatus.choices,
        default=RunStatus.PROCESSING,
    )
    is_demo_baseline = models.BooleanField(default=False)

    bank_input_rows = models.PositiveIntegerField(default=0)
    ledger_input_rows = models.PositiveIntegerField(default=0)
    bank_duplicate_rows = models.PositiveIntegerField(default=0)
    ledger_duplicate_rows = models.PositiveIntegerField(default=0)
    bank_unique_rows = models.PositiveIntegerField(default=0)
    ledger_unique_rows = models.PositiveIntegerField(default=0)

    total_cases = models.PositiveIntegerField(default=0)
    matched_cases = models.PositiveIntegerField(default=0)
    exception_cases = models.PositiveIntegerField(default=0)

    bank_total_cents = models.BigIntegerField(default=0)
    ledger_total_cents = models.BigIntegerField(default=0)
    net_delta_cents = models.BigIntegerField(default=0)
    abs_delta_sum_cents = models.BigIntegerField(default=0)
    control_passed = models.BooleanField(default=False)

    # Actual computation runtime in milliseconds (never overwritten by read latency).
    processing_duration_ms = models.PositiveIntegerField(default=0)
    failure_code = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "organization",
                    "account",
                    "period_start",
                    "period_end",
                    "profile",
                    "bank_sha256",
                    "ledger_sha256",
                    "rule_version",
                ],
                name="uq_run_identity",
            ),
            models.CheckConstraint(
                condition=Q(period_start__lte=F("period_end")),
                name="ck_run_period_order",
            ),
            models.CheckConstraint(
                condition=Q(currency="EUR"),
                name="ck_run_currency_eur",
            ),
            models.CheckConstraint(
                condition=Q(status__in=RunStatus.values),
                name="ck_run_valid_status",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organization", "account", "-created_at"],
                name="idx_run_org_acc_created",
            ),
            models.Index(
                fields=["is_demo_baseline", "status", "-created_at"],
                name="idx_run_demo_status_crt",
            ),
        ]

    def __str__(self) -> str:
        return f"Run {self.id} [{self.rule_version}] ({self.status})"


class Case(models.Model):
    """Single reference group resulting from FW-1 reconciliation."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run = models.ForeignKey(
        Run,
        on_delete=models.PROTECT,
        related_name="cases",
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="cases",
    )
    reference = models.CharField(max_length=35)
    reason = models.CharField(max_length=24, choices=CaseReason.choices)
    is_exception = models.BooleanField(default=True)
    # Preserves secondary date discrepancy when both amount and date differ (FW-1).
    has_date_mismatch = models.BooleanField(default=False)

    bank_row_count = models.PositiveIntegerField(default=0)
    ledger_row_count = models.PositiveIntegerField(default=0)
    # None signifies missing side ("Kein Eintrag"); treated as 0 only during delta arithmetic.
    bank_total_cents = models.BigIntegerField(null=True, blank=True)
    ledger_total_cents = models.BigIntegerField(null=True, blank=True)
    delta_cents = models.BigIntegerField()

    bank_booking_date = models.DateField(null=True, blank=True)
    ledger_booking_date = models.DateField(null=True, blank=True)
    currency = models.CharField(max_length=3, default="EUR")

    class Meta:
        ordering = ["reference"]
        constraints = [
            models.UniqueConstraint(
                fields=["run", "reference"],
                name="uq_case_run_reference",
            ),
            models.CheckConstraint(
                condition=Q(reason__in=CaseReason.values),
                name="ck_case_valid_reason",
            ),
            models.CheckConstraint(
                condition=Q(currency="EUR"),
                name="ck_case_currency_eur",
            ),
        ]
        indexes = [
            models.Index(
                fields=["run", "reason", "reference"],
                name="idx_case_run_reason_ref",
            ),
            models.Index(
                fields=["run", "is_exception", "reference"],
                name="idx_case_run_exc_ref",
            ),
            models.Index(
                fields=["organization", "run"],
                name="idx_case_org_run",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.reference} [{self.reason}] delta={self.delta_cents}c"


class CaseMember(models.Model):
    """Exact 1-to-1 membership proving every unique source row enters exactly one case per run."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run = models.ForeignKey(
        Run,
        on_delete=models.PROTECT,
        related_name="case_members",
    )
    case = models.ForeignKey(
        Case,
        on_delete=models.PROTECT,
        related_name="members",
    )
    source_row = models.ForeignKey(
        SourceRow,
        on_delete=models.PROTECT,
        related_name="case_memberships",
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="case_members",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["run", "source_row"],
                name="uq_casemember_run_srcrow",
            ),
        ]
        indexes = [
            models.Index(
                fields=["case", "source_row"],
                name="idx_casemember_case_srcrow",
            ),
            models.Index(
                fields=["organization", "run"],
                name="idx_casemember_org_run",
            ),
        ]

    def __str__(self) -> str:
        return f"CaseMember {self.case_id}:{self.source_row_id}"
