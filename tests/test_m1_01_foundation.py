"""M1-01 foundation tests: real PostgreSQL 16 engine, org/role isolation, DB constraints."""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, connection, transaction
from django.db.models import ProtectedError

from apps.accounts.models import Account, Membership, MembershipRole, Organization
from apps.accounts.services import (
    get_active_memberships,
    get_scoped_accounts,
    require_organization_role,
)

User = get_user_model()


@pytest.mark.django_db
def test_database_backend_is_real_postgresql() -> None:
    """Tests and migrations must execute on PostgreSQL, never SQLite."""
    assert connection.vendor == "postgresql"
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_setting('server_version_num')::int;")
        row = cursor.fetchone()
    assert row is not None
    assert row[0] >= 160000


@pytest.mark.django_db
def test_anonymous_and_unassigned_users_are_denied_by_default() -> None:
    org = Organization.objects.create(slug="org-alpha", name="Alpha GmbH")
    Account.objects.create(organization=org, code="ACC-01", name="Main EUR")
    unassigned = User.objects.create_user(username="outsider", password="pw")

    assert list(get_active_memberships(AnonymousUser())) == []
    assert list(get_scoped_accounts(AnonymousUser())) == []
    assert list(get_scoped_accounts(unassigned)) == []

    with pytest.raises(PermissionDenied):
        require_organization_role(unassigned, org, [MembershipRole.ANALYST])


@pytest.mark.django_db
def test_two_organization_isolation_and_role_enforcement() -> None:
    org_a = Organization.objects.create(slug="org-a", name="Org A")
    org_b = Organization.objects.create(slug="org-b", name="Org B")
    acc_a = Account.objects.create(organization=org_a, code="DEMO-01", name="Account A")
    Account.objects.create(organization=org_b, code="DEMO-01", name="Account B")

    analyst_a = User.objects.create_user(username="analyst_a", password="pw")
    Membership.objects.create(
        user=analyst_a,
        organization=org_a,
        role=MembershipRole.ANALYST,
        is_active=True,
    )

    scoped = list(get_scoped_accounts(analyst_a))
    assert [a.id for a in scoped] == [acc_a.id]

    membership = require_organization_role(analyst_a, org_a, [MembershipRole.ANALYST])
    assert membership.organization_id == org_a.id

    with pytest.raises(PermissionDenied):
        require_organization_role(analyst_a, org_a, [MembershipRole.REVIEWER])

    with pytest.raises(PermissionDenied):
        require_organization_role(analyst_a, org_b, [MembershipRole.ANALYST])


@pytest.mark.django_db
def test_database_constraints_protect_currency_uniqueness_and_parent_delete() -> None:
    org = Organization.objects.create(slug="org-constraints", name="Constraint Org")
    Account.objects.create(organization=org, code="DEMO-01", name="Primary")

    with pytest.raises(IntegrityError), transaction.atomic():
        Account.objects.create(organization=org, code="DEMO-01", name="Duplicate Code")

    with pytest.raises(IntegrityError), transaction.atomic():
        Account.objects.create(
            organization=org,
            code="USD-01",
            name="Non EUR",
            currency="USD",
        )

    with pytest.raises(ProtectedError), transaction.atomic():
        org.delete()
