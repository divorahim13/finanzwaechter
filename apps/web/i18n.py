"""Consistent DE/EN bilingual glossary and case explanations (03 - UI UX dan bahasa)."""

from __future__ import annotations

from apps.reconciliation.models import Case, CaseReason
from apps.reporting.services import format_booking_date, format_cents_integer, format_eur_cents

SUPPORTED_LANGS: frozenset[str] = frozenset({"de", "en"})

TRANSLATIONS: dict[str, dict[str, str]] = {
    "de": {
        "brand_name": "FinanzWächter",
        "skip_to_content": "Zum Hauptinhalt springen",
        "nav_reconciliation": "Abgleich",
        "nav_demo_badge": "Demo · Beispieldaten",
        "nav_milestone_note": "M1 · Lokal",
        "page_title": "Buchungsabgleich",
        "kpi_matched": "Abgeglichen",
        "kpi_matched_of": "von",
        "kpi_review": "Zu prüfen",
        "kpi_net_delta": "Nettodifferenz",
        "offsetting_warning": "Gegenläufige Beträge können sich aufheben.",
        "control_toggle": "Rechenkontrolle & Herkunft (Regel FW-1)",
        "control_bank_total": "Summe Bank",
        "control_ledger_total": "Summe Hauptbuch",
        "control_net_delta": "Nettodifferenz (Bank − Hauptbuch)",
        "control_abs_delta": "Summe absoluter Abweichungen",
        "control_abs_note": "Zeigt das Abweichungsvolumen, keinen finanziellen Verlust.",
        "control_rows": "Eindeutige Quellzeilen",
        "control_duplicates": "Duplikate erkannt",
        "control_duration": "Pandas-Berechnungsdauer",
        "control_rule": "Regelversion & Profil",
        "control_status_ok": "Kontrolle bestanden",
        "tab_review": "Zu prüfen",
        "tab_all": "Alle",
        "filter_reason_label": "Grund",
        "filter_reason_all": "Alle Gründe",
        "search_label": "Referenz suchen",
        "search_placeholder": "z. B. FFM-1006",
        "search_submit": "Suchen",
        "filter_reset": "Filter zurücksetzen",
        "col_reference": "Referenz",
        "col_status": "Status",
        "col_difference": "Differenz",
        "empty_filtered_title": "Keine Treffer. Filter zurücksetzen",
        "empty_filtered_body": "Für die aktuelle Auswahl wurden keine Vorgänge gefunden.",
        "empty_all_matched": "Alle Buchungen stimmen überein",
        "empty_no_run": "Noch kein Abgleich vorhanden",
        "empty_no_run_hint": (
            "Führen Sie lokal „manage.py seed_demo“ aus, um die Beispieldaten zu berechnen."
        ),
        "showing_prefix": "von",
        "showing_suffix": "Vorgängen",
        "filtered_label": "gefiltert",
        "detail_bank": "Bank",
        "detail_ledger": "Hauptbuch",
        "detail_diff_formula": "Bank − Hauptbuch",
        "detail_difference": "Differenz",
        "detail_source_rows": "Quellzeilen (Originaldaten)",
        "detail_row_label": "Zeile",
        "detail_no_entry": "Kein Eintrag",
        "detail_secondary_date": "Zusätzlich: Buchungstag weicht ab",
        "detail_back": "Zurück zum Abgleich",
        "detail_open_standalone": "Einzelansicht öffnen",
        "detail_copy_ref": "Referenz kopieren",
        "detail_copied": "Referenz kopiert",
        "detail_m1_scope_note": (
            "Keine Änderung der Originaldaten. Prüfaktionen (Prüfung starten/abschließen), "
            "CSV-Import, CSV-Export und REST-API folgen in Meilenstein 2 und 3."
        ),
        "detail_select_prompt": "Wählen Sie einen Vorgang aus der Liste aus.",
        "sort_label": "Sortierung",
        "sort_ref_asc": "Referenz A–Z",
        "sort_ref_desc": "Referenz Z–A",
        "sort_delta_asc": "Differenz aufsteigend",
        "sort_delta_desc": "Differenz absteigend",
        "pagination_prev": "Zurück",
        "pagination_next": "Weiter",
        "pagination_page": "Seite",
        "footer_synthetic_notice": (
            "Synthetische Beispieldaten (Mainblick Demo · DEMO-01). "
            "Keine Verbindung zu realen Bankkonten."
        ),
        "menu_toggle": "Navigation umschalten",
        "reason_MATCHED": "Abgeglichen",
        "reason_AMOUNT_MISMATCH": "Betrag abweichend",
        "reason_BANK_ONLY": "Nur Bank",
        "reason_LEDGER_ONLY": "Nur Hauptbuch",
        "reason_AMBIGUOUS": "Mehrdeutig",
        "reason_DATE_MISMATCH": "Datum abweichend",
        "staff_forbidden_title": "Zugriff verweigert",
        "staff_forbidden_body": (
            "Für diesen internen Bereich ist eine aktive Organisationsmitgliedschaft erforderlich."
        ),
    },
    "en": {
        "brand_name": "FinanzWächter",
        "skip_to_content": "Skip to main content",
        "nav_reconciliation": "Reconciliation",
        "nav_demo_badge": "Demo · Sample data",
        "nav_milestone_note": "M1 · Local",
        "page_title": "Reconciliation",
        "kpi_matched": "Matched",
        "kpi_matched_of": "of",
        "kpi_review": "Needs review",
        "kpi_net_delta": "Net difference",
        "offsetting_warning": "Offsetting amounts can cancel each other out.",
        "control_toggle": "Control totals & provenance (Rule FW-1)",
        "control_bank_total": "Bank total",
        "control_ledger_total": "General ledger total",
        "control_net_delta": "Net difference (Bank − Ledger)",
        "control_abs_delta": "Sum of absolute differences",
        "control_abs_note": "Shows discrepancy volume, not financial loss.",
        "control_rows": "Unique source rows",
        "control_duplicates": "Duplicates detected",
        "control_duration": "Pandas compute duration",
        "control_rule": "Rule version & profile",
        "control_status_ok": "Control passed",
        "tab_review": "Needs review",
        "tab_all": "All",
        "filter_reason_label": "Reason",
        "filter_reason_all": "All reasons",
        "search_label": "Search reference",
        "search_placeholder": "e.g. FFM-1006",
        "search_submit": "Search",
        "filter_reset": "Clear filters",
        "col_reference": "Reference",
        "col_status": "Status",
        "col_difference": "Difference",
        "empty_filtered_title": "No results. Clear filters",
        "empty_filtered_body": "No cases match the active filter selection.",
        "empty_all_matched": "All entries match",
        "empty_no_run": "No reconciliation yet",
        "empty_no_run_hint": (
            "Run 'manage.py seed_demo' locally to compute the synthetic sample dataset."
        ),
        "showing_prefix": "of",
        "showing_suffix": "cases",
        "filtered_label": "filtered",
        "detail_bank": "Bank",
        "detail_ledger": "General ledger",
        "detail_diff_formula": "Bank − General ledger",
        "detail_difference": "Difference",
        "detail_source_rows": "Source rows (original entries)",
        "detail_row_label": "Row",
        "detail_no_entry": "No entry",
        "detail_secondary_date": "Also: booking date differs",
        "detail_back": "Back to reconciliation",
        "detail_open_standalone": "Open full view",
        "detail_copy_ref": "Copy reference",
        "detail_copied": "Reference copied",
        "detail_m1_scope_note": (
            "Original data remains unchanged. Review actions (start/close review), "
            "CSV import, CSV export, and REST API follow in Milestones 2 and 3."
        ),
        "detail_select_prompt": "Select a case from the list to inspect its source rows.",
        "sort_label": "Sort",
        "sort_ref_asc": "Reference A–Z",
        "sort_ref_desc": "Reference Z–A",
        "sort_delta_asc": "Difference ascending",
        "sort_delta_desc": "Difference descending",
        "pagination_prev": "Previous",
        "pagination_next": "Next",
        "pagination_page": "Page",
        "footer_synthetic_notice": (
            "Synthetic sample data (Mainblick Demo · DEMO-01). No connection to real bank accounts."
        ),
        "menu_toggle": "Toggle navigation",
        "reason_MATCHED": "Matched",
        "reason_AMOUNT_MISMATCH": "Amount mismatch",
        "reason_BANK_ONLY": "Bank only",
        "reason_LEDGER_ONLY": "Ledger only",
        "reason_AMBIGUOUS": "Ambiguous",
        "reason_DATE_MISMATCH": "Date mismatch",
        "staff_forbidden_title": "Access denied",
        "staff_forbidden_body": (
            "An active organization membership is required for this internal area."
        ),
    },
}


