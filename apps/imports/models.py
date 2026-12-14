"""Import pair, normalized source rows, and duplicate row trace models."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.accounts.models import Account, Organization


class ImportPairStatus(models.TextChoices):
    PREVIEW = "PREVIEW", "Preview"
    PROCESSING = "PROCESSING", "Processing"
    CONFIRMED = "CONFIRMED", "Confirmed"
    FAILED = "FAILED", "Failed"
    EXPIRED = "EXPIRED", "Expired"


class SourceSide(models.TextChoices):
    BANK = "BANK", "Bank"
    LEDGER = "LEDGER", "Ledger"


class ImportPair(models.Model):
    """Validated pair of bank and ledger CSV inputs for one account and period.

    Raw uploaded files are discarded immediately after validation (04 & 07).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="import_pairs",
    )
    account = models.ForeignKey(
        Account,
        on_delete=models.PROTECT,
        related_name="import_pairs",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="import_pairs",
    )
    period_start = models.DateField()
    period_end = models.DateField()
    profile = models.CharField(max_length=16, default="DE-1")
    currency = models.CharField(max_length=3, default="EUR")
    bank_sha256 = models.CharField(max_length=64)
    ledger_sha256 = models.CharField(max_length=64)
    bank_input_rows = models.PositiveIntegerField(default=0)
    ledger_input_rows = models.PositiveIntegerField(default=0)
    bank_duplicate_rows = models.PositiveIntegerField(default=0)
    ledger_duplicate_rows = models.PositiveIntegerField(default=0)
    bank_unique_rows = models.PositiveIntegerField(default=0)
    ledger_unique_rows = models.PositiveIntegerField(default=0)
    status = models.CharField(
        max_length=16,
        choices=ImportPairStatus.choices,
        default=ImportPairStatus.PREVIEW,
    )
    version = models.PositiveIntegerField(default=1)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(period_start__lte=F("period_end")),
                name="ck_import_pair_period_order",
            ),
            models.CheckConstraint(
                condition=Q(currency="EUR"),
                name="ck_import_pair_currency_eur",
            ),
            models.CheckConstraint(
                condition=Q(status__in=ImportPairStatus.values),
                name="ck_import_pair_valid_status",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organization", "account", "-created_at"],
                name="idx_importpair_org_acc_crt",
            ),
        ]

    def __str__(self) -> str:
        return f"ImportPair {self.id} ({self.account.code} {self.period_start}..{self.period_end})"


class SourceRow(models.Model):
    """Single validated unique transaction row stored in exact 64-bit signed integer cents."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    import_pair = models.ForeignKey(
        ImportPair,
        on_delete=models.PROTECT,
        related_name="source_rows",
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="source_rows",
    )
    side = models.CharField(max_length=8, choices=SourceSide.choices)
    source_id = models.CharField(max_length=32)
    line_number = models.PositiveIntegerField()
    booking_date = models.DateField()
    reference = models.CharField(max_length=35)
    raw_reference = models.CharField(max_length=64)
    raw_amount = models.CharField(max_length=64)
    amount_cents = models.BigIntegerField()
    currency = models.CharField(max_length=3, default="EUR")

    class Meta:
        ordering = ["side", "line_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["import_pair", "side", "source_id"],
                name="uq_sourcerow_pair_side_srcid",
            ),
            models.CheckConstraint(
                condition=Q(side__in=SourceSide.values),
                name="ck_sourcerow_valid_side",
            ),
            models.CheckConstraint(
                condition=Q(currency="EUR"),
                name="ck_sourcerow_currency_eur",
            ),
        ]
        indexes = [
            models.Index(
                fields=["import_pair", "side", "reference"],
                name="idx_sourcerow_pair_side_ref",
            ),
            models.Index(
                fields=["organization", "import_pair"],
                name="idx_sourcerow_org_pair",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.side}:{self.source_id} {self.reference} ({self.amount_cents}c)"


class DuplicateRowRecord(models.Model):
    """Audit trail of exact duplicate line numbers collapsed during DE-1 ingestion."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    import_pair = models.ForeignKey(
        ImportPair,
        on_delete=models.PROTECT,
        related_name="duplicate_records",
    )
    side = models.CharField(max_length=8, choices=SourceSide.choices)
    source_id = models.CharField(max_length=32)
    line_number = models.PositiveIntegerField()
    kept_line_number = models.PositiveIntegerField()

    class Meta:
        ordering = ["side", "line_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["import_pair", "side", "line_number"],
                name="uq_duprow_pair_side_line",
            ),
            models.CheckConstraint(
                condition=Q(side__in=SourceSide.values),
                name="ck_duprow_valid_side",
            ),
        ]
        indexes = [
            models.Index(
                fields=["import_pair", "side"],
                name="idx_duprow_pair_side",
            ),
        ]

    def __str__(self) -> str:
        return f"Duplicate {self.side}:{self.source_id} line {self.line_number}"
