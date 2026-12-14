"""24-hour idempotency key helpers bound to actor, organization, action, and request hash."""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from typing import Any
from uuid import UUID

from django.utils import timezone

from apps.accounts.models import IdempotencyRecord, Organization

IDEMPOTENCY_TTL_HOURS = 24


class IdempotencyConflictError(ValueError):
    """Raised when an idempotency key is reused with a different request payload."""


def compute_request_hash(payload: dict[str, Any]) -> str:
    """Compute canonical SHA-256 hash for comparing repeated idempotent requests."""
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def lookup_idempotency_record(
    *,
    organization: Organization | UUID,
    actor: Any,
    action: str,
    idempotency_key: str,
    request_hash: str,
) -> IdempotencyRecord | None:
    """Return active matching record, raise IdempotencyConflictError on hash mismatch, or None."""
    clean_key = idempotency_key.strip()
    if not clean_key:
        return None
    org_id = organization.id if isinstance(organization, Organization) else organization
    now = timezone.now()
    record = IdempotencyRecord.objects.filter(
        organization_id=org_id,
        actor=actor,
        action=action,
        idempotency_key=clean_key,
        expires_at__gt=now,
    ).first()
    if record is None:
        return None
    if record.request_hash != request_hash:
        raise IdempotencyConflictError(
            "Idempotency key was already used with a different request payload."
        )
    return record


def store_idempotency_record(
    *,
    organization: Organization,
    actor: Any,
    action: str,
    idempotency_key: str,
    request_hash: str,
    response_status: int,
    result_object_id: UUID | None,
) -> IdempotencyRecord | None:
    """Persist an idempotency record valid for 24 hours inside the caller's atomic block."""
    clean_key = idempotency_key.strip()
    if not clean_key:
        return None
    now = timezone.now()
    # Replace expired records using the same key cleanly if any exist.
    IdempotencyRecord.objects.filter(
        organization=organization,
        actor=actor,
        action=action,
        idempotency_key=clean_key,
        expires_at__lte=now,
    ).delete()
    return IdempotencyRecord.objects.create(
        organization=organization,
        actor=actor,
        action=action,
        idempotency_key=clean_key,
        request_hash=request_hash,
        response_status=response_status,
        result_object_id=result_object_id,
        expires_at=now + timedelta(hours=IDEMPOTENCY_TTL_HOURS),
    )
