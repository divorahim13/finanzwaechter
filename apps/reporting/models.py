"""Sanitized public security control evidence register model (04 & 06)."""

from __future__ import annotations

import uuid

from django.db import models
from django.db.models import Q


class EvidencePriority(models.TextChoices):
    CRITICAL = "CRITICAL", "Kritikal"
    HIGH = "HIGH", "Hoch"


class EvidenceStatus(models.TextChoices):
    PLANNED = "PLANNED", "Geplant"
    IMPLEMENTED = "IMPLEMENTED", "Umgesetzt"
    VERIFIED = "VERIFIED", "Verifiziert"
    REMEDIATED = "REMEDIATED", "Behoben"


class SecurityEvidence(models.Model):
    """Versioned, sanitized security evidence record for controls F01-F08.

    Private findings (is_public=False) are never rendered on /nachweise/.
    'REMEDIATED' ('Behoben') is reserved strictly for genuinely observed before/after fixes.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    control_id = models.CharField(max_length=8)
    priority = models.CharField(max_length=16, choices=EvidencePriority.choices)
    category = models.CharField(max_length=32)
    status = models.CharField(max_length=16, choices=EvidenceStatus.choices)
    automated_tested = models.BooleanField(default=False)
    manual_verified = models.BooleanField(default=False)
    is_exercise = models.BooleanField(default=True)
    title_de = models.CharField(max_length=160)
    title_en = models.CharField(max_length=160)
    summary_de = models.TextField()
    summary_en = models.TextField()
    evidence_de = models.TextField()
    evidence_en = models.TextField()
    test_references = models.CharField(max_length=255)
    release_revision = models.CharField(max_length=32)
    verified_at = models.DateTimeField(null=True, blank=True)
    is_public = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["control_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["control_id", "release_revision"],
                name="uq_evidence_control_revision",
            ),
            models.CheckConstraint(
                condition=Q(status__in=EvidenceStatus.values),
                name="ck_evidence_valid_status",
            ),
        ]
        indexes = [
            models.Index(
                fields=["is_public", "release_revision", "control_id"],
                name="idx_evidence_pub_rev_ctrl",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.control_id} [{self.status}] ({self.release_revision})"
