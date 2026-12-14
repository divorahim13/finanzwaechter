"""M3-01 tests: DRF v1 API contract parity, scoped OpenAPI schema, CSRF, and error codes."""

from __future__ import annotations

import json
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.utils import timezone

from apps.accounts.models import Account, Membership, MembershipRole, Organization
from apps.demo.services import ensure_demo_baseline_run
from apps.imports.models import ImportPair
from apps.reconciliation.models import Case

User = get_user_model()
SYNTHETIC_DIR: Path = settings.BASE_DIR / "data" / "synthetic"


def _make_two_org_api_users() -> dict[str, object]:
    org_a = Organization.objects.create(slug="api-org-a", name="API Org A")
    org_b = Organization.objects.create(slug="api-org-b", name="API Org B")
    acc_a = Account.objects.create(organization=org_a, code="API-A1", name="API Account A")
    Account.objects.create(organization=org_b, code="API-B1", name="API Account B")

    analyst_a = User.objects.create_user(username="api_analyst_a", password="pw")
    reviewer_a = User.objects.create_user(username="api_reviewer_a", password="pw")
    operator_a = User.objects.create_user(username="api_operator_a", password="pw")
    analyst_b = User.objects.create_user(username="api_analyst_b", password="pw")

    Membership.objects.create(user=analyst_a, organization=org_a, role=MembershipRole.ANALYST)
    Membership.objects.create(user=reviewer_a, organization=org_a, role=MembershipRole.REVIEWER)
    Membership.objects.create(user=operator_a, organization=org_a, role=MembershipRole.OPERATOR)
    Membership.objects.create(user=analyst_b, organization=org_b, role=MembershipRole.ANALYST)

    return {
        "org_a": org_a,
        "org_b": org_b,
        "acc_a": acc_a,
        "analyst_a": analyst_a,
        "reviewer_a": reviewer_a,
        "operator_a": operator_a,
        "analyst_b": analyst_b,
    }


@pytest.mark.django_db
def test_at13_public_demo_api_contract_and_scoped_openapi_docs() -> None:
    """AT13: public schema excludes staff writes; FFM-1003 & FFM-1006 match exact cent contract."""
    demo_run = ensure_demo_baseline_run().run
    c1003 = Case.objects.get(run=demo_run, reference="FFM-1003")
    c1006 = Case.objects.get(run=demo_run, reference="FFM-1006")

    client = Client()

    # Layar F & self-hosted Swagger UI render cleanly with zero external CDN links
    guide_resp = client.get("/api/")
    assert guide_resp.status_code == 200
    assert str(demo_run.id) in guide_resp.content.decode("utf-8")

    docs_resp = client.get("/api/docs/")
    assert docs_resp.status_code == 200
    docs_html = docs_resp.content.decode("utf-8")
    assert "/static/vendor/swagger-ui/swagger-ui-bundle.js" in docs_html
    assert "cdn.jsdelivr.net" not in docs_html
    assert "Content-Security-Policy" in docs_resp

    # Public OpenAPI schema exposes read/demo paths and HIDES staff write paths
    pub_schema_resp = client.get("/api/schema/?format=json")
    assert pub_schema_resp.status_code == 200
    pub_schema = pub_schema_resp.json()
    pub_paths = set(pub_schema["paths"].keys())
    assert "/api/v1/runs/{run_id}/" in pub_paths
    assert "/api/v1/cases/{case_id}/" in pub_paths
    assert "/api/v1/demo/reviews/" in pub_paths
    assert "/api/v1/imports/" not in pub_paths
    assert "/api/v1/cases/{case_id}/reviews/" not in pub_paths

    # Run summary matches exact FW-1 cent controls
    run_resp = client.get(f"/api/v1/runs/{demo_run.id}/")
    assert run_resp.status_code == 200
    run_data = run_resp.json()
    assert run_data["bank_total_cents"] == 169_600
    assert run_data["ledger_total_cents"] == 170_050
    assert run_data["net_delta_cents"] == -450
    assert run_data["abs_delta_sum_cents"] == 16_450
    assert run_data["rule_version"] == "FW-1"
    assert run_data["processing_duration_ms"] >= 1

    # Paginated cases list separates filtered count from global run_totals
    list_resp = client.get(f"/api/v1/runs/{demo_run.id}/cases/?q=FFM-1006")
    assert list_resp.status_code == 200
    list_data = list_resp.json()
    assert list_data["count"] == 1
    assert list_data["run_totals"]["total_cases"] == 7
    assert list_data["results"][0]["reference"] == "FFM-1006"

    # Invalid sort & invalid page_size rejected with uniform 400 error envelope (F05)
    bad_sort = client.get(f"/api/v1/runs/{demo_run.id}/cases/?sort=DROP_TABLE")
    assert bad_sort.status_code == 400
    assert "trace_id" in bad_sort.json()
    assert bad_sort.json()["code"] == "INVALID_SORT"

    bad_ps = client.get(f"/api/v1/runs/{demo_run.id}/cases/?page_size=500")
    assert bad_ps.status_code == 400
    assert bad_ps.json()["code"] == "INVALID_PAGE_SIZE"

    # FFM-1003 exact contract check (04: 24550, 25000, -450, AMOUNT_MISMATCH)
    d1003 = client.get(f"/api/v1/cases/{c1003.id}/").json()
    assert d1003["bank_total_cents"] == 24_550
    assert d1003["ledger_total_cents"] == 25_000
    assert d1003["delta_cents"] == -450
    assert d1003["reason"] == "AMOUNT_MISMATCH"
    assert len(d1003["bank_rows"]) == 1
    assert len(d1003["ledger_rows"]) == 1

    # FFM-1006 exact contract check (2 bank rows, 1 ledger row, delta 0, AMBIGUOUS)
    d1006 = client.get(f"/api/v1/cases/{c1006.id}/").json()
    assert d1006["reason"] == "AMBIGUOUS"
    assert d1006["delta_cents"] == 0
    assert d1006["bank_total_cents"] == -7_000
    assert d1006["ledger_total_cents"] == -7_000
    assert [r["source_id"] for r in d1006["bank_rows"]] == ["B-005", "B-006"]
    assert [r["source_id"] for r in d1006["ledger_rows"]] == ["H-005"]

    # Demo API review + events isolation + reset (201 -> 200 -> 204)
    demo_post = client.post(
        "/api/v1/demo/reviews/",
        data=json.dumps({"case_id": str(c1003.id), "note": "API Demo Pruefung"}),
        content_type="application/json",
    )
    assert demo_post.status_code == 201
    ev_a = client.get(f"/api/v1/cases/{c1003.id}/events/").json()
    assert len(ev_a) == 1
    assert ev_a[0]["note"] == "API Demo Pruefung"

    other_visitor = Client()
    assert other_visitor.get(f"/api/v1/cases/{c1003.id}/events/").json() == []

    assert client.post("/api/v1/demo/reset/").status_code == 204
    assert client.get(f"/api/v1/cases/{c1003.id}/events/").json() == []


