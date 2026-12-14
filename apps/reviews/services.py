"""Versioned human review workflow with four-eyes separation of duties and optimistic locking.

State machine (exception cases only):
  OPEN -> IN_REVIEW      (ANALYST)
  IN_REVIEW -> CLOSED    (REVIEWER, actor != opened_by)
  CLOSED -> IN_REVIEW    (REVIEWER, actor != opened_by)

Review actions NEVER alter SourceRow values, Case.reason, or Run.matched_cases.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from django.core.exceptions import PermissionDenied
from django.db import transaction

from apps.accounts.idempotency import (
    compute_request_hash,
    lookup_idempotency_record,
    store_idempotency_record,
)
from apps.accounts.models import MembershipRole
from apps.accounts.services import get_active_membership, get_user_organization_ids
from apps.reconciliation.models import Case
from apps.reviews.models import Review, ReviewEvent, ReviewState

MIN_NOTE_LENGTH = 3
MAX_NOTE_LENGTH = 500


class ReviewAction:
    START_REVIEW = "START_REVIEW"
    CLOSE_REVIEW = "CLOSE_REVIEW"
    REOPEN_REVIEW = "REOPEN_REVIEW"
    ALL: frozenset[str] = frozenset({START_REVIEW, CLOSE_REVIEW, REOPEN_REVIEW})


class ReviewCaseNotFoundError(LookupError):
    """Raised when a case does not exist inside the user's active organization scope."""


class InvalidReviewNoteError(ValueError):
    """Raised when the stripped review note is outside the 3..500 character range."""


class InvalidReviewTransitionError(ValueError):
    """Raised when an action is invalid for the case type or current review state."""


class ReviewVersionConflictError(ValueError):
    """Raised when expected_version does not match the locked Review.version (HTTP 409)."""

    def __init__(self, *, current_version: int, current_state: str) -> None:
        super().__init__(
            f"Case review version conflict (current version {current_version}, {current_state})."
        )
        self.current_version = current_version
        self.current_state = current_state


@dataclass(frozen=True)
class ReviewTransitionOutcome:
    review: Review
    event: ReviewEvent
    created: bool
    http_status: int


def validate_review_note(raw_note: str) -> str:
    """Trim outer whitespace and enforce 3..500 char note requirement (03 & AT10)."""
    cleaned = raw_note.strip()
    if len(cleaned) < MIN_NOTE_LENGTH or len(cleaned) > MAX_NOTE_LENGTH:
        raise InvalidReviewNoteError(
            f"Note must be between {MIN_NOTE_LENGTH} and {MAX_NOTE_LENGTH} characters."
        )
    return cleaned


def get_allowed_review_actions(user: Any, case: Case, review: Review | None) -> list[str]:
    """Return allowed review actions for the current staff user based on role, state, and SoD."""
    if not getattr(user, "is_authenticated", False) or not case.is_exception:
        return []
    if case.organization.is_demo:
        return []
    membership = get_active_membership(user, case.organization_id)
    if membership is None:
        return []

    current_state = review.state if review is not None else ReviewState.OPEN
    opened_by_id = review.opened_by_id if review is not None else None

    if membership.role == MembershipRole.ANALYST:
        if current_state == ReviewState.OPEN:
            return [ReviewAction.START_REVIEW]
        return []

    if membership.role == MembershipRole.REVIEWER:
        # Four-eyes separation (F08 / 04): reviewer cannot close/reopen a case they opened.
        if opened_by_id == user.id:
            return []
        if current_state == ReviewState.IN_REVIEW:
            return [ReviewAction.CLOSE_REVIEW]
        if current_state == ReviewState.CLOSED:
            return [ReviewAction.REOPEN_REVIEW]
        return []

    return []


