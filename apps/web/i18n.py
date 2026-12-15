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
        "nav_imports": "Importe",
        "nav_run_details": "Ergebnisdetails",
        "nav_evidence": "Nachweise",
        "nav_api": "API",
        "nav_demo_badge": "Demo · Beispieldaten",
        "nav_milestone_note": "M2 · Lokal",
        "nav_login": "Anmelden",
        "nav_logout": "Abmelden",
        "nav_staff_badge": "Intern",
        "btn_new_reconciliation": "Neu abgleichen",
        "btn_export_csv": "CSV exportieren",
        "import_title": "CSV-Importe (Profil DE-1)",
        "import_subtitle": (
            "Laden Sie eine Bank- und eine Hauptbuch-CSV für ein Konto und maximal 31 Tage hoch."
        ),
        "import_demo_notice_title": "Demo-Modus · Fester Beispieldatensatz",
        "import_demo_notice_body": (
            "Im öffentlichen Demo-Modus sind freie Datei-Uploads deaktiviert. "
            "Sie können die synthetischen Beispiel-Dateien herunterladen oder sich als "
            "interner Analyst anmelden, um eigene Prüfläufe zu erstellen."
        ),
        "import_readonly_role_body": (
            "Ihre Rolle erlaubt nur das Lesen bestehender Prüfläufe. "
            "Neue Importe können ausschließlich von Analysten gestartet werden."
        ),
        "import_account_label": "Konto",
        "import_period_start_label": "Zeitraum von",
        "import_period_end_label": "Zeitraum bis",
        "import_bank_file_label": "Bank-CSV (Profil DE-1, max. 5 MiB / 10.000 Zeilen)",
        "import_ledger_file_label": "Hauptbuch-CSV (Profil DE-1, max. 5 MiB / 10.000 Zeilen)",
        "import_submit_preview": "Prüfen und Vorschau erstellen",
        "import_samples_title": "Synthetische Beispieldateien (DE-1)",
        "import_reselect_hint": (
            "Aus Sicherheitsgründen setzt der Browser Dateifelder nach einem Fehler zurück. "
            "Bitte wählen Sie beide CSV-Dateien nach der Korrektur erneut aus."
        ),
        "import_validation_failed": (
            "Import abgelehnt. Bitte korrigieren Sie die gemeldeten Zeilen; "
            "es wurden keine Daten veröffentlicht."
        ),
        "import_preview_title": "Import-Vorschau",
        "import_preview_expires": "Vorschau gültig bis",
        "import_preview_bank_rows": "Bank-Zeilen",
        "import_preview_ledger_rows": "Hauptbuch-Zeilen",
        "import_preview_input": "Eingelesen",
        "import_preview_duplicates": "Duplikate",
        "import_preview_unique": "Eindeutig",
        "import_preview_dup_warning": (
            "Identische Wiederholungen derselben source_id werden einmalig gezählt. "
            "Bitte bestätigen Sie die Duplikat-Bereinigung ausdrücklich."
        ),
        "import_preview_dup_checkbox": (
            "Ich bestätige, dass die erkannten exakten Duplikate einmalig gezählt werden."
        ),
        "import_preview_confirm": "Abgleich starten und Ergebnis veröffentlichen",
        "import_preview_expired_msg": (
            "Diese Vorschau ist nach 30 Minuten abgelaufen. Bitte laden Sie das Paar erneut hoch."
        ),
        "import_preview_conflict_msg": (
            "Dieser Import wird bereits verarbeitet oder wurde bereits bestätigt."
        ),
        "import_recent_runs": "Letzte Läufe Ihrer Organisation",
        "import_open_run": "Ergebnis öffnen",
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
        "chart_panel_title": "Bank vs. Hauptbuch · Vorgangsvergleich",
        "chart_legend_bank": "Bank (Quellsumme)",
        "chart_legend_ledger": "Hauptbuch (Quellsumme)",
        "chart_hint": "Vorgang klicken, um Detail & Quellzeilen rechts zu prüfen.",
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
        "review_state_OPEN": "Offen",
        "review_state_IN_REVIEW": "In Prüfung",
        "review_state_CLOSED": "Abgeschlossen",
        "review_note_label": "Notiz / Begründung (3–500 Zeichen)",
        "review_note_placeholder_1003": "Betrag im Hauptbuch prüfen.",
        "review_note_placeholder_1006": "Belege für beide Buchungen anfordern.",
        "review_note_placeholder_default": "Grund oder nächsten Prüfschritt dokumentieren.",
        "review_start_btn": "Prüfung starten",
        "review_close_btn": "Prüfung abschließen",
        "review_reopen_btn": "Erneut öffnen",
        "review_started_msg": "Prüfung gestartet. Originaldaten unverändert.",
        "review_closed_msg": "Prüfung abgeschlossen. Originaldaten unverändert.",
        "review_reopened_msg": "Prüfung erneut geöffnet. Originaldaten unverändert.",
        "review_version_conflict": "Der Fall wurde geändert. Aktuelle Version laden.",
        "review_reload_latest": "Aktuelle Version laden",
        "review_note_invalid": "Bitte eine Begründung zwischen 3 und 500 Zeichen eingeben.",
        "review_sod_notice": (
            "Vier-Augen-Prinzip: Eine andere Person mit Prüfer-Rolle schließt diesen Fall ab."
        ),
        "review_history_title": "Prüfverlauf",
        "review_history_empty": "Noch keine Prüfaktionen erfasst.",
        "review_closed_separate": "Abgeschlossen",
        "review_no_original_change": "Keine Änderung der Originaldaten.",
        "demo_sim_badge": "Simulation in dieser Sitzung",
        "demo_reset_btn": "Demo zurücksetzen",
        "demo_reset_confirm": "Möchten Sie Ihre Simulationsnotizen in dieser Sitzung zurücksetzen?",
        "demo_reset_done": "Demo-Sitzung zurückgesetzt.",
        "confirm_close_title": "Prüfung abschließen",
        "confirm_close_body": (
            "Die Abschlussbegründung wird dauerhaft protokolliert. "
            "Die ursprünglichen Buchungszahlen bleiben unverändert."
        ),
        "confirm_reopen_title": "Prüfung erneut öffnen",
        "confirm_reopen_body": (
            "Der Fall kehrt mit Ihrer Begründung in die aktive Prüfliste zurück."
        ),
        "confirm_cancel": "Abbrechen",
        "confirm_proceed": "Bestätigen",
        "login_title": "Interne Anmeldung",
        "login_subtitle": "Melden Sie sich mit einem Organisationskonto (Analyst, Prüfer) an.",
        "login_username": "Benutzername",
        "login_password": "Passwort",
        "login_submit": "Anmelden",
        "login_error": "Benutzername oder Passwort ungültig.",
        "login_demo_hint": "Kein Konto nötig für die Demo?",
        "run_switcher_label": "Prüflauf",
        "filter_review_state_all": "Alle Prüfstände",
        "export_dialog_title": "CSV-Export (Kontrakt F04)",
        "export_dialog_scope": "Exportiert alle gefilterten Vorgänge über alle Seiten:",
        "export_dialog_rules": (
            "Enthält exakt 11 strukturierte Spalten mit Beträgen in ganzzahligen Cent. "
            "Freitextnotizen, Benutzernamen und Dateinamen sind ausgeschlossen."
        ),
        "export_profile_de": "DE-1 herunterladen (Semikolon ;)",
        "export_profile_en": "EN-1 herunterladen (Komma ,)",
        "details_chart_title": "Verteilung nach Prüfgrund",
        "details_chart_hint": (
            "Jeder Balken filtert direkt die Vorgangsliste nach dem jeweiligen Grund."
        ),
        "details_col_count": "Anzahl",
        "details_col_net": "Nettodifferenz",
        "details_col_abs": "Summe abs. Abweichungen",
        "details_filter_btn": "Filtern",
        "api_title": "REST-API (Vertrag v1)",
        "api_subtitle": (
            "Dieselbe Domänenlogik wie die Webansicht. Alle Geldbeträge in ganzzahligen Cent (EUR)."
        ),
        "api_open_swagger": "Interaktive Dokumentation (/api/docs/)",
        "api_step1_title": "Dokumentation öffnen",
        "api_step1_body": (
            "Prüfen Sie Endpunkte, Parameter und Antwortschemata direkt in der lokal "
            "gehosteten Swagger-UI ohne externe Skripte."
        ),
        "api_step2_title": "Synthetischen Lauf & Liste abrufen",
        "api_step2_body": (
            "Rufen Sie Summen, Rechenkontrollen und die paginierte Fallliste mit denselben "
            "Filtern wie in der Oberfläche ab."
        ),
        "api_step3_title": "Einzelfall mit Quellzeilen prüfen",
        "api_step3_body": (
            "Prüfen Sie FFM-1003 (−450 Cent) und FFM-1006 (zwei Bankzeilen, ein Hauptbuch) "
            "inklusive Quellzeilen als JSON."
        ),
        "api_access_title": "Zugriffsumfang der Dokumentation",
        "api_scope_public": (
            "Öffentlicher Demo-Umfang: Nur lesende Beispielendpunkte und isolierte "
            "Demo-Simulation. Interne Schreibendpunkte erfordern eine authentifizierte Stabsitzung."
        ),
        "api_scope_staff": (
            "Vollständige v1-Spezifikation aktiv (authentifizierte Organisationssitzung mit "
            "CSRF-Schutz)."
        ),
        "api_status_title": "HTTP-Statuscodes und Fehlervertrag",
        "api_col_meaning": "Bedeutung",
        "api_code_200": (
            "Erfolgreiche Antwort (201 bei neu erstellter Vorschau, neuem Lauf oder Ereignis)."
        ),
        "api_code_400": (
            "Ungültige Eingabe, ungültiger Filter/Sortierwert oder Notiz außerhalb 3–500 Zeichen."
        ),
        "api_code_403": (
            "Fehlende Rolle, Vier-Augen-Regel verletzt, fehlende Sitzung oder ungültiges CSRF."
        ),
        "api_code_404": (
            "Objekt existiert nicht oder liegt außerhalb des erlaubten Organisationsumfangs."
        ),
        "api_code_409": (
            "Versionskonflikt bei gleichzeitiger Bearbeitung oder abweichender Idempotenz-Payload."
        ),
        "api_code_410": "Import-Vorschau ist nach 30 Minuten abgelaufen.",
        "api_code_429": "Anfragelimit (Throttling) oder Demo-Sitzungslimit erreicht.",
        "js_loading_text": "Wird geprüft …",
        "js_network_error": "Speichern oder Laden nicht bestätigt. Status prüfen.",
        "js_draft_confirm": "Ihre ungespeicherte Notiz geht verloren. Trotzdem wechseln?",
        "ev_title": "Nachweise & Sicherheitsregister",
        "ev_subtitle": (
            "Transparente Übersicht über synthetische Rechenkontrollen und 8 Sicherheitskontrollen "
            "(F01–F08)."
        ),
        "ev_synthetic_title": "Synthetische Beispieldaten & Rechenintegrität (FW-1)",
        "ev_synthetic_body": (
            "Alle angezeigten Vorgänge stammen aus synthetischen Testdateien (Mainblick Demo · "
            "DEMO-01). Es besteht keine Verbindung zu realen Bankkonten oder Kundendaten."
        ),
        "ev_register_title": "Sicherheitskontrollen F01–F08",
        "ev_status_legend": (
            "Statuslegende: Geplant = entworfen · Umgesetzt = implementiert · "
            "Verifiziert = automatisiert/manuell geprüft · Behoben = realer Befund mit "
            "Vorher-/Nachher-Nachweis."
        ),
        "ev_priority_CRITICAL": "Kritikal",
        "ev_priority_HIGH": "Hoch",
        "ev_status_PLANNED": "Geplant",
        "ev_status_IMPLEMENTED": "Umgesetzt",
        "ev_status_VERIFIED": "Verifiziert",
        "ev_status_REMEDIATED": "Behoben",
        "ev_auto_tested": "Automatisch getestet",
        "ev_kind_exercise": "Übung / Regression",
        "ev_kind_real": "Realer Befund",
        "ev_refs_label": "Prüfnachweise",
        "ev_verified_at_label": "Geprüft am",
        "ev_manual_label": "Manuelle Prüfung",
        "ev_yes": "Durchgeführt",
        "ev_manual_open": "Offen",
        "ev_f04_card_title": "Übungskarte F04 · Prüfbarer CSV-Export ohne Freitext",
        "ev_f04_card_body": (
            "Notizen im Freitext können Tabellenkalkulationen als Formeln beeinflussen. "
            "Daher exportiert v1 ausschließlich 11 kontrollierte Spalten mit ganzzahligen Cent "
            "ohne Notizen, Namen oder Dateinamen."
        ),
        "ev_f04_columns_label": "Erlaubte Exportspalten",
        "session_expired_msg": "Sitzung abgelaufen. Erneut anmelden.",
        "import_col_side": "Quelle",
        "import_col_column": "Spalte",
        "import_col_details": "Hinweis",
        "aria_case_detail": "Falldetails",
        "aria_pagination": "Seitennavigation",
        "aria_language": "Sprache wählen",
    },
    "en": {
        "brand_name": "FinanzWächter",
        "skip_to_content": "Skip to main content",
        "nav_reconciliation": "Reconciliation",
        "nav_imports": "Imports",
        "nav_run_details": "Run details",
        "nav_evidence": "Evidence",
        "nav_api": "API",
        "nav_demo_badge": "Demo · Sample data",
        "nav_milestone_note": "M2 · Local",
        "nav_login": "Sign in",
        "nav_logout": "Sign out",
        "nav_staff_badge": "Staff",
        "btn_new_reconciliation": "New reconciliation",
        "btn_export_csv": "Export CSV",
        "import_title": "CSV Imports (DE-1 Profile)",
        "import_subtitle": (
            "Upload one bank CSV and one general ledger CSV for a scoped account (max 31 days)."
        ),
        "import_demo_notice_title": "Demo mode · Fixed synthetic dataset",
        "import_demo_notice_body": (
            "Public file uploads are disabled in demo mode. "
            "You can download the synthetic sample CSVs or sign in as an internal analyst "
            "to run custom reconciliations."
        ),
        "import_readonly_role_body": (
            "Your role grants read access to published runs only. "
            "Only analysts may upload and confirm new imports."
        ),
        "import_account_label": "Account",
        "import_period_start_label": "Period start",
        "import_period_end_label": "Period end",
        "import_bank_file_label": "Bank CSV (DE-1 profile, max 5 MiB / 10,000 rows)",
        "import_ledger_file_label": "General ledger CSV (DE-1 profile, max 5 MiB / 10,000 rows)",
        "import_submit_preview": "Validate and create preview",
        "import_samples_title": "Synthetic sample files (DE-1)",
        "import_reselect_hint": (
            "For browser security reasons, file inputs reset after validation errors. "
            "Please re-select both CSV files after fixing the reported rows."
        ),
        "import_validation_failed": (
            "Import rejected. Fix the reported rows; no partial results were published."
        ),
        "import_preview_title": "Import Preview",
        "import_preview_expires": "Preview valid until",
        "import_preview_bank_rows": "Bank rows",
        "import_preview_ledger_rows": "General ledger rows",
        "import_preview_input": "Input",
        "import_preview_duplicates": "Duplicates",
        "import_preview_unique": "Unique",
        "import_preview_dup_warning": (
            "Identical repetitions of the same source_id will be counted once. "
            "Please explicitly approve deduplication before confirming."
        ),
        "import_preview_dup_checkbox": (
            "I confirm that exact duplicate rows should be counted once."
        ),
        "import_preview_confirm": "Run reconciliation and publish result",
        "import_preview_expired_msg": (
            "This preview expired after 30 minutes. Please upload the CSV pair again."
        ),
        "import_preview_conflict_msg": (
            "This import is already being processed or has already been confirmed."
        ),
        "import_recent_runs": "Recent runs in your organization",
        "import_open_run": "Open result",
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
        "chart_panel_title": "Bank vs. General Ledger · Case Comparison",
        "chart_legend_bank": "Bank (source total)",
        "chart_legend_ledger": "General ledger (source total)",
        "chart_hint": "Select any bar to inspect source rows on the right.",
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
        "review_state_OPEN": "Open",
        "review_state_IN_REVIEW": "In review",
        "review_state_CLOSED": "Closed",
        "review_note_label": "Note / reason (3–500 characters)",
        "review_note_placeholder_1003": "Check ledger booking amount.",
        "review_note_placeholder_1006": "Request supporting receipts for both bank entries.",
        "review_note_placeholder_default": "Document the reason or next verification step.",
        "review_start_btn": "Start review",
        "review_close_btn": "Close review",
        "review_reopen_btn": "Reopen review",
        "review_started_msg": "Review started. Source data unchanged.",
        "review_closed_msg": "Review closed. Source data unchanged.",
        "review_reopened_msg": "Review reopened. Source data unchanged.",
        "review_version_conflict": "This case has changed. Load the latest version.",
        "review_reload_latest": "Load latest version",
        "review_note_invalid": "Please enter a note between 3 and 500 characters.",
        "review_sod_notice": (
            "Four-eyes rule: a different user with the Reviewer role must close this case."
        ),
        "review_history_title": "Review history",
        "review_history_empty": "No review actions recorded yet.",
        "review_closed_separate": "Closed",
        "review_no_original_change": "Source data remains unchanged.",
        "demo_sim_badge": "Simulated in this session",
        "demo_reset_btn": "Reset demo",
        "demo_reset_confirm": "Reset your simulated review notes in this browser session?",
        "demo_reset_done": "Demo session reset.",
        "confirm_close_title": "Close review",
        "confirm_close_body": (
            "Your closing reason is appended permanently to the audit log. "
            "Original transaction figures remain unchanged."
        ),
        "confirm_reopen_title": "Reopen review",
        "confirm_reopen_body": (
            "This case returns to the active review queue with your new reason."
        ),
        "confirm_cancel": "Cancel",
        "confirm_proceed": "Confirm",
        "login_title": "Staff sign in",
        "login_subtitle": "Sign in with an organization account (Analyst, Reviewer).",
        "login_username": "Username",
        "login_password": "Password",
        "login_submit": "Sign in",
        "login_error": "Invalid username or password.",
        "login_demo_hint": "Want to explore without an account?",
        "run_switcher_label": "Run",
        "filter_review_state_all": "All review states",
        "export_dialog_title": "CSV Export (F04 Contract)",
        "export_dialog_scope": "Exports all filtered cases across all pages:",
        "export_dialog_rules": (
            "Contains exactly 11 structured columns with amounts in signed integer cents. "
            "Free-text notes, usernames, and uploaded filenames are excluded."
        ),
        "export_profile_de": "Download DE-1 (semicolon ;)",
        "export_profile_en": "Download EN-1 (comma ,)",
        "details_chart_title": "Breakdown by reason",
        "details_chart_hint": (
            "Click any bar to filter the reconciliation list directly by that reason."
        ),
        "details_col_count": "Count",
        "details_col_net": "Net difference",
        "details_col_abs": "Sum of abs. differences",
        "details_filter_btn": "Filter",
        "api_title": "REST API (Contract v1)",
        "api_subtitle": (
            "Backed by the same domain services as the web UI. "
            "All money amounts are signed integer cents (EUR)."
        ),
        "api_open_swagger": "Interactive docs (/api/docs/)",
        "api_step1_title": "Open interactive docs",
        "api_step1_body": (
            "Inspect endpoints, parameters, and JSON schemas in the self-hosted Swagger UI "
            "without external CDN scripts."
        ),
        "api_step2_title": "Fetch synthetic run & case list",
        "api_step2_body": (
            "Read control totals and the paginated case list using the exact same filter "
            "and sort parameters as the web list."
        ),
        "api_step3_title": "Inspect case source rows",
        "api_step3_body": (
            "Verify FFM-1003 (−450 cents) and FFM-1006 (two bank rows, one ledger row) "
            "with traceable source rows in JSON."
        ),
        "api_access_title": "Documentation access scope",
        "api_scope_public": (
            "Public demo scope: read-only synthetic examples and isolated demo simulation only. "
            "Internal staff write endpoints require an authenticated staff session."
        ),
        "api_scope_staff": (
            "Full internal v1 specification enabled (authenticated organization session with CSRF)."
        ),
        "api_status_title": "HTTP status codes & error contract",
        "api_col_meaning": "Meaning",
        "api_code_200": "Success (201 when creating a new preview, run, or review event).",
        "api_code_400": (
            "Invalid input, invalid filter/sort/page_size, or review note outside 3–500 chars."
        ),
        "api_code_403": (
            "Missing role, four-eyes SoD violation, unauthenticated session, or invalid CSRF token."
        ),
        "api_code_404": "Resource does not exist or is outside the allowed organization scope.",
        "api_code_409": (
            "Optimistic version conflict or idempotency key reused with a different payload."
        ),
        "api_code_410": "Import preview expired after 30 minutes.",
        "api_code_429": "Rate limit or demo session action quota exceeded.",
        "js_loading_text": "Checking …",
        "js_network_error": "Action or load unconfirmed. Check status.",
        "js_draft_confirm": "Your unsaved note will be lost. Switch case anyway?",
        "ev_title": "Evidence & Security Register",
        "ev_subtitle": (
            "Transparent overview of synthetic reconciliation controls and 8 security controls "
            "(F01–F08)."
        ),
        "ev_synthetic_title": "Synthetic Sample Data & Control Integrity (FW-1)",
        "ev_synthetic_body": (
            "All displayed cases come from synthetic test fixtures (Mainblick Demo · DEMO-01). "
            "There is no connection to real bank accounts or customer data."
        ),
        "ev_register_title": "Security Controls F01–F08",
        "ev_status_legend": (
            "Status legend: Planned = designed · Implemented = in code · "
            "Verified = tested against current revision · Remediated = observed finding with "
            "before/after proof."
        ),
        "ev_priority_CRITICAL": "Critical",
        "ev_priority_HIGH": "High",
        "ev_status_PLANNED": "Planned",
        "ev_status_IMPLEMENTED": "Implemented",
        "ev_status_VERIFIED": "Verified",
        "ev_status_REMEDIATED": "Remediated",
        "ev_auto_tested": "Automated tests passed",
        "ev_kind_exercise": "Exercise / regression",
        "ev_kind_real": "Observed finding",
        "ev_refs_label": "Test references",
        "ev_verified_at_label": "Verified at",
        "ev_manual_label": "Manual verification",
        "ev_yes": "Completed",
        "ev_manual_open": "Pending",
        "ev_f04_card_title": "Exercise Card F04 · Auditable CSV Export Without Free Text",
        "ev_f04_card_body": (
            "Free-text notes can trigger spreadsheet formula evaluation. v1 therefore exports "
            "strictly 11 controlled columns with signed integer cents and excludes notes, "
            "actor names, and uploaded filenames."
        ),
        "ev_f04_columns_label": "Allowed export columns",
        "session_expired_msg": "Session expired. Sign in again.",
        "import_col_side": "Source",
        "import_col_column": "Column",
        "import_col_details": "Fix hint",
        "aria_case_detail": "Case details",
        "aria_pagination": "Pagination",
        "aria_language": "Select language",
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
