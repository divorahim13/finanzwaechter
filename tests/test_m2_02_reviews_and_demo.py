"""M2-02 tests: human review workflow, four-eyes SoD, optimistic locking, demo & org isolation."""

from __future__ import annotations

import uuid
from datetime import date
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import Client

from apps.accounts.models import Account, Membership, MembershipRole, Organization
from apps.demo.models import DemoAction
from apps.demo.services import ensure_demo_baseline_run
from apps.reconciliation.models import Case, CaseReason, Run
from apps.reconciliation.services import execute_and_persist_reconciliation
from apps.reviews.models import Review, ReviewEvent, ReviewState
from apps.reviews.services import (
    InvalidReviewNoteError,
    InvalidReviewTransitionError,
    ReviewAction,
    ReviewVersionConflictError,
    submit_review_transition,
)

User = get_user_model()
SYNTHETIC_DIR: Path = settings.BASE_DIR / "data" / "synthetic"


def _create_staff_run(slug: str = "org-a") -> tuple[Organization, Run, dict[str, object]]:
    org = Organization.objects.create(slug=slug, name=f"Org {slug.upper()}")
    acc = Account.objects.create(organization=org, code="STAFF-01", name="Staff EUR")

    analyst = User.objects.create_user(username=f"analyst_{slug}", password="pw")
    reviewer_1 = User.objects.create_user(username=f"reviewer1_{slug}", password="pw")
    reviewer_2 = User.objects.create_user(username=f"reviewer2_{slug}", password="pw")
    operator = User.objects.create_user(username=f"operator_{slug}", password="pw")

    Membership.objects.create(user=analyst, organization=org, role=MembershipRole.ANALYST)
    Membership.objects.create(user=reviewer_1, organization=org, role=MembershipRole.REVIEWER)
    Membership.objects.create(user=reviewer_2, organization=org, role=MembershipRole.REVIEWER)
    Membership.objects.create(user=operator, organization=org, role=MembershipRole.OPERATOR)

    run = execute_and_persist_reconciliation(
        organization=org,
        account=acc,
        period_start=date(2026, 12, 7),
        period_end=date(2026, 12, 11),
        bank_bytes=(SYNTHETIC_DIR / "Bank-DE.csv").read_bytes(),
        ledger_bytes=(SYNTHETIC_DIR / "Hauptbuch-DE.csv").read_bytes(),
        owner=analyst,
    ).run
    return (
        org,
        run,
        {
            "analyst": analyst,
            "reviewer_1": reviewer_1,
            "reviewer_2": reviewer_2,
            "operator": operator,
        },
    )


