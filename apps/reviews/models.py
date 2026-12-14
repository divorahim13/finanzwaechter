"""Versioned review state and append-only audit event models (workflow active in M2)."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.accounts.models import Organization
from apps.reconciliation.models import Case


class ReviewState(models.TextChoices):
    OPEN = "OPEN", "Offen"
    IN_REVIEW = "IN_REVIEW", "In Prüfung"
    CLOSED = "CLOSED", "Abgeschlossen"


class Review(models.Model):
    """Current human follow-up state for an exception case with optimistic lock version."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.OneToOneField(
        Case,
        on_delete=models.PROTECT,
        related_name="review",
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="reviews",
    )
    state = models.CharField(
        max_length=16,
        choices=ReviewState.choices,
        default=ReviewState.OPEN,
    )
    version = models.PositiveIntegerField(default=1)
    opened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="opened_reviews",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(state__in=ReviewState.values),
                name="ck_review_valid_state",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name="ck_review_version_positive",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organization", "state"],
                name="idx_review_org_state",
            ),
        ]

    def __str__(self) -> str:
        return f"Review {self.case_id} [{self.state} v{self.version}]"


class ReviewEvent(models.Model):
    """Append-only review transition log; never edited or deleted through the application."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey(
        Case,
        on_delete=models.PROTECT,
        related_name="review_events",
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="review_events",
    )
    version = models.PositiveIntegerField()
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="review_events",
    )
    actor_role = models.CharField(max_length=16)
    from_state = models.CharField(max_length=16, choices=ReviewState.choices)
    to_state = models.CharField(max_length=16, choices=ReviewState.choices)
    note = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["version"]
        constraints = [
            models.UniqueConstraint(
                fields=["case", "version"],
                name="uq_reviewevent_case_version",
            ),
            models.CheckConstraint(
                condition=Q(from_state__in=ReviewState.values) & Q(to_state__in=ReviewState.values),
                name="ck_reviewevent_valid_states",
            ),
        ]
        indexes = [
            models.Index(
                fields=["case", "version"],
                name="idx_reviewevent_case_ver",
            ),
            models.Index(
                fields=["organization", "-created_at"],
                name="idx_reviewevent_org_crt",
            ),
        ]

    def __str__(self) -> str:
        return f"ReviewEvent {self.case_id} v{self.version} ({self.from_state}->{self.to_state})"
