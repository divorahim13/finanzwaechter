"""Truthful, versioned security evidence seeding and retrieval for F01-F08 (AT15)."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.utils import timezone

from apps.reporting.models import EvidencePriority, EvidenceStatus, SecurityEvidence

CURRENT_EVIDENCE_REVISION = "m4-ci-verified"

BASELINE_CONTROLS: tuple[dict[str, Any], ...] = (
    {
        "control_id": "F01",
        "priority": EvidencePriority.CRITICAL,
        "category": "Backend",
        "status": EvidenceStatus.VERIFIED,
        "automated_tested": True,
        "manual_verified": False,
        "is_exercise": True,
        "title_de": "Mandantentrennung & Demo-Isolation",
        "title_en": "Organization Isolation & Demo Separation",
        "summary_de": (
            "Alle Listen, Detailansichten, Importe, Prüfungen, API-Endpunkte und Exporte prüfen "
            "aktive Organisationsmitgliedschaft und Elternobjekt. Demo-Sitzungen bleiben isoliert."
        ),
        "summary_en": (
            "All lists, detail views, imports, reviews, API endpoints, and exports enforce active "
            "organization membership and parent scoping. Visitor demo sessions stay isolated."
        ),
        "evidence_de": (
            "Übung / Regressionstest (AT09, AT11, AT14): Zwei-Organisations-Matrix, generische "
            "404-Antworten auf fremde UUIDs und getrennte Demo-Sitzungen automatisiert verifiziert."
        ),
        "evidence_en": (
            "Exercise / regression suite (AT09, AT11, AT14): Two-organization matrix, generic "
            "404 on cross-org UUIDs, and isolated demo sessions verified automatically."
        ),
        "test_references": (
            "AT09, AT11, AT14 · test_m1_01, test_m1_03, test_m2_01, test_m2_02, test_m3_01"
        ),
    },
    {
        "control_id": "F02",
        "priority": EvidencePriority.HIGH,
        "category": "Backend",
        "status": EvidenceStatus.VERIFIED,
        "automated_tested": True,
        "manual_verified": False,
        "is_exercise": True,
        "title_de": "Sitzungsschutz, CSRF & Deploy-Härtung",
        "title_en": "Session Protection, CSRF & Deploy Hardening",
        "summary_de": (
            "Django-Sitzungen mit HttpOnly/SameSite-Cookies, verpflichtender CSRF-Prüfung bei "
            "allen Schreibaktionen, POST-Logout und geprüfter Produktionskonfiguration."
        ),
        "summary_en": (
            "Django sessions with HttpOnly/SameSite cookies, mandatory CSRF validation on all "
            "mutations, POST logout, and verified production settings."
        ),
        "evidence_de": (
            "Übung / Konfigurationsprüfung (AT10, AT14, AT17): POST ohne CSRF-Token liefert 403; "
            "manage.py check --deploy meldet 0 Warnungen lokal und in GitHub Actions CI "
            "(#49376543174). Öffentliche TLS/HSTS-Prüfung (AT18) offen bis zum öffentlichen Deploy."
        ),
        "evidence_en": (
            "Exercise / config check (AT10, AT14, AT17): POST without CSRF returns 403; "
            "manage.py check --deploy reports 0 warnings locally and in GitHub Actions CI "
            "(#49376543174). Public TLS/HSTS check (AT18) remains open until public deployment."
        ),
        "test_references": (
            "AT10, AT14, AT17 · test_m2_02, test_m3_01, manage.py check --deploy (AT18 open)"
        ),
    },
    {
        "control_id": "F03",
        "priority": EvidencePriority.HIGH,
        "category": "Frontend",
        "status": EvidenceStatus.VERIFIED,
        "automated_tested": True,
        "manual_verified": False,
        "is_exercise": True,
        "title_de": "Ausgabe-Escaping, strikte CSP & Debug-Schutz",
        "title_en": "Output Escaping, Strict CSP & Debug Protection",
        "summary_de": (
            "Freitextnotizen werden ausschließlich als Text gerendert (Django-Escaping und "
            "DOM textContent). Selbst gehostete Assets ohne unsafe-inline, X-Frame-Options: DENY."
        ),
        "summary_en": (
            "Free-text notes render strictly as plain text (Django autoescape & DOM textContent). "
            "Self-hosted assets without unsafe-inline and X-Frame-Options: DENY."
        ),
        "evidence_de": (
            "Übung / Regressionstest (AT09, AT15): Skript-Tags in Notizen werden maskiert; "
            "CSP default-src 'self' auf HTML & Swagger UI aktiv; keine externen CDN-Anfragen."
        ),
        "evidence_en": (
            "Exercise / regression test (AT09, AT15): Script tags in notes are escaped; "
            "CSP default-src 'self' active on HTML & Swagger UI; zero external CDN requests."
        ),
        "test_references": "AT09, AT13, AT15 · test_m1_03, test_m2_02, test_m3_01, Playwright QA",
    },
    {
        "control_id": "F04",
        "priority": EvidencePriority.HIGH,
        "category": "Data",
        "status": EvidenceStatus.VERIFIED,
        "automated_tested": True,
        "manual_verified": False,
        "is_exercise": True,
        "title_de": "Strukturierter CSV-Export ohne Freitext (Übungskarte F04)",
        "title_en": "Structured CSV Export Excluding Free Text (Exercise Card F04)",
        "summary_de": (
            "Exakt 11 kontrollierte Spalten (IDs, Referenz, Statuscodes, Cent-Ganzzahlen, "
            "UTC-Zeitstempel). Notizen, Namen und Dateinamen werden vollständig ausgeschlossen."
        ),
        "summary_en": (
            "Exactly 11 structured columns (server IDs, validated reference, controlled codes, "
            "integer cents, UTC timestamp). Notes, actor names, and filenames are excluded."
        ),
        "evidence_de": (
            "Übungskarte F04 (AT12): Notizen mit =CMD und =HYPERLINK erscheinen nicht im Export; "
            "FFM-1003 (−450 Cent) und FFM-1006 (−7000/−7000/0 Cent) geprüft. Manuelle Prüfung in "
            "Excel/LibreOffice noch offen."
        ),
        "evidence_en": (
            "Exercise card F04 (AT12): Notes containing =CMD and =HYPERLINK never enter CSV; "
            "FFM-1003 (−450 cents) and FFM-1006 (−7000/−7000/0 cents) verified. Manual check in "
            "Excel/LibreOffice still open."
        ),
        "test_references": "AT12 · test_m2_03_export_and_details.py, test_m3_02_evidence.py",
    },
    {
        "control_id": "F05",
        "priority": EvidencePriority.HIGH,
        "category": "Backend",
        "status": EvidenceStatus.VERIFIED,
        "automated_tested": True,
        "manual_verified": False,
        "is_exercise": True,
        "title_de": "Parametrisierte ORM-Abfragen & Sortier-Whitelist",
        "title_en": "Parameterized ORM Queries & Sort Allowlist",
        "summary_de": (
            "Keine zusammengesetzten SQL-Zeichenketten. Filter, Sortierung und Seitengrößen werden "
            "strikt gegen Allowlists geprüft; Organisationsumfang wird immer zuerst angewendet."
        ),
        "summary_en": (
            "Zero raw SQL interpolation. Filters, sort fields, and page sizes validate strictly "
            "against allowlists; organization scoping always runs first."
        ),
        "evidence_de": (
            "Übung / Vertragstest (AT08, AT13, AT15): Ungültige Sortierung (DROP_TABLE) und "
            "Seitengröße (500) liefern 400; konstante Abfrageanzahl bei 25 vs. 100 Fällen."
        ),
        "evidence_en": (
            "Exercise / contract test (AT08, AT13, AT15): Invalid sort (DROP_TABLE) and page_size "
            "(500) return 400; constant O(1) query count confirmed on 25 vs. 100 cases."
        ),
        "test_references": "AT08, AT13, AT15 · test_m1_03, test_m3_01, test_m3_02",
    },
    {
        "control_id": "F06",
        "priority": EvidencePriority.HIGH,
        "category": "Operations",
        "status": EvidenceStatus.IMPLEMENTED,
        "automated_tested": True,
        "manual_verified": False,
        "is_exercise": True,
        "title_de": "Größen-, Zeilen- & Anfragelimits (App-Schicht)",
        "title_en": "Size, Row & Rate Limits (Application Layer)",
        "summary_de": (
            "Dateilimit 5 MiB, max. 10.000 Zeilen, Upload nur für interne Analysten, "
            "DRF-Throttling und Demo-Sitzungslimit (30 Aktionen)."
        ),
        "summary_en": (
            "5 MiB file ceiling, max 10,000 rows, staff-analyst-only uploads, DRF rate "
            "throttling, and 30-action demo session quota."
        ),
        "evidence_de": (
            "App-Schicht verifiziert (AT04, AT19): 5 MiB + 1 Byte & 10.001 Zeilen blockiert; "
            "DRF-Throttling (429 + Retry-After + Erholung) getestet; 10.000 Zeilen/Seite Median "
            "6,73 s / Max 6,89 s (≤ 10 s), Peak-RAM 159 MiB. Edge-WAF offen bis zum Public-Deploy."
        ),
        "evidence_en": (
            "App layer verified (AT04, AT19): 5 MiB + 1 byte & 10,001 rows blocked; DRF 429 "
            "throttling + Retry-After + recovery verified; 10,000 rows/side median 6.73 s / "
            "worst 6.89 s (≤ 10 s), peak RAM 159 MiB. Edge WAF remains open until public deploy."
        ),
        "test_references": (
            "AT04, AT19 · test_m1_02, test_m2_01, test_m4_01_ops.py, 10k-row PG16 benchmark"
        ),
    },
    {
        "control_id": "F07",
        "priority": EvidencePriority.HIGH,
        "category": "Operations",
        "status": EvidenceStatus.REMEDIATED,
        "automated_tested": True,
        "manual_verified": False,
        "is_exercise": False,
        "title_de": "Abhängigkeitsaudit & behobene Paket-CVEs (Realer Befund)",
        "title_en": "Dependency Audit & Remediated Package CVEs (Observed Finding)",
        "summary_de": (
            "Gesperrte Abhängigkeiten (uv.lock), automatisiertes pip-audit und Bandit SAST "
            "sowie minimale CI-Workflow-Rechte (contents: read)."
        ),
        "summary_en": (
            "Locked dependencies (uv.lock), automated pip-audit and Bandit SAST checks, and "
            "minimal CI workflow permissions (contents: read)."
        ),
        "evidence_de": (
            "Realer Befund am 15.12.2026 (M1-01): pip-audit meldete 7 Schwachstellen in "
            "djangorestframework 3.16.1 (PYSEC-2026-3827/3828, CVE-2026-114136–114138) und "
            "pytest 8.4.2 (PYSEC-2026-1845). Aktualisiert auf DRF 3.18.3 und pytest 9.2.0; "
            "GitHub Actions CI (#49376543174, Ubuntu + PostgreSQL 16) grün: 0 CVEs, 0 Bandit M/H."
        ),
        "evidence_en": (
            "Real finding on 2026-12-15 (M1-01): pip-audit flagged 7 vulnerabilities in "
            "djangorestframework 3.16.1 (PYSEC-2026-3827/3828, CVE-2026-114136–114138) and "
            "pytest 8.4.2 (PYSEC-2026-1845). Upgraded to DRF 3.18.3 and pytest 9.2.0; "
            "GitHub Actions CI (#49376543174, Ubuntu + PostgreSQL 16) green: 0 CVEs, 0 Bandit M/H."
        ),
        "test_references": (
            "AT17, AT20 · GitHub Actions CI #49376543174, uv.lock, pip-audit, bandit, pg_dump drill"
        ),
    },
    {
        "control_id": "F08",
        "priority": EvidencePriority.CRITICAL,
        "category": "Backend",
        "status": EvidenceStatus.VERIFIED,
        "automated_tested": True,
        "manual_verified": False,
        "is_exercise": True,
        "title_de": "Vier-Augen-Prinzip, Optimistic Locking & Audit-Historie",
        "title_en": "Four-Eyes Separation, Optimistic Locking & Audit Trail",
        "summary_de": (
            "Eröffner kann eigenen Fall nicht schließen; gleichzeitige Änderungen liefern 409 "
            "ohne Entwurfsverlust; 24-Stunden-Idempotenz; ReviewEvent ist append-only."
        ),
        "summary_en": (
            "Case opener cannot close their own case; concurrent updates return 409 while "
            "preserving drafts; 24-hour idempotency keys; ReviewEvent is append-only."
        ),
        "evidence_de": (
            "Übung / Konkurrenztest (AT10, AT11, AT14): Selbstabschluss und Rollenwechsel-Umgehung "
            "mit 403 blockiert; veraltete Version liefert 409; Wiederholung mit gleichem Schlüssel "
            "erzeugt kein doppeltes Ereignis."
        ),
        "evidence_en": (
            "Exercise / concurrency test (AT10, AT11, AT14): Self-close and role-switch bypass "
            "blocked (403); stale version returns 409; idempotent replay creates no duplicate."
        ),
        "test_references": "AT10, AT11, AT14 · test_m2_02_reviews_and_demo.py, test_m3_01_api.py",
    },
)


def ensure_security_evidence_records(
    revision: str = CURRENT_EVIDENCE_REVISION,
) -> list[SecurityEvidence]:
    """Upsert the 8 sanitized public control records for the given revision."""
    now = timezone.now()
    records: list[SecurityEvidence] = []
    for item in BASELINE_CONTROLS:
        obj, _ = SecurityEvidence.objects.update_or_create(
            control_id=item["control_id"],
            release_revision=revision,
            defaults={
                "priority": item["priority"],
                "category": item["category"],
                "status": item["status"],
                "automated_tested": item["automated_tested"],
                "manual_verified": item["manual_verified"],
                "is_exercise": item["is_exercise"],
                "title_de": item["title_de"],
                "title_en": item["title_en"],
                "summary_de": item["summary_de"],
                "summary_en": item["summary_en"],
                "evidence_de": item["evidence_de"],
                "evidence_en": item["evidence_en"],
                "test_references": item["test_references"],
                "verified_at": now,
                "is_public": True,
            },
        )
        records.append(obj)
    return records


def get_public_security_evidence(
    revision: str | None = None,
) -> list[SecurityEvidence]:
    """Return ONLY sanitized public security evidence records for the active revision."""
    target_rev = str(
        revision or getattr(settings, "FW_EVIDENCE_REVISION", CURRENT_EVIDENCE_REVISION)
    )
    qs = list(
        SecurityEvidence.objects.filter(
            is_public=True,
            release_revision=target_rev,
        ).order_by("control_id")
    )
    if not qs:
        return ensure_security_evidence_records(target_rev)
    return qs