@pytest.mark.django_db
def test_at10_human_review_lifecycle_validation_sod_and_immutable_facts() -> None:
    """AT10 & F08: Analyst starts, other Reviewer closes & reopens; facts & matched count stay."""
    org, run, users = _create_staff_run("at10")
    analyst = users["analyst"]
    reviewer_1 = users["reviewer_1"]
    operator = users["operator"]

    c1003 = Case.objects.get(run=run, reference="FFM-1003")
    c1001_matched = Case.objects.get(run=run, reference="FFM-1001")

    # Matched case cannot be reviewed
    with pytest.raises(InvalidReviewTransitionError):
        submit_review_transition(
            user=analyst,
            case_id=c1001_matched.id,
            action=ReviewAction.START_REVIEW,
            note="Cannot review matched case.",
            expected_version=1,
            idempotency_key=str(uuid.uuid4()),
        )

    # Empty / too short note rejected (3..500 chars after trim)
    with pytest.raises(InvalidReviewNoteError):
        submit_review_transition(
            user=analyst,
            case_id=c1003.id,
            action=ReviewAction.START_REVIEW,
            note="  ab  ",
            expected_version=1,
            idempotency_key=str(uuid.uuid4()),
        )

    # Operator & Reviewer cannot start review (403)
    for bad_actor in (reviewer_1, operator):
        with pytest.raises(PermissionDenied):
            submit_review_transition(
                user=bad_actor,
                case_id=c1003.id,
                action=ReviewAction.START_REVIEW,
                note="Valid note but wrong role.",
                expected_version=1,
                idempotency_key=str(uuid.uuid4()),
            )

    # Analyst starts review: OPEN (v1) -> IN_REVIEW (v2)
    started = submit_review_transition(
        user=analyst,
        case_id=c1003.id,
        action=ReviewAction.START_REVIEW,
        note="Betrag im Hauptbuch pruefen.",
        expected_version=1,
        idempotency_key=str(uuid.uuid4()),
    )
    assert started.review.state == ReviewState.IN_REVIEW
    assert started.review.version == 2
    assert started.review.opened_by == analyst

    # Analyst cannot close their own review (403)
    with pytest.raises(PermissionDenied):
        submit_review_transition(
            user=analyst,
            case_id=c1003.id,
            action=ReviewAction.CLOSE_REVIEW,
            note="Self close attempt.",
            expected_version=2,
            idempotency_key=str(uuid.uuid4()),
        )

    # Even if role is switched to REVIEWER, four-eyes SoD still blocks opener from closing!
    Membership.objects.filter(user=analyst, organization=org).update(role=MembershipRole.REVIEWER)
    with pytest.raises(PermissionDenied):
        submit_review_transition(
            user=analyst,
            case_id=c1003.id,
            action=ReviewAction.CLOSE_REVIEW,
            note="Opener switched role attempt.",
            expected_version=2,
            idempotency_key=str(uuid.uuid4()),
        )

    # Independent Reviewer closes: IN_REVIEW (v2) -> CLOSED (v3)
    closed = submit_review_transition(
        user=reviewer_1,
        case_id=c1003.id,
        action=ReviewAction.CLOSE_REVIEW,
        note="Korrekturbuchung im Hauptbuch belegt.",
        expected_version=2,
        idempotency_key=str(uuid.uuid4()),
    )
    assert closed.review.state == ReviewState.CLOSED
    assert closed.review.version == 3

    # Original case classification, amounts, and Run.matched_cases remain 100% untouched!
    c1003.refresh_from_db()
    run.refresh_from_db()
    assert c1003.reason == CaseReason.AMOUNT_MISMATCH
    assert c1003.delta_cents == -450
    assert run.matched_cases == 2
    assert run.exception_cases == 5

    # Closed case leaves "Zu pruefen" tab and displays separate closed count
    rev_client = Client()
    rev_client.force_login(reviewer_1)  # type: ignore[arg-type]
    resp_review_tab = rev_client.get(f"/abgleich/{run.id}/")
    html_tab = resp_review_tab.content.decode("utf-8")
    assert "Abgeschlossen: 1" in html_tab
    assert "4 von 7 Vorgängen" in html_tab

    # Independent Reviewer reopens with new reason: CLOSED (v3) -> IN_REVIEW (v4)
    reopened = submit_review_transition(
        user=reviewer_1,
        case_id=c1003.id,
        action=ReviewAction.REOPEN_REVIEW,
        note="Rueckfrage der Wirtschaftspruefung offen.",
        expected_version=3,
        idempotency_key=str(uuid.uuid4()),
    )
    assert reopened.review.state == ReviewState.IN_REVIEW
    assert reopened.review.version == 4
    assert ReviewEvent.objects.filter(case=c1003).count() == 3


@pytest.mark.django_db
def test_at11_concurrent_version_conflict_preserves_draft_and_replay_is_idempotent() -> None:
    """AT11: second reviewer on stale version gets 409 + draft preserved; winner replay safe."""
    _, run, users = _create_staff_run("at11")
    analyst = users["analyst"]
    reviewer_1 = users["reviewer_1"]
    reviewer_2 = users["reviewer_2"]
    c1003 = Case.objects.get(run=run, reference="FFM-1003")

    submit_review_transition(
        user=analyst,
        case_id=c1003.id,
        action=ReviewAction.START_REVIEW,
        note="Initial analyst check.",
        expected_version=1,
        idempotency_key=str(uuid.uuid4()),
    )

    # Reviewer 1 wins on version 2
    win_key = str(uuid.uuid4())
    win_outcome = submit_review_transition(
        user=reviewer_1,
        case_id=c1003.id,
        action=ReviewAction.CLOSE_REVIEW,
        note="Beleg vollstaendig geprueft.",
        expected_version=2,
        idempotency_key=win_key,
    )
    assert win_outcome.created is True
    assert win_outcome.review.version == 3

    # Reviewer 2 submits against stale version 2 via HTTP -> 409 Conflict + draft note preserved!
    client_r2 = Client()
    client_r2.force_login(reviewer_2)  # type: ignore[arg-type]
    draft_text = "Mein Entwurf fuer die Rueckfrage bleibt erhalten."
    resp_conflict = client_r2.post(
        f"/abgleich/{run.id}/cases/{c1003.id}/review/",
        {
            "action": ReviewAction.CLOSE_REVIEW,
            "version": 2,
            "idempotency_key": str(uuid.uuid4()),
            "note": draft_text,
            "lang": "de",
        },
    )
    assert resp_conflict.status_code == 409
    html_conflict = resp_conflict.content.decode("utf-8")
    assert "Der Fall wurde geändert. Aktuelle Version laden." in html_conflict
    assert draft_text in html_conflict

    # Service-level conflict raises ReviewVersionConflictError
    with pytest.raises(ReviewVersionConflictError) as exc_info:
        submit_review_transition(
            user=reviewer_2,
            case_id=c1003.id,
            action=ReviewAction.CLOSE_REVIEW,
            note=draft_text,
            expected_version=2,
            idempotency_key=str(uuid.uuid4()),
        )
    assert exc_info.value.current_version == 3

    # Winner replaying identical idempotency_key produces NO duplicate ReviewEvent
    replay = submit_review_transition(
        user=reviewer_1,
        case_id=c1003.id,
        action=ReviewAction.CLOSE_REVIEW,
        note="Beleg vollstaendig geprueft.",
        expected_version=2,
        idempotency_key=win_key,
    )
    assert replay.created is False
    assert replay.event.id == win_outcome.event.id
    assert ReviewEvent.objects.filter(case=c1003).count() == 2


