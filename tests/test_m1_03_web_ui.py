"""M1-03 web UI, bilingual formatting, no-JS navigation, anti-N+1, and access boundary tests."""

from __future__ import annotations

from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext

from apps.accounts.models import Account, Membership, MembershipRole, Organization
from apps.demo.services import ensure_demo_baseline_run
from apps.reconciliation.models import Case
from apps.reconciliation.services import execute_and_persist_reconciliation

User = get_user_model()


@pytest.mark.django_db
def test_demo_overview_loads_without_login_and_shows_controls_and_ffm1003() -> None:
    """AT01: clean anonymous visit to /?demo=1 renders 2 matched, 5 review, -4,50 EUR, FFM-1003."""
    ensure_demo_baseline_run()
    client = Client()
    response = client.get("/?demo=1")

    assert response.status_code == 200
    assert "Content-Security-Policy" in response
    assert "default-src 'self'" in response["Content-Security-Policy"]
    assert response["X-Frame-Options"] == "DENY"

    html = response.content.decode("utf-8")
    assert "Demo · Beispieldaten" in html
    assert "DEMO-01 · 07.12.–11.12.2026 · EUR" in html
    assert "2 von 7" in html
    assert "−4,50\u00a0€" in html
    assert "1.696,00\u00a0€" in html
    assert "1.700,50\u00a0€" in html
    assert "164,50\u00a0€" in html
    assert "169.600\u00a0Cent" in html
    assert "170.050\u00a0Cent" in html
    assert "−450\u00a0Cent" in html
    assert "16.450\u00a0Cent" in html
    # Default selection is FFM-1003 showing both source rows B-003 and H-003.
    assert "FFM-1003" in html
    assert "B-003" in html
    assert "H-003" in html
    assert "245,50\u00a0€" in html
    assert "250,00\u00a0€" in html


@pytest.mark.django_db
def test_ffm1006_detail_shows_three_source_rows_without_double_counting() -> None:
    """M1 acceptance card: FFM-1006 exposes B-005, B-006, H-005 with 0,00 EUR delta."""
    run = ensure_demo_baseline_run().run
    c1006 = Case.objects.get(run=run, reference="FFM-1006")
    client = Client()

    # Inline side-panel selection
    resp_inline = client.get("/?demo=1&case=FFM-1006")
    assert resp_inline.status_code == 200
    inline_html = resp_inline.content.decode("utf-8")
    assert "Zwei Bankbuchungen, ein Eintrag im Hauptbuch. Bitte einzeln prüfen." in inline_html
    assert "B-005" in inline_html
    assert "B-006" in inline_html
    assert "H-005" in inline_html
    assert "−35,00\u00a0€" in inline_html
    assert "−70,00\u00a0€" in inline_html
    assert "−140,00" not in inline_html

    # Standalone / mobile detail page preserves filter & focus params in back link
    resp_standalone = client.get(
        f"/demo/cases/{c1006.id}/?demo=1&tab=all&q=FFM-1006&sort=-reference"
    )
    assert resp_standalone.status_code == 200
    standalone_html = resp_standalone.content.decode("utf-8")
    assert "Zurück zum Abgleich" in standalone_html
    assert "tab=all" in standalone_html
    assert "q=FFM-1006" in standalone_html
    assert "sort=-reference" in standalone_html
    assert "focus=FFM-1006" in standalone_html
    assert "B-005" in standalone_html
    assert "B-006" in standalone_html
    assert "H-005" in standalone_html


@pytest.mark.django_db
def test_tabs_search_reason_filter_and_empty_filter_state_work_without_js() -> None:
    """AT08 & 03: tabs, search, reason filter, and empty filtered message work server-side."""
    ensure_demo_baseline_run()
    client = Client()

    # All tab shows all 7 cases including matched FFM-1001 & FFM-1002
    resp_all = client.get("/?demo=1&tab=all")
    html_all = resp_all.content.decode("utf-8")
    assert "FFM-1001" in html_all
    assert "FFM-1002" in html_all
    assert "7 von 7 Vorgängen" in html_all

    # Reason filter AMBIGUOUS narrows to FFM-1006 only
    resp_ambig = client.get("/?demo=1&reason=AMBIGUOUS")
    html_ambig = resp_ambig.content.decode("utf-8")
    assert "FFM-1006" in html_ambig
    assert "1 von 7 Vorgängen" in html_ambig

    # Empty search result must say "Keine Treffer. Filter zurücksetzen", NEVER "all match"
    resp_empty = client.get("/?demo=1&q=ZZZ-9999")
    html_empty = resp_empty.content.decode("utf-8")
    assert "Keine Treffer. Filter zurücksetzen" in html_empty
    assert "Alle Buchungen stimmen überein" not in html_empty


