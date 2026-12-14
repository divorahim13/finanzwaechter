"""Shared scoped filtering, sorting, pagination, and cent-formatting service.

Web views, exports, and future DRF API endpoints read from this single query layer
so list counts, sort stability, and cent formatting never diverge.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from django.core.paginator import Page, Paginator
from django.db.models import QuerySet

from apps.imports.models import SourceRow, SourceSide
from apps.reconciliation.models import Case, CaseMember, CaseReason, Run

BERLIN_TZ = ZoneInfo("Europe/Berlin")

ALLOWED_TABS: frozenset[str] = frozenset({"review", "all"})
ALLOWED_PAGE_SIZES: tuple[int, ...] = (25, 50, 100)
ALLOWED_REASONS: frozenset[str] = frozenset(CaseReason.values)

# Whitelisted sort keys; "reference" is always appended as the deterministic tie-breaker.
ALLOWED_SORT_FIELDS: dict[str, tuple[str, ...]] = {
    "reference": ("reference",),
    "-reference": ("-reference",),
    "delta": ("delta_cents", "reference"),
    "-delta": ("-delta_cents", "reference"),
    "reason": ("reason", "reference"),
    "-reason": ("-reason", "reference"),
}


@dataclass(frozen=True)
class CaseListParams:
    tab: str = "review"
    reason: str = ""
    q: str = ""
    sort: str = "reference"
    page: int = 1
    page_size: int = 25


@dataclass(frozen=True)
class CaseListResult:
    run: Run
    params: CaseListParams
    page_obj: Page[Case]
    filtered_count: int
    total_count: int
    review_count: int
    matched_count: int


@dataclass(frozen=True)
class CaseDetailResult:
    run: Run
    case: Case
    bank_rows: tuple[SourceRow, ...]
    ledger_rows: tuple[SourceRow, ...]


def normalize_case_list_params(
    *,
    tab: str | None = None,
    reason: str | None = None,
    q: str | None = None,
    sort: str | None = None,
    page: str | int | None = None,
    page_size: str | int | None = None,
) -> CaseListParams:
    """Validate and normalize query parameters against strict allowlists."""
    clean_tab = tab if tab in ALLOWED_TABS else "review"
    clean_reason = reason if reason in ALLOWED_REASONS else ""
    # Selecting MATCHED explicitly switches to "all" tab so the filter is never contradictory.
    if clean_reason == CaseReason.MATCHED:
        clean_tab = "all"
    clean_q = (q or "").strip()[:35]
    clean_sort = sort if sort in ALLOWED_SORT_FIELDS else "reference"

    try:
        parsed_page = max(1, int(page)) if (page is not None and page != "") else 1
    except (TypeError, ValueError):
        parsed_page = 1

    try:
        parsed_size = int(page_size) if (page_size is not None and page_size != "") else 25
    except (TypeError, ValueError):
        parsed_size = 25
    if parsed_size not in ALLOWED_PAGE_SIZES:
        parsed_size = 25

    return CaseListParams(
        tab=clean_tab,
        reason=clean_reason,
        q=clean_q,
        sort=clean_sort,
        page=parsed_page,
        page_size=parsed_size,
    )


def list_run_cases(run: Run, params: CaseListParams) -> CaseListResult:
    """Query filtered, sorted, paginated cases strictly scoped to run and organization.

    Does NOT load source rows in list view so query count stays constant across 25/100 rows.
    """
    base_qs: QuerySet[Case] = Case.objects.filter(
        run=run,
        organization_id=run.organization_id,
    )

    qs = base_qs
    if params.tab == "review":
        qs = qs.filter(is_exception=True)
    if params.reason:
        qs = qs.filter(reason=params.reason)
    if params.q:
        qs = qs.filter(reference__icontains=params.q)

    order_fields = ALLOWED_SORT_FIELDS[params.sort]
    qs = qs.order_by(*order_fields)

    paginator = Paginator(qs, params.page_size)
    page_obj = paginator.get_page(params.page)

    return CaseListResult(
        run=run,
        params=params,
        page_obj=page_obj,
        filtered_count=paginator.count,
        total_count=run.total_cases,
        review_count=run.exception_cases,
        matched_count=run.matched_cases,
    )


def get_scoped_case_detail(
    run: Run,
    *,
    case_id: UUID | None = None,
    reference: str | None = None,
) -> CaseDetailResult | None:
    """Load one case and its traceable Bank & Hauptbuch source rows in 2 bounded queries."""
    qs = Case.objects.filter(run=run, organization_id=run.organization_id)
    case: Case | None = None
    if case_id is not None:
        case = qs.filter(id=case_id).first()
    elif reference:
        case = qs.filter(reference=reference.strip().upper()).first()
    if case is None:
        return None

    members = (
        CaseMember.objects.filter(
            run=run,
            case=case,
            organization_id=run.organization_id,
        )
        .select_related("source_row")
        .order_by("source_row__side", "source_row__line_number")
    )
    bank_rows: list[SourceRow] = []
    ledger_rows: list[SourceRow] = []
    for member in members:
        if member.source_row.side == SourceSide.BANK:
            bank_rows.append(member.source_row)
        else:
            ledger_rows.append(member.source_row)

    return CaseDetailResult(
        run=run,
        case=case,
        bank_rows=tuple(bank_rows),
        ledger_rows=tuple(ledger_rows),
    )


def format_eur_cents(cents: int | None, lang: str = "de", *, signed: bool = False) -> str:
    """Format exact integer cents for DE ('1.250,50 €') or EN ('€1,250.50') without floats."""
    if cents is None:
        return "Kein Eintrag" if lang == "de" else "No entry"

    is_negative = cents < 0
    abs_cents = abs(cents)
    euros, remainder = divmod(abs_cents, 100)
    euros_grouped_en = f"{euros:,}"

    if is_negative:
        prefix = "\u2212"  # Typographic minus sign
    elif signed and cents > 0:
        prefix = "+"
    else:
        prefix = ""

    if lang == "en":
        return f"{prefix}€{euros_grouped_en}.{remainder:02d}"

    euros_grouped_de = euros_grouped_en.replace(",", ".")
    return f"{prefix}{euros_grouped_de},{remainder:02d}\u00a0€"


def format_cents_integer(cents: int, lang: str = "de", *, signed: bool = False) -> str:
    """Format exact integer cent count (e.g. '−450 Cent' or '16.450 Cent')."""
    is_negative = cents < 0
    abs_val = abs(cents)
    grouped = f"{abs_val:,}"
    if lang == "de":
        grouped = grouped.replace(",", ".")
    if is_negative:
        prefix = "\u2212"
    elif signed and cents > 0:
        prefix = "+"
    else:
        prefix = ""
    unit = "Cent" if lang == "de" else "cents"
    return f"{prefix}{grouped}\u00a0{unit}"


def format_booking_date(value: date | None, lang: str = "de") -> str:
    """Format calendar booking date without timezone shift."""
    if value is None:
        return "—"
    if lang == "en":
        return value.strftime("%Y-%m-%d")
    return value.strftime("%d.%m.%Y")


def format_period_range(start: date, end: date, lang: str = "de") -> str:
    """Format inclusive reconciliation period (e.g. '07.12.–11.12.2026')."""
    if lang == "en":
        return f"{start:%Y-%m-%d} \u2013 {end:%Y-%m-%d}"
    if start.year == end.year:
        return f"{start:%d.%m.}\u2013{end:%d.%m.%Y}"
    return f"{start:%d.%m.%Y}\u2013{end:%d.%m.%Y}"


def format_audit_timestamp(value: datetime | None, lang: str = "de") -> str:
    """Convert stored UTC audit timestamp to Europe/Berlin display with explicit zone label."""
    if value is None:
        return "—"
    berlin_dt = value.astimezone(BERLIN_TZ)
    tz_label = berlin_dt.tzname() or "CET"
    if lang == "en":
        return f"{berlin_dt:%Y-%m-%d %H:%M} {tz_label}"
    return f"{berlin_dt:%d.%m.%Y, %H:%M} Uhr ({tz_label})"