def resolve_lang(raw_lang: str | None) -> str:
    """Resolve UI language (DE default, EN optional)."""
    if raw_lang and raw_lang.lower() in SUPPORTED_LANGS:
        return raw_lang.lower()
    return "de"


def reason_label(reason: str, lang: str) -> str:
    return TRANSLATIONS[lang].get(f"reason_{reason}", reason)


def build_case_explanation(case: Case, lang: str) -> str:
    """Generate clear, factual explanation for why a case matched or requires human review."""
    if case.reason == CaseReason.AMBIGUOUS:
        if case.bank_row_count == 2 and case.ledger_row_count == 1:
            if lang == "de":
                return "Zwei Bankbuchungen, ein Eintrag im Hauptbuch. Bitte einzeln prüfen."
            return "Two bank entries and one ledger entry. Review each separately."
        if lang == "de":
            return (
                f"{case.bank_row_count} Bankbuchung(en) und {case.ledger_row_count} "
                "Hauptbucheintrag/-einträge für dieselbe Referenz. "
                "Eine automatische Zuordnung ist nicht zulässig."
            )
        return (
            f"{case.bank_row_count} bank entry/entries and {case.ledger_row_count} "
            "ledger entry/entries share this reference. Automatic pairing is not permitted."
        )

    if case.reason == CaseReason.AMOUNT_MISMATCH:
        delta_eur = format_eur_cents(case.delta_cents, lang, signed=True)
        delta_c = format_cents_integer(case.delta_cents, lang, signed=True)
        if lang == "de":
            base = f"Betrag in Bank und Hauptbuch weicht um {delta_eur} ({delta_c}) ab."
            if case.has_date_mismatch:
                base += " Zusätzlich weicht das Buchungsdatum ab."
            return base
        base = f"Bank and general ledger amounts differ by {delta_eur} ({delta_c})."
        if case.has_date_mismatch:
            base += " Booking dates also differ."
        return base

    if case.reason == CaseReason.BANK_ONLY:
        if lang == "de":
            return "Nur in der Bankliste vorhanden. Gegenposten im Hauptbuch fehlt."
        return "Present only in the bank statement. Matching general ledger entry is missing."

    if case.reason == CaseReason.LEDGER_ONLY:
        if lang == "de":
            return "Nur im Hauptbuch vorhanden. Gegenposten in der Bankliste fehlt."
        return "Present only in the general ledger. Matching bank statement entry is missing."

    if case.reason == CaseReason.DATE_MISMATCH:
        b_dt = format_booking_date(case.bank_booking_date, lang)
        l_dt = format_booking_date(case.ledger_booking_date, lang)
        if lang == "de":
            return (
                f"Beträge stimmen überein, aber die Buchungstage weichen ab "
                f"(Bank: {b_dt}, Hauptbuch: {l_dt}; Toleranz 0 Tage)."
            )
        return (
            f"Amounts match, but booking dates differ "
            f"(Bank: {b_dt}, General ledger: {l_dt}; zero-day tolerance)."
        )

    if lang == "de":
        return "Eindeutige 1:1-Zuordnung mit identischem Betrag und Buchungstag."
    return "Unambiguous 1-to-1 match with identical amount and booking date."