@pytest.mark.django_db
def test_at09_demo_session_isolation_xss_escape_reset_and_two_org_isolation() -> None:
    """AT09 & F03: two demo sessions stay isolated, reset scopes to one, two orgs never cross."""
    demo_run = ensure_demo_baseline_run().run
    demo_c1003 = Case.objects.get(run=demo_run, reference="FFM-1003")

    visitor_a = Client()
    visitor_b = Client()
    visitor_c = Client()

    # Visitor A starts simulated review with special HTML characters (F03 XSS escape test)
    xss_note = "<script>alert('xss')</script> Betrag pruefen"
    resp_a = visitor_a.post(
        f"/demo/cases/{demo_c1003.id}/start-review/",
        {"note": xss_note, "lang": "de", "return_query": "demo=1"},
        follow=True,
    )
    assert resp_a.status_code == 200
    html_a = resp_a.content.decode("utf-8")
    assert "Prüfung gestartet. Originaldaten unverändert." in html_a
    assert "&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;" in html_a
    assert "<script>alert('xss')</script>" not in html_a
    assert "Demo zurücksetzen" in html_a

    # Visitor C also creates an independent demo note
    visitor_c.post(
        f"/demo/cases/{demo_c1003.id}/start-review/",
        {"note": "Notiz von Besucher C", "lang": "de", "return_query": "demo=1"},
    )

    # Visitor B sees ZERO simulated notes from Visitor A or Visitor C!
    html_b = visitor_b.get("/?demo=1&case=FFM-1003").content.decode("utf-8")
    assert "Betrag pruefen" not in html_b
    assert "Notiz von Besucher C" not in html_b
    assert "Demo zurücksetzen" not in html_b

    # Visitor A resets -> removes ONLY Visitor A's actions; Visitor C keeps theirs!
    visitor_a.post("/demo/reset/", {"lang": "de"})
    html_a_after = visitor_a.get("/?demo=1&case=FFM-1003").content.decode("utf-8")
    assert "Betrag pruefen" not in html_a_after
    html_c_after = visitor_c.get("/?demo=1&case=FFM-1003").content.decode("utf-8")
    assert "Notiz von Besucher C" in html_c_after
    assert DemoAction.objects.count() == 1

    # Two-organization isolation across staff routes
    _, run_a, users_a = _create_staff_run("iso-a")
    _, run_b, users_b = _create_staff_run("iso-b")
    case_a = Case.objects.get(run=run_a, reference="FFM-1003")

    client_b = Client()
    client_b.force_login(users_b["analyst"])  # type: ignore[arg-type]
    assert client_b.get(f"/abgleich/{run_a.id}/").status_code == 404
    assert client_b.get(f"/abgleich/{run_a.id}/cases/{case_a.id}/").status_code == 404
    assert (
        client_b.post(
            f"/abgleich/{run_a.id}/cases/{case_a.id}/review/",
            {
                "action": ReviewAction.START_REVIEW,
                "version": 1,
                "idempotency_key": str(uuid.uuid4()),
                "note": "Cross-org write attempt",
            },
        ).status_code
        == 404
    )

    # Demo visitor cannot write to staff case via demo endpoint (404)
    assert (
        visitor_b.post(
            f"/demo/cases/{case_a.id}/start-review/",
            {"note": "Attempt to write staff case"},
        ).status_code
        == 404
    )

    # Staff login & POST logout work cleanly
    login_client = Client()
    assert (
        login_client.post("/login/", {"username": "analyst_iso-a", "password": "wrong"}).status_code
        == 401
    )
    ok_login = login_client.post(
        "/login/", {"username": "analyst_iso-a", "password": "pw", "next": f"/abgleich/{run_a.id}/"}
    )
    assert ok_login.status_code == 302
    assert f"/abgleich/{run_a.id}/" in ok_login["Location"]
    assert login_client.post("/logout/").status_code == 302
    assert login_client.get(f"/abgleich/{run_a.id}/").status_code == 302
    assert Review.objects.filter(case=case_a, state=ReviewState.OPEN).exists()
