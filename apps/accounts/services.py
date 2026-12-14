"""Deny-by-default tenant and role scoping services."""

from __future__ import annotations

from collections.abc import Collection
from typing import Any
from uuid import UUID

from django.core.exceptions import PermissionDenied
from django.db.models import QuerySet

from .models import Account, Membership, MembershipRole, Organization


def get_active_memberships(user: Any) -> QuerySet[Membership]:
    """Return active memberships for an authenticated user; empty otherwise."""
    if not getattr(user, "is_authenticated", False):
        return Membership.objects.none()
    return Membership.objects.filter(user=user, is_active=True).select_related("organization")


def get_user_organization_ids(user: Any) -> list[UUID]:
    """Return organization UUIDs accessible via active membership (never from browser params)."""
    return list(get_active_memberships(user).values_list("organization_id", flat=True))


def get_active_membership(user: Any, organization_id: UUID) -> Membership | None:
    """Lookup active membership for a specific organization."""
    if not getattr(user, "is_authenticated", False):
        return None
    return (
        Membership.objects.filter(
            user=user,
            organization_id=organization_id,
            is_active=True,
        )
        .select_related("organization")
        .first()
    )


def require_organization_role(
    user: Any,
    organization: Organization | UUID,
    allowed_roles: Collection[MembershipRole | str],
) -> Membership:
    """Assert active membership with one of allowed_roles or raise PermissionDenied."""
    org_id = organization.id if isinstance(organization, Organization) else organization
    membership = get_active_membership(user, org_id)
    allowed_values = {
        role.value if isinstance(role, MembershipRole) else str(role) for role in allowed_roles
    }
    if membership is None or membership.role not in allowed_values:
        raise PermissionDenied("Insufficient organization permissions.")
    return membership


def get_scoped_accounts(user: Any) -> QuerySet[Account]:
    """Return active accounts within organizations where the user holds active membership."""
    org_ids = get_user_organization_ids(user)
    if not org_ids:
        return Account.objects.none()
    return Account.objects.filter(
        organization_id__in=org_ids,
        is_active=True,
    ).select_related("organization")