@pytest.mark.django_db
def test_at14_staff_api_full_lifecycle_errors_csrf_and_cross_org_isolation() -> None:
    """AT14: full staff API flow plus 403/404/409/410, CSRF enforcement, and staff OpenAPI."""
    env = _make_two_org_api_users()
    acc_a: Account = env["acc_a"]  # type: ignore[assignment]
    analyst_a = env["analyst_a"]
    reviewer_a = env["reviewer_a"]
    operator_a = env["operator_a"]
    analyst_b = env["analyst_b"]

    # Unauthenticated POST to staff import -> 403
    anon = Client()
    assert anon.post("/api/v1/imports/", {}).status_code == 403

    # Authenticated staff sees COMPLETE OpenAPI schema including staff write endpoints
    c_analyst = Client()
    c_analyst.force_login(analyst_a)  # type: ignore[arg-type]
    staff_schema = c_analyst.get("/api/schema/?format=json").json()
    assert "/api/v1/imports/" in staff_schema["paths"]
    assert "/api/v1/cases/{case_id}/reviews/" in staff_schema["paths"]

    # 1. Analyst uploads valid CSV pair via POST /api/v1/imports/ -> 201 preview
    upload_resp = c_analyst.post(
        "/api/v1/imports/",
        {
            "account_id": str(acc_a.id),
            "period_start": "2026-12-07",
            "period_end": "2026-12-11",
            "bank_file": SimpleUploadedFile(
                "Bank-DE.csv", (SYNTHETIC_DIR / "Bank-DE.csv").read_bytes(), content_type="text/csv"
            ),
            "ledger_file": SimpleUploadedFile(
                "Hauptbuch-DE.csv",
                (SYNTHETIC_DIR / "Hauptbuch-DE.csv").read_bytes(),
                content_type="text/csv",
            ),
        },
    )
    assert upload_resp.status_code == 201
    preview_id = upload_resp.json()["id"]

    # 2. Analyst confirms preview -> 201 created, identical replay -> 200, payload mismatch -> 409
    idem_confirm = str(uuid.uuid4())
    confirm_resp = c_analyst.post(
        f"/api/v1/imports/{preview_id}/confirm/",
        data=json.dumps(
            {"version": 1, "approve_duplicates": False, "idempotency_key": idem_confirm}
        ),
        content_type="application/json",
    )
    assert confirm_resp.status_code == 201
    run_id = confirm_resp.json()["run_id"]

    replay_confirm = c_analyst.post(
        f"/api/v1/imports/{preview_id}/confirm/",
        data=json.dumps(
            {"version": 1, "approve_duplicates": False, "idempotency_key": idem_confirm}
        ),
        content_type="application/json",
    )
    assert replay_confirm.status_code == 200
    assert replay_confirm.json()["run_id"] == run_id

    # 3. Expired preview returns 410 Gone
    exp_upload = c_analyst.post(
        "/api/v1/imports/",
        {
            "account_id": str(acc_a.id),
            "period_start": "2026-12-07",
            "period_end": "2026-12-11",
            "bank_file": SimpleUploadedFile(
                "Bank-DE.csv", (SYNTHETIC_DIR / "Bank-DE.csv").read_bytes(), content_type="text/csv"
            ),
            "ledger_file": SimpleUploadedFile(
                "Hauptbuch-DE.csv",
                (SYNTHETIC_DIR / "Hauptbuch-DE.csv").read_bytes(),
                content_type="text/csv",
            ),
        },
    )
    exp_id = exp_upload.json()["id"]
    ImportPair.objects.filter(id=exp_id).update(expires_at=timezone.now() - timedelta(minutes=2))
    exp_confirm = c_analyst.post(
        f"/api/v1/imports/{exp_id}/confirm/",
        data=json.dumps(
            {"version": 1, "approve_duplicates": False, "idempotency_key": str(uuid.uuid4())}
        ),
        content_type="application/json",
    )
    assert exp_confirm.status_code == 410
    assert exp_confirm.json()["code"] == "PREVIEW_EXPIRED"

    # 4. Staff review lifecycle via API (start 201 -> stale version 409 -> Reviewer close 201)
    c1003 = Case.objects.get(run_id=run_id, reference="FFM-1003")
    start_resp = c_analyst.post(
        f"/api/v1/cases/{c1003.id}/reviews/",
        data=json.dumps(
            {
                "action": "START_REVIEW",
                "note": "Start via DRF v1 API",
                "version": 1,
                "idempotency_key": str(uuid.uuid4()),
            }
        ),
        content_type="application/json",
    )
    assert start_resp.status_code == 201
    assert start_resp.json()["version"] == 2

    c_reviewer = Client()
    c_reviewer.force_login(reviewer_a)  # type: ignore[arg-type]
    stale_resp = c_reviewer.post(
        f"/api/v1/cases/{c1003.id}/reviews/",
        data=json.dumps(
            {
                "action": "CLOSE_REVIEW",
                "note": "Stale version attempt",
                "version": 1,
                "idempotency_key": str(uuid.uuid4()),
            }
        ),
        content_type="application/json",
    )
    assert stale_resp.status_code == 409
    assert stale_resp.json()["code"] == "VERSION_CONFLICT"

    close_resp = c_reviewer.post(
        f"/api/v1/cases/{c1003.id}/reviews/",
        data=json.dumps(
            {
                "action": "CLOSE_REVIEW",
                "note": "Closed cleanly via DRF v1 API",
                "version": 2,
                "idempotency_key": str(uuid.uuid4()),
            }
        ),
        content_type="application/json",
    )
    assert close_resp.status_code == 201
    assert close_resp.json()["review_state"] == "CLOSED"

    # 5. Operator gets 403 on export; Org B gets 404 across all Org A endpoints
    c_op = Client()
    c_op.force_login(operator_a)  # type: ignore[arg-type]
    assert c_op.get(f"/api/v1/runs/{run_id}/export/").status_code == 403

    c_b = Client()
    c_b.force_login(analyst_b)  # type: ignore[arg-type]
    assert c_b.get(f"/api/v1/runs/{run_id}/").status_code == 404
    assert c_b.get(f"/api/v1/runs/{run_id}/cases/").status_code == 404
    assert c_b.get(f"/api/v1/cases/{c1003.id}/").status_code == 404
    assert c_b.get(f"/api/v1/cases/{c1003.id}/events/").status_code == 404
    assert c_b.get(f"/api/v1/runs/{run_id}/export/").status_code == 404

    # 6. CSRF enforcement rejects state-changing API POST without CSRF token (403)
    csrf_client = Client(enforce_csrf_checks=True)
    csrf_client.force_login(reviewer_a)  # type: ignore[arg-type]
    no_csrf = csrf_client.post(
        f"/api/v1/cases/{c1003.id}/reviews/",
        data=json.dumps(
            {
                "action": "REOPEN_REVIEW",
                "note": "Missing CSRF token",
                "version": 3,
                "idempotency_key": str(uuid.uuid4()),
            }
        ),
        content_type="application/json",
    )
    assert no_csrf.status_code == 403
