"""Strict F04 CSV export engine (11 structured columns, zero free-text fields).

Per 06 (Kartu Latihan F04) & AT12:
- Columns: run_id, case_id, reference, reason, review_state, bank_cents,
  ledger_cents, delta_cents, currency, rule_version, exported_at_utc.
- Excludes all free-text fields (review notes, actor names, uploaded filenames).
- Uses the exact same CaseListParams filtering and sorting across all pages.
- Profiles: DE-1 (semicolon ';') and EN-1 (comma ','), UTF-8, standard quoting.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import UTC, datetime
from uuid import UUID

from django.utils import timezone

from apps.demo.models import DemoAction
from apps.reconciliation.models import Run
from apps.reporting.services import CaseListParams, build_filtered_cases_queryset
from apps.reviews.models import Review, ReviewState

F04_EXPORT_COLUMNS: tuple[str, ...] = (
    "run_id",
    "case_id",
    "reference",
    "reason",
    "review_state",
    "bank_cents",
    "ledger_cents",
    "delta_cents",
    "currency",
    "rule_version",
    "exported_at_utc",
)

ALLOWED_EXPORT_PROFILES: dict[str, str] = {
    "DE-1": ";",
    "EN-1": ",",
}

SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9_-]+")


def normalize_export_profile(raw_profile: str | None, lang: str = "de") -> str:
    """Resolve export CSV profile ('DE-1' or 'EN-1') strictly from allowlist."""
    if raw_profile and raw_profile.upper() in ALLOWED_EXPORT_PROFILES:
        return raw_profile.upper()
    return "EN-1" if lang == "en" else "DE-1"


def build_export_filename(run: Run, profile: str) -> str:
    """Generate a server-controlled safe CSV filename containing no user input."""
    safe_account = SAFE_FILENAME_RE.sub("-", run.account.code).strip("-") or "account"
    period_part = f"{run.period_start:%Y%m%d}-{run.period_end:%Y%m%d}"
    return f"finanzwaechter_{safe_account}_{period_part}_{profile}.csv"


def render_f04_csv(
    *,
    run: Run,
    params: CaseListParams,
    profile: str = "DE-1",
    demo_actions_by_case: dict[UUID, list[DemoAction]] | None = None,
    exported_at: datetime | None = None,
) -> tuple[str, int]:
    """Render filtered & sorted cases across all pages into strict F04 CSV format."""
    clean_profile = normalize_export_profile(profile)
    delimiter = ALLOWED_EXPORT_PROFILES[clean_profile]
    ts = (exported_at or timezone.now()).astimezone(UTC)
    ts_iso = ts.strftime("%Y-%m-%dT%H:%M:%SZ")

    # Shared unpaginated queryset guarantees 1:1 count and sort parity with the web list.
    cases = list(build_filtered_cases_queryset(run, params))
    is_demo = run.organization.is_demo

    buffer = io.StringIO()
    writer = csv.writer(
        buffer,
        delimiter=delimiter,
        quotechar='"',
        quoting=csv.QUOTE_MINIMAL,
        lineterminator="\r\n",
    )
    writer.writerow(F04_EXPORT_COLUMNS)

    for case in cases:
        if not case.is_exception:
            rev_state = ""
        elif is_demo:
            has_sim = bool(demo_actions_by_case and demo_actions_by_case.get(case.id))
            rev_state = ReviewState.IN_REVIEW if has_sim else ReviewState.OPEN
        else:
            try:
                rev_state = case.review.state
            except Review.DoesNotExist:
                rev_state = ReviewState.OPEN

        # Missing side remains empty string "" (never coerced to 0 in export).
        bank_val = "" if case.bank_total_cents is None else str(case.bank_total_cents)
        ledger_val = "" if case.ledger_total_cents is None else str(case.ledger_total_cents)

        writer.writerow(
            (
                str(run.id),
                str(case.id),
                case.reference,
                case.reason,
                rev_state,
                bank_val,
                ledger_val,
                str(case.delta_cents),
                case.currency,
                run.rule_version,
                ts_iso,
            )
        )

    return buffer.getvalue(), len(cases)