@pytest.mark.django_db
def test_english_language_switch_formats_currency_and_preserves_state() -> None:
    """AT16: EN view formats €1,696.00 / −€4.50 and preserves active filter params."""
    ensure_demo_baseline_run()
    client = Client()

    resp_en = client.get("/?demo=1&lang=en&tab=all&case=FFM-1006")
    assert resp_en.status_code == 200
    html_en = resp_en.content.decode("utf-8")
    assert 'lang="en"' in html_en
    assert "Reconciliation" in html_en
    assert "Demo · Sample data" in html_en
    assert "€1,696.00" in html_en
    assert "€1,700.50" in html_en
    assert "−€4.50" in html_en
    assert "€164.50" in html_en
    assert "Two bank entries and one ledger entry. Review each separately." in html_en


@pytest.mark.django_db
def test_staff_route_and_cross_org_case_id_are_strictly_blocked() -> None:
    """AT09: anonymous visitor cannot open /workspace/ or read a private org's Case UUID."""
    ensure_demo_baseline_run()
    client = Client()

    # Anonymous redirected to login on staff route
    resp_anon = client.get("/workspace/")
    assert resp_anon.status_code == 302
    assert "/admin/login/" in resp_anon["Location"]

    # Authenticated user without membership receives 403
    outsider = User.objects.create_user(username="no_org_user", password="secret")
    client.force_login(outsider)
    assert client.get("/workspace/").status_code == 403

    # Authenticated member sees workspace
    private_org = Organization.objects.create(slug="private-corp", name="Private Corp GmbH")
    private_acc = Account.objects.create(organization=private_org, code="PRIV-01", name="Priv")
    Membership.objects.create(
        user=outsider,
        organization=private_org,
        role=MembershipRole.ANALYST,
        is_active=True,
    )
    assert client.get("/workspace/").status_code == 200

    # Create a real private case and confirm demo detail route returns generic 404 for its UUID
    priv_bank = (
        b"source_id;booking_date;reference;amount;currency\nB-001;11.12.2026;PRIV-1;50,00;EUR\n"
    )
    priv_ledger = (
        b"source_id;booking_date;reference;amount;currency\nH-001;11.12.2026;PRIV-1;40,00;EUR\n"
    )
    priv_run = execute_and_persist_reconciliation(
        organization=private_org,
        account=private_acc,
        period_start=date(2026, 12, 7),
        period_end=date(2026, 12, 11),
        bank_bytes=priv_bank,
        ledger_bytes=priv_ledger,
    ).run
    priv_case = Case.objects.get(run=priv_run, reference="PRIV-1")

    anon_client = Client()
    assert anon_client.get(f"/demo/cases/{priv_case.id}/").status_code == 404


@pytest.mark.django_db
def test_case_list_query_count_does_not_grow_with_page_size() -> None:
    """05 & AT08: listing 25 vs 100 cases executes the exact same constant number of queries."""
    org = Organization.objects.create(slug="perf-demo", name="Perf Demo", is_demo=True)
    account = Account.objects.create(organization=org, code="PERF-01", name="Perf")

    bank_lines = ["source_id;booking_date;reference;amount;currency"]
    ledger_lines = ["source_id;booking_date;reference;amount;currency"]
    for i in range(1, 65):
        bank_lines.append(f"B-{i:04d};11.12.2026;PERF-{i:03d};100,00;EUR")
        ledger_lines.append(f"H-{i:04d};11.12.2026;PERF-{i:03d};99,00;EUR")

    execute_and_persist_reconciliation(
        organization=org,
        account=account,
        period_start=date(2026, 12, 7),
        period_end=date(2026, 12, 11),
        bank_bytes="\n".join(bank_lines).encode("utf-8"),
        ledger_bytes="\n".join(ledger_lines).encode("utf-8"),
        is_demo_baseline=True,
    )

    client = Client()
    with CaptureQueriesContext(connection) as ctx_25:
        r25 = client.get("/?demo=1&page_size=25")
    with CaptureQueriesContext(connection) as ctx_100:
        r100 = client.get("/?demo=1&page_size=100")

    assert r25.status_code == 200
    assert r100.status_code == 200
    assert len(ctx_25) == len(ctx_100)
    assert len(ctx_25) <= 6
