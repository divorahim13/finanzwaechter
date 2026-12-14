"""M2-03 tests: strict F04 CSV export (DE-1/EN-1), multi-page parity, RBAC, and Layar D."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client

from apps.accounts.models import Account, Membership, MembershipRole, Organization
from apps.demo.services import ensure_demo_baseline_run
from apps.reconciliation.models import Case
from apps.reconciliation.services import execute_and_persist_reconciliation
from apps.reporting.export import F04_EXPORT_COLUMNS
from apps.reviews.services import ReviewAction, submit_review_transition

User = get_user_model()
SYNTHETIC_DIR: Path = settings.BASE_DIR / "data" / "synthetic"


@pytest.mark.django_db
def test_at12_f04_demo_csv_export_columns_values_and_no_free_text_injection() -> None:
    """AT12 & F04: exact 11 columns, 5 rows, FFM-1003 -450c, FFM-1006 -7000c, notes excluded."""
    demo_run = ensure_demo_baseline_run().run
    c1003 = Case.objects.get(run=demo_run, reference="FFM-1003")

    client = Client()
    # Add a CSV-formula-injection-style free-text note inside visitor's demo session.
    evil_note = "=CMD|' /C calc'!A0 +SUM(1+1)"
    client.post(
        f"/demo/cases/{c1003.id}/start-review/",
        {"note": evil_note, "lang": "de", "return_query": "demo=1"},
    )

    # DE-1 profile (semicolon ';') on initial review tab -> exactly 5 exception cases
    resp_de = client.get("/demo/export/?profile=DE-1")
    assert resp_de.status_code == 200
    assert (
        'attachment; filename="finanzwaechter_DEMO-01_20261207-20261211_DE-1.csv"'
        in resp_de["Content-Disposition"]
    )
    raw_de = resp_de.content.decode("utf-8")
    assert "=CMD" not in raw_de
    assert "calc" not in raw_de
    assert "+SUM" not in raw_de
    assert "-14000" not in raw_de

    rows_de = list(csv.reader(io.StringIO(raw_de), delimiter=";"))
    assert tuple(rows_de[0]) == F04_EXPORT_COLUMNS
    assert len(rows_de) == 6  # header + 5 exception cases

    by_ref = {r[2]: r for r in rows_de[1:]}
    assert list(by_ref.keys()) == ["FFM-1003", "FFM-1004", "FFM-1005", "FFM-1006", "FFM-1007"]

    # FFM-1003 reflects visitor's IN_REVIEW state WITHOUT exporting the note text
    assert by_ref["FFM-1003"][3] == "AMOUNT_MISMATCH"
    assert by_ref["FFM-1003"][4] == "IN_REVIEW"
    assert by_ref["FFM-1003"][5] == "24550"
    assert by_ref["FFM-1003"][6] == "25000"
    assert by_ref["FFM-1003"][7] == "-450"
    assert by_ref["FFM-1003"][8] == "EUR"
    assert by_ref["FFM-1003"][9] == "FW-1"

    # Missing sides remain strictly empty strings ""
    assert by_ref["FFM-1004"][5] == "8000"
    assert by_ref["FFM-1004"][6] == ""
    assert by_ref["FFM-1004"][7] == "8000"

    assert by_ref["FFM-1005"][5] == ""
    assert by_ref["FFM-1005"][6] == "8000"
    assert by_ref["FFM-1005"][7] == "-8000"

    # FFM-1006 keeps -7000 on both sides and delta 0 (no double-counting!)
    assert by_ref["FFM-1006"][3] == "AMBIGUOUS"
    assert by_ref["FFM-1006"][5] == "-7000"
    assert by_ref["FFM-1006"][6] == "-7000"
    assert by_ref["FFM-1006"][7] == "0"

    # EN-1 profile uses comma ',' delimiter
    resp_en = client.get("/demo/export/?profile=EN-1&tab=all")
    assert resp_en.status_code == 200
    rows_en = list(csv.reader(io.StringIO(resp_en.content.decode("utf-8")), delimiter=","))
    assert tuple(rows_en[0]) == F04_EXPORT_COLUMNS
    assert len(rows_en) == 8  # header + all 7 cases


@pytest.mark.django_db
def test_at12_multipage_filtered_export_matches_all_pages_and_sort_order() -> None:
    """AT12: exporting with active filter & sort spans all pages (60 cases > page_size 25)."""
    org = Organization.objects.create(slug="org-exp", name="Export Org")
    acc = Account.objects.create(organization=org, code="EXP-01", name="Export EUR")
    analyst = User.objects.create_user(username="exp_analyst", password="pw")
    reviewer = User.objects.create_user(username="exp_reviewer", password="pw")
    operator = User.objects.create_user(username="exp_operator", password="pw")
    org_b = Organization.objects.create(slug="org-other", name="Other Org")
    analyst_b = User.objects.create_user(username="other_analyst", password="pw")

    Membership.objects.create(user=analyst, organization=org, role=MembershipRole.ANALYST)
    Membership.objects.create(user=reviewer, organization=org, role=MembershipRole.REVIEWER)
    Membership.objects.create(user=operator, organization=org, role=MembershipRole.OPERATOR)
    Membership.objects.create(user=analyst_b, organization=org_b, role=MembershipRole.ANALYST)

    bank_lines = ["source_id;booking_date;reference;amount;currency"]
    ledger_lines = ["source_id;booking_date;reference;amount;currency"]
    for i in range(1, 61):
        bank_lines.append(f"B-{i:04d};11.12.2026;CASE-{i:03d};100,00;EUR")
        ledger_lines.append(f"H-{i:04d};11.12.2026;CASE-{i:03d};99,00;EUR")

    run = execute_and_persist_reconciliation(
        organization=org,
        account=acc,
        period_start=date(2026, 12, 7),
        period_end=date(2026, 12, 11),
        bank_bytes="\n".join(bank_lines).encode("utf-8"),
        ledger_bytes="\n".join(ledger_lines).encode("utf-8"),
        owner=analyst,
    ).run

    # Add a formula-like staff note and verify it never leaks into CSV export
    first_case = Case.objects.get(run=run, reference="CASE-001")
    submit_review_transition(
        user=analyst,
        case_id=first_case.id,
        action=ReviewAction.START_REVIEW,
        note='=HYPERLINK("http://evil.example","click")',
        expected_version=1,
        idempotency_key=str(uuid.uuid4()),
    )

    # Analyst & Reviewer export all 60 cases across 3 pages in descending reference order
    for allowed_user in (analyst, reviewer):
        c = Client()
        c.force_login(allowed_user)
        resp = c.get(f"/abgleich/{run.id}/export/?profile=DE-1&sort=-reference")
        assert resp.status_code == 200
        text = resp.content.decode("utf-8")
        assert "HYPERLINK" not in text
        assert "exp_analyst" not in text
        parsed = list(csv.reader(io.StringIO(text), delimiter=";"))
        assert len(parsed) == 61  # header + all 60 cases across all pages
        assert parsed[1][2] == "CASE-060"
        assert parsed[-1][2] == "CASE-001"
        assert parsed[-1][4] == "IN_REVIEW"

    # Operator gets 403 on export (04 Access Matrix)
    c_op = Client()
    c_op.force_login(operator)
    assert c_op.get(f"/abgleich/{run.id}/export/?profile=DE-1").status_code == 403

    # Cross-org user gets 404 on export and on Layar D details
    c_b = Client()
    c_b.force_login(analyst_b)
    assert c_b.get(f"/abgleich/{run.id}/export/?profile=DE-1").status_code == 404
    assert c_b.get(f"/abgleich/{run.id}/ergebnis/").status_code == 404


@pytest.mark.django_db
def test_layar_d_ergebnisdetails_shows_controls_duration_and_reason_filter_links() -> None:
    """03 Layar D: shows actual Pandas duration, controls, bar chart & filter links."""
    ensure_demo_baseline_run()
    client = Client()

    resp = client.get("/ergebnis/?demo=1")
    assert resp.status_code == 200
    html = resp.content.decode("utf-8")
    assert "Ergebnisdetails" in html
    assert "Verteilung nach Prüfgrund" in html
    assert "1.696,00\u00a0€" in html
    assert "1.700,50\u00a0€" in html
    assert "164,50\u00a0€" in html
    assert "reason=AMBIGUOUS" in html
    assert "reason=AMOUNT_MISMATCH" in html
    assert "Filter zurücksetzen" in html
    assert "<progress" in html
