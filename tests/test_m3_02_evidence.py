"""M3-02 tests: public Nachweise register, 8 controls F01-F08, honesty rules, private isolation."""

from __future__ import annotations

import pytest
from django.test import Client

from apps.demo.services import ensure_demo_baseline_run
from apps.reporting.evidence import CURRENT_EVIDENCE_REVISION, ensure_security_evidence_records
from apps.reporting.export import F04_EXPORT_COLUMNS
from apps.reporting.models import EvidencePriority, EvidenceStatus, SecurityEvidence


@pytest.mark.django_db
def test_at15_nachweise_shows_all_eight_controls_with_truthful_labels_and_f04_card() -> None:
    """AT15: F01-F08 visible, F07 observed remediation vs exercises, all 11 F04 columns shown."""
    ensure_demo_baseline_run()
    records = ensure_security_evidence_records()
    assert len(records) == 8

    # Only genuinely observed finding (F07 pip-audit CVE remediation) uses REMEDIATED ("Behoben").
    remediated = [r for r in records if r.status == EvidenceStatus.REMEDIATED]
    assert [r.control_id for r in remediated] == ["F07"]
    assert remediated[0].is_exercise is False

    # F04 must remain honestly labeled as an exercise with manual spreadsheet check open.
    f04 = next(r for r in records if r.control_id == "F04")
    assert f04.is_exercise is True
    assert f04.manual_verified is False

    # Add a PRIVATE security finding and verify it NEVER appears on public /nachweise/!
    SecurityEvidence.objects.create(
        control_id="PRIV-99",
        priority=EvidencePriority.CRITICAL,
        category="Internal",
        status=EvidenceStatus.PLANNED,
        title_de="INTERNAL SECRET FINDING",
        title_en="INTERNAL SECRET FINDING",
        summary_de="Must never appear publicly.",
        summary_en="Must never appear publicly.",
        evidence_de="secret-stack-trace-token",
        evidence_en="secret-stack-trace-token",
        test_references="internal",
        release_revision=CURRENT_EVIDENCE_REVISION,
        is_public=False,
    )

    client = Client()
    resp_de = client.get("/nachweise/?from_case=FFM-1006")
    assert resp_de.status_code == 200
    html_de = resp_de.content.decode("utf-8")
    for cid in ("F01", "F02", "F03", "F04", "F05", "F06", "F07", "F08"):
        assert cid in html_de
    for col in F04_EXPORT_COLUMNS:
        assert col in html_de
    assert "Behoben" in html_de
    assert "Realer Befund" in html_de
    assert "Übung / Regression" in html_de
    assert "case=FFM-1006" in html_de
    assert "INTERNAL SECRET FINDING" not in html_de
    assert "secret-stack-trace-token" not in html_de

    # English version renders cleanly with consistent terminology
    resp_en = client.get("/nachweise/?lang=en&from_case=FFM-1003")
    assert resp_en.status_code == 200
    html_en = resp_en.content.decode("utf-8")
    assert "Evidence &amp; Security Register" in html_en
    assert "Observed finding" in html_en
    assert "Exercise / regression" in html_en
    assert "case=FFM-1003" in html_en