def submit_review_transition(
    *,
    user: Any,
    case_id: UUID,
    action: str,
    note: str,
    expected_version: int,
    idempotency_key: str,
) -> ReviewTransitionOutcome:
    """Execute one atomic, version-checked, idempotent review transition for staff."""
    if action not in ReviewAction.ALL:
        raise InvalidReviewTransitionError("Unsupported review action.")

    org_ids = get_user_organization_ids(user)
    if not org_ids:
        raise ReviewCaseNotFoundError("Case not found.")

    case = (
        Case.objects.filter(
            id=case_id,
            organization_id__in=org_ids,
            organization__is_demo=False,
        )
        .select_related("organization", "run")
        .first()
    )
    if case is None:
        raise ReviewCaseNotFoundError("Case not found.")

    membership = get_active_membership(user, case.organization_id)
    if membership is None:
        raise PermissionDenied("Active organization membership required.")

    if action == ReviewAction.START_REVIEW and membership.role != MembershipRole.ANALYST:
        raise PermissionDenied("Only analysts may start a review.")
    if (
        action in (ReviewAction.CLOSE_REVIEW, ReviewAction.REOPEN_REVIEW)
        and membership.role != MembershipRole.REVIEWER
    ):
        raise PermissionDenied("Only reviewers may close or reopen a review.")

    if not case.is_exception:
        raise InvalidReviewTransitionError("Matched cases cannot be reviewed.")

    clean_note = validate_review_note(note)

    action_scope = f"review:{case.id}"
    req_hash = compute_request_hash(
        {
            "case_id": str(case.id),
            "action": action,
            "note": clean_note,
            "expected_version": expected_version,
        }
    )

    with transaction.atomic():
        # 1. Check idempotency record scoped to actor + organization + case + key.
        existing_idem = lookup_idempotency_record(
            organization=case.organization,
            actor=user,
            action=action_scope,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
        )
        if existing_idem is not None and existing_idem.result_object_id is not None:
            prior_event = (
                ReviewEvent.objects.filter(
                    id=existing_idem.result_object_id,
                    case=case,
                    organization=case.organization,
                )
                .select_related("actor")
                .first()
            )
            if prior_event is not None:
                current_review = Review.objects.get(case=case)
                return ReviewTransitionOutcome(
                    review=current_review,
                    event=prior_event,
                    created=False,
                    http_status=200,
                )

        # 2. Lock the single Review row for this case (prevents concurrent double transitions).
        review = Review.objects.select_for_update().filter(case=case).first()
        if review is None:
            review = Review.objects.create(
                case=case,
                organization=case.organization,
                state=ReviewState.OPEN,
                version=1,
            )

        # 3. Optimistic concurrency check (AT11).
        if review.version != expected_version:
            raise ReviewVersionConflictError(
                current_version=review.version,
                current_state=review.state,
            )

        # 4. Enforce state machine & four-eyes separation of duties (F08 / AT10).
        from_state = review.state
        if action == ReviewAction.START_REVIEW:
            if from_state != ReviewState.OPEN:
                raise InvalidReviewTransitionError("Case review has already been started.")
            to_state = ReviewState.IN_REVIEW
        elif action == ReviewAction.CLOSE_REVIEW:
            if from_state != ReviewState.IN_REVIEW:
                raise InvalidReviewTransitionError("Only cases in review can be closed.")
            if review.opened_by_id == user.id:
                raise PermissionDenied("Separation of duties: opener cannot close this case.")
            to_state = ReviewState.CLOSED
        else:
            if from_state != ReviewState.CLOSED:
                raise InvalidReviewTransitionError("Only closed cases can be reopened.")
            if review.opened_by_id == user.id:
                raise PermissionDenied("Separation of duties: opener cannot reopen this case.")
            to_state = ReviewState.IN_REVIEW

        new_version = review.version + 1
        review.state = to_state
        review.version = new_version
        if action == ReviewAction.START_REVIEW:
            review.opened_by = user
            review.save(update_fields=["state", "version", "opened_by", "updated_at"])
        else:
            review.save(update_fields=["state", "version", "updated_at"])

        event = ReviewEvent.objects.create(
            case=case,
            organization=case.organization,
            version=new_version,
            actor=user,
            actor_role=membership.role,
            from_state=from_state,
            to_state=to_state,
            note=clean_note,
        )

        store_idempotency_record(
            organization=case.organization,
            actor=user,
            action=action_scope,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
            response_status=201,
            result_object_id=event.id,
        )

        return ReviewTransitionOutcome(
            review=review,
            event=event,
            created=True,
            http_status=201,
        )
