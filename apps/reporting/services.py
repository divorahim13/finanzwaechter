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
from django.db.models import Count, QuerySet, Sum
from django.db.models.functions import Abs

from apps.imports.models import SourceRow, SourceSide
from apps.reconciliation.models import Case, CaseMember, CaseReason, Run
from apps.reviews.models import Review, ReviewEvent, ReviewState

BERLIN_TZ = ZoneInfo("Europe/Berlin")

ALLOWED_TABS: frozenset[str] = frozenset({"review", "all"})
ALLOWED_PAGE_SIZES: tuple[int, ...] = (25, 50, 100)
ALLOWED_REASONS: frozenset[str] = frozenset(CaseReason.values)
ALLOWED_REVIEW_STATES: frozenset[str] = frozenset(ReviewState.values)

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
    review_state: str = ""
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
    open_review_count: int
    closed_count: int
    matched_count: int


@dataclass(frozen=True)
class CaseDetailResult:
    run: Run
    case: Case
    bank_rows: tuple[SourceRow, ...]
    ledger_rows: tuple[SourceRow, ...]
    review: Review | None
    review_events: tuple[ReviewEvent, ...]


def normalize_case_list_params(
    *,
    tab: str | None = None,
    reason: str | None = None,
    review_state: str | None = None,
    q: str | None = None,
    sort: str | None = None,
    page: str | int | None = None,
    page_size: str | int | None = None,
) -> CaseListParams:
    """Validate and normalize query parameters against strict allowlists."""
    clean_tab = tab if tab in ALLOWED_TABS else "review"
    clean_reason = reason if reason in ALLOWED_REASONS else ""
    clean_review_state = review_state if review_state in ALLOWED_REVIEW_STATES else ""
    # Selecting MATCHED or CLOSED switches to "all" tab so the filter is never contradictory.
    if clean_reason == CaseReason.MATCHED or clean_review_state == ReviewState.CLOSED:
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
        review_state=clean_review_state,
        q=clean_q,
        sort=clean_sort,
        page=parsed_page,
        page_size=parsed_size,
    )


def build_filtered_cases_queryset(run: Run, params: CaseListParams) -> QuerySet[Case]:
    """Build the single shared filtered & sorted Case QuerySet used by web, export, and API."""
    qs: QuerySet[Case] = Case.objects.filter(
        run=run,
        organization_id=run.organization_id,
    ).select_related("review")

    if params.tab == "review":
        qs = qs.filter(is_exception=True)
        if not run.organization.is_demo:
            qs = qs.exclude(review__state=ReviewState.CLOSED)
    if params.reason:
        qs = qs.filter(reason=params.reason)
    if params.review_state and not run.organization.is_demo:
        qs = qs.filter(is_exception=True, review__state=params.review_state)
    if params.q:
        qs = qs.filter(reference__icontains=params.q)

    order_fields = ALLOWED_SORT_FIELDS[params.sort]
    return qs.order_by(*order_fields)


def list_run_cases(run: Run, params: CaseListParams) -> CaseListResult:
    """Query filtered, sorted, paginated cases strictly scoped to run and organization.

    Does NOT load source rows in list view so query count stays constant across 25/100 rows.
    """
    qs = build_filtered_cases_queryset(run, params)
    paginator = Paginator(qs, params.page_size)
    page_obj = paginator.get_page(params.page)

    closed_count = 0
    if not run.organization.is_demo:
        closed_count = Review.objects.filter(
            case__run=run,
            organization_id=run.organization_id,
            state=ReviewState.CLOSED,
        ).count()
    open_review_count = max(0, run.exception_cases - closed_count)

    return CaseListResult(
        run=run,
        params=params,
        page_obj=page_obj,
        filtered_count=paginator.count,
        total_count=run.total_cases,
        review_count=run.exception_cases,
        open_review_count=open_review_count,
        closed_count=closed_count,
        matched_count=run.matched_cases,
    )


def get_scoped_case_detail(
    run: Run,
    *,
    case_id: UUID | None = None,
    reference: str | None = None,
) -> CaseDetailResult | None:
    """Load one case, its Bank & Hauptbuch source rows, and staff review audit trail."""
    qs = Case.objects.filter(
        run=run,
        organization_id=run.organization_id,
    ).select_related("review", "review__opened_by", "organization")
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

    review_obj: Review | None = None
    events: tuple[ReviewEvent, ...] = ()
    if not run.organization.is_demo:
        try:
            review_obj = case.review
        except Review.DoesNotExist:
            review_obj = None
        events = tuple(
            ReviewEvent.objects.filter(
                case=case,
                organization_id=run.organization_id,
            )
            .select_related("actor")
            .order_by("version")
        )

    return CaseDetailResult(
        run=run,
        case=case,
        bank_rows=tuple(bank_rows),
        ledger_rows=tuple(ledger_rows),
        review=review_obj,
        review_events=events,
    )


@dataclass(frozen=True)
class ReasonBreakdownItem:
    reason: str
    count: int
    abs_delta_cents: int
    net_delta_cents: int


def build_run_reason_breakdown(run: Run) -> list[ReasonBreakdownItem]:
    """Aggregate case counts and absolute/net cent deltas per FW-1 reason in 1 query."""
    rows = (
        Case.objects.filter(run=run, organization_id=run.organization_id)
        .values("reason")
        .annotate(
            count=Count("id"),
            abs_delta=Sum(Abs("delta_cents")),
            net_delta=Sum("delta_cents"),
        )
    )
    by_reason = {str(r["reason"]): r for r in rows}

    ordered_reasons = (
        CaseReason.AMOUNT_MISMATCH,
        CaseReason.BANK_ONLY,
        CaseReason.LEDGER_ONLY,
        CaseReason.AMBIGUOUS,
        CaseReason.DATE_MISMATCH,
        CaseReason.MATCHED,
    )
    result: list[ReasonBreakdownItem] = []
    for reason in ordered_reasons:
        row = by_reason.get(reason)
        if row is None:
            result.append(
                ReasonBreakdownItem(
                    reason=reason,
                    count=0,
                    abs_delta_cents=0,
                    net_delta_cents=0,
                )
            )
        else:
            result.append(
                ReasonBreakdownItem(
                    reason=reason,
                    count=int(row["count"]),
                    abs_delta_cents=int(row["abs_delta"] or 0),
                    net_delta_cents=int(row["net_delta"] or 0),
                )
            )
    return result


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
