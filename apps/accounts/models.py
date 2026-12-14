"""Organization, role membership, and financial test account models."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class Organization(models.Model):
    """Tenant boundary isolating staff imports, runs, cases, and reviews."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    slug = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=120)
    is_demo = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(fields=["is_demo", "slug"], name="idx_org_demo_slug"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.slug})"


class MembershipRole(models.TextChoices):
    ANALYST = "ANALYST", "Analyst"
    REVIEWER = "REVIEWER", "Reviewer"
    OPERATOR = "OPERATOR", "Operator"


class Membership(models.Model):
    """Explicit role binding a user to one organization."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="organization_memberships",
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="memberships",
    )
    role = models.CharField(max_length=16, choices=MembershipRole.choices)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "organization"],
                name="uq_membership_user_org",
            ),
            models.CheckConstraint(
                condition=Q(role__in=MembershipRole.values),
                name="ck_membership_valid_role",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "is_active", "organization"],
                name="idx_membership_user_act_org",
            ),
            models.Index(
                fields=["organization", "role", "is_active"],
                name="idx_membership_org_role_act",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} -> {self.organization.slug} ({self.role})"


class Account(models.Model):
    """Synthetic reconciliation account scoped strictly to one organization."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="accounts",
    )
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=120)
    currency = models.CharField(max_length=3, default="EUR")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "code"],
                name="uq_account_org_code",
            ),
            models.CheckConstraint(
                condition=Q(currency="EUR"),
                name="ck_account_currency_eur",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organization", "is_active", "code"],
                name="idx_account_org_act_code",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} ({self.organization.slug})"


class IdempotencyRecord(models.Model):
    """24-hour idempotency key store bound to actor, organization, action, and request hash."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="idempotency_records",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="idempotency_records",
    )
    action = models.CharField(max_length=80)
    idempotency_key = models.CharField(max_length=128)
    request_hash = models.CharField(max_length=64)
    response_status = models.PositiveSmallIntegerField()
    result_object_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "actor", "action", "idempotency_key"],
                name="uq_idempotency_scope_key",
            ),
        ]
        indexes = [
            models.Index(
                fields=["expires_at"],
                name="idx_idempotency_expires",
            ),
        ]

    def __str__(self) -> str:
        return f"Idempotency {self.action} ({self.idempotency_key})"
