"""M3-03 tests: bilingual DE/EN parity across all 6 screens, session-expired UX, and edge states."""

from __future__ import annotations

from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.test import Client

from apps.accounts.models import Account, Membership, MembershipRole, Organization
from apps.demo.services import ensure_demo_baseline_run
from apps.reconciliation.models import Case
from apps.reconciliation.services import execute_and_persist_reconciliation
from apps.web.i18n import TRANSLATIONS

User = get_user_model()


def test_translation_keys_match_exactly_between_de_and_en() -> None:
    """Every translation key must exist in both DE and EN with non-empty values."""
    de_keys = set(TRANSLATIONS["de"].keys())
    en_keys = set(TRANSLATIONS["en"].keys())
    assert de_keys == en_keys
    for lang in ("de", "en"):
        for key, val in TRANSLATIONS[lang].items():
            assert val.strip() != "", f"Empty translation value for {lang}.{key}"


@pytest.mark.django_db
def test_all_six_screens_render_cleanly_in_de_and_en() -> None:
    """AT16: Layar A-F + Swagger UI + Login render 200 in DE and EN with matching html lang."""
    run = ensure_demo_baseline_run().run
    c1006 = Case.objects.get(run=run, reference="FFM-1006")
    client = Client()

    routes = [
        "/?demo=1",
        f"/demo/cases/{c1006.id}/?demo=1",
        "/importe/?demo=1",
        "/ergebnis/?demo=1",
        "/nachweise/",
        "/api/",
        "/api/docs/",
        "/login/",
    ]
    for route in routes:
        sep = "&" if "?" in route else "?"
        for lang in ("de", "en"):
            resp = client.get(f"{route}{sep}lang={lang}")
            assert resp.status_code == 200, f"Failed {route} ({lang})"
            html = resp.content.decode("utf-8")
            assert f'<html lang="{lang}">' in html
            assert "Content-Security-Policy" in resp


@pytest.mark.django_db
def test_session_expired_notice_open_redirect_guard_and_all_matched_state() -> None:
    """03 forgotten states: session expired message, safe redirect guard, and all-matched state."""
    client = Client()

    # Session expired redirect to /login/?next=/abgleich/ displays safe bilingual notice
    resp_de = client.get("/login/?next=/abgleich/&lang=de")
    assert "Sitzung abgelaufen. Erneut anmelden." in resp_de.content.decode("utf-8")

    resp_en = client.get("/login/?next=/abgleich/&lang=en")
    assert "Session expired. Sign in again." in resp_en.content.decode("utf-8")

    # External redirect host in ?next= is neutralized to /abgleich/
    evil_next = client.get("/login/?next=https://evil.example/phish")
    html_evil = evil_next.content.decode("utf-8")
    assert 'value="/abgleich/"' in html_evil
    assert "evil.example" not in html_evil

    # All-matched run renders "Alle Buchungen stimmen überein" (DE) / "All entries match" (EN)
    org = Organization.objects.create(slug="org-match", name="Perfect Org")
    acc = Account.objects.create(organization=org, code="PERF-01", name="Perfect EUR")
    user = User.objects.create_user(username="perf_user", password="pw")
    Membership.objects.create(user=user, organization=org, role=MembershipRole.ANALYST)

    perfect_bank = (
        b"source_id;booking_date;reference;amount;currency\nB-001;11.12.2026;OK-1;100,00;EUR\n"
    )
    perfect_ledger = (
        b"source_id;booking_date;reference;amount;currency\nH-001;11.12.2026;OK-1;100,00;EUR\n"
    )
    run = execute_and_persist_reconciliation(
        organization=org,
        account=acc,
        period_start=date(2026, 12, 7),
        period_end=date(2026, 12, 11),
        bank_bytes=perfect_bank,
        ledger_bytes=perfect_ledger,
        owner=user,
    ).run

    client.force_login(user)
    assert "Alle Buchungen stimmen überein" in client.get(f"/abgleich/{run.id}/").content.decode(
        "utf-8"
    )
    assert "All entries match" in client.get(f"/abgleich/{run.id}/?lang=en").content.decode("utf-8")
