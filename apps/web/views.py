"""Server-rendered Django views for FinanzWaechter M1 local demo and staff boundary check.

All core tasks (tabs, search, reason filter, sorting, case detail, language switch)
function cleanly without JavaScript via deterministic URL query state.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode
from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render

from apps.accounts.services import get_active_memberships
from apps.demo.services import get_demo_baseline_run
from apps.reconciliation.models import Case, CaseReason, Run
from apps.reporting.services import (
    CaseDetailResult,
    CaseListParams,
    format_audit_timestamp,
    format_booking_date,
    format_cents_integer,
    format_eur_cents,
    format_period_range,
    get_scoped_case_detail,
    list_run_cases,
    normalize_case_list_params,
)
from apps.web.i18n import TRANSLATIONS, build_case_explanation, reason_label, resolve_lang


def _build_query_string(
    *,
    lang: str,
    params: CaseListParams,
    demo: bool = True,
    case_ref: str | None = None,
    tab_override: str | None = None,
    reason_override: str | None = None,
    page_override: int | None = None,
    sort_override: str | None = None,
    q_override: str | None = None,
    focus_ref: str | None = None,
) -> str:
    query: dict[str, str] = {}
    if demo:
        query["demo"] = "1"
    if lang != "de":
        query["lang"] = lang
    tab_val = params.tab if tab_override is None else tab_override
    if tab_val != "review":
        query["tab"] = tab_val
    reason_val = params.reason if reason_override is None else reason_override
    if reason_val:
        query["reason"] = reason_val
    q_val = params.q if q_override is None else q_override
    if q_val:
        query["q"] = q_val
    sort_val = params.sort if sort_override is None else sort_override
    if sort_val != "reference":
        query["sort"] = sort_val
    page_val = params.page if page_override is None else page_override
    if page_val > 1:
        query["page"] = str(page_val)
    if params.page_size != 25:
        query["page_size"] = str(params.page_size)
    if case_ref:
        query["case"] = case_ref
    if focus_ref:
        query["focus"] = focus_ref
    return urlencode(query)


def _format_case_row_vm(
    case: Case,
    *,
    lang: str,
    params: CaseListParams,
    selected_ref: str | None,
) -> dict[str, Any]:
    return {
        "id": str(case.id),
        "reference": case.reference,
        "reason": case.reason,
        "reason_label": reason_label(case.reason, lang),
        "is_exception": case.is_exception,
        "has_date_mismatch": case.has_date_mismatch,
        "delta_display": format_eur_cents(case.delta_cents, lang, signed=True),
        "delta_cents": case.delta_cents,
        "is_selected": (selected_ref == case.reference),
        "select_url": "/?" + _build_query_string(lang=lang, params=params, case_ref=case.reference),
        "standalone_url": (
            f"/demo/cases/{case.id}/?"
            + _build_query_string(lang=lang, params=params, case_ref=case.reference)
        ),
    }


def _format_detail_vm(
    detail: CaseDetailResult,
    *,
    lang: str,
    params: CaseListParams,
) -> dict[str, Any]:
    case = detail.case
    return {
        "id": str(case.id),
        "reference": case.reference,
        "reason": case.reason,
        "reason_label": reason_label(case.reason, lang),
        "is_exception": case.is_exception,
        "has_date_mismatch": case.has_date_mismatch,
        "explanation": build_case_explanation(case, lang),
        "bank_total_display": format_eur_cents(case.bank_total_cents, lang),
        "ledger_total_display": format_eur_cents(case.ledger_total_cents, lang),
        "bank_total_cents": case.bank_total_cents,
        "ledger_total_cents": case.ledger_total_cents,
        "delta_display": format_eur_cents(case.delta_cents, lang, signed=True),
        "delta_cents_display": format_cents_integer(case.delta_cents, lang, signed=True),
        "bank_rows": [
            {
                "source_id": row.source_id,
                "line_number": row.line_number,
                "booking_date_display": format_booking_date(row.booking_date, lang),
                "amount_display": format_eur_cents(row.amount_cents, lang),
                "amount_cents": row.amount_cents,
                "raw_amount": row.raw_amount,
            }
            for row in detail.bank_rows
        ],
        "ledger_rows": [
            {
                "source_id": row.source_id,
                "line_number": row.line_number,
                "booking_date_display": format_booking_date(row.booking_date, lang),
                "amount_display": format_eur_cents(row.amount_cents, lang),
                "amount_cents": row.amount_cents,
                "raw_amount": row.raw_amount,
            }
            for row in detail.ledger_rows
        ],
        "standalone_url": (
            f"/demo/cases/{case.id}/?"
            + _build_query_string(lang=lang, params=params, case_ref=case.reference)
        ),
        "back_url": "/?"
        + _build_query_string(
            lang=lang,
            params=params,
            case_ref=case.reference,
            focus_ref=case.reference,
        ),
    }


def _build_run_summary_vm(run: Run, lang: str) -> dict[str, Any]:
    return {
        "id": str(run.id),
        "account_code": run.account.code,
        "organization_name": run.organization.name,
        "period_display": format_period_range(run.period_start, run.period_end, lang),
        "currency": run.currency,
        "rule_version": run.rule_version,
        "profile": run.profile,
        "total_cases": run.total_cases,
        "matched_cases": run.matched_cases,
        "exception_cases": run.exception_cases,
        "bank_total_display": format_eur_cents(run.bank_total_cents, lang),
        "bank_total_cents_display": format_cents_integer(run.bank_total_cents, lang),
        "ledger_total_display": format_eur_cents(run.ledger_total_cents, lang),
        "ledger_total_cents_display": format_cents_integer(run.ledger_total_cents, lang),
        "net_delta_display": format_eur_cents(run.net_delta_cents, lang, signed=True),
        "net_delta_cents_display": format_cents_integer(run.net_delta_cents, lang, signed=True),
        "abs_delta_display": format_eur_cents(run.abs_delta_sum_cents, lang),
        "abs_delta_cents_display": format_cents_integer(run.abs_delta_sum_cents, lang),
        "bank_unique_rows": run.bank_unique_rows,
        "ledger_unique_rows": run.ledger_unique_rows,
        "total_unique_rows": run.bank_unique_rows + run.ledger_unique_rows,
        "duplicate_rows": run.bank_duplicate_rows + run.ledger_duplicate_rows,
        "processing_duration_ms": run.processing_duration_ms,
        "control_passed": run.control_passed,
        "completed_at_display": format_audit_timestamp(run.completed_at, lang),
    }


def reconciliation_overview(request: HttpRequest) -> HttpResponse:
    """Render the synthetic demo reconciliation overview (/?demo=1 or /)."""
    lang = resolve_lang(request.GET.get("lang"))
    t = TRANSLATIONS[lang]
    params = normalize_case_list_params(
        tab=request.GET.get("tab"),
        reason=request.GET.get("reason"),
        q=request.GET.get("q"),
        sort=request.GET.get("sort"),
        page=request.GET.get("page"),
        page_size=request.GET.get("page_size"),
    )

    run = get_demo_baseline_run()
    if run is None:
        return render(
            request,
            "web/abgleich.html",
            {
                "lang": lang,
                "t": t,
                "run_vm": None,
                "lang_de_url": "/?" + _build_query_string(lang="de", params=params),
                "lang_en_url": "/?" + _build_query_string(lang="en", params=params),
            },
        )

    list_result = list_run_cases(run, params)
    page_cases = list(list_result.page_obj.object_list)

    requested_ref = (request.GET.get("case") or "").strip().upper()
    selected_detail: CaseDetailResult | None = None
    if requested_ref:
        selected_detail = get_scoped_case_detail(run, reference=requested_ref)
    if selected_detail is None and page_cases:
        # Per 03: initial demo selects FFM-1003 by default when present in current view.
        preferred = next((c for c in page_cases if c.reference == "FFM-1003"), page_cases[0])
        selected_detail = get_scoped_case_detail(run, case_id=preferred.id)

    selected_ref = selected_detail.case.reference if selected_detail is not None else None
    rows_vm = [
        _format_case_row_vm(case, lang=lang, params=params, selected_ref=selected_ref)
        for case in page_cases
    ]
    detail_vm = (
        _format_detail_vm(selected_detail, lang=lang, params=params)
        if selected_detail is not None
        else None
    )

    reason_options = [
        {
            "value": r,
            "label": reason_label(r, lang),
            "selected": params.reason == r,
        }
        for r in (
            CaseReason.AMOUNT_MISMATCH,
            CaseReason.BANK_ONLY,
            CaseReason.LEDGER_ONLY,
            CaseReason.AMBIGUOUS,
            CaseReason.DATE_MISMATCH,
            CaseReason.MATCHED,
        )
    ]

    has_active_filters = bool(params.reason or params.q)
    focus_ref = (request.GET.get("focus") or "").strip().upper()

    prev_url = (
        "/?"
        + _build_query_string(
            lang=lang,
            params=params,
            page_override=list_result.page_obj.previous_page_number(),
        )
        if list_result.page_obj.has_previous()
        else ""
    )
    next_url = (
        "/?"
        + _build_query_string(
            lang=lang,
            params=params,
            page_override=list_result.page_obj.next_page_number(),
        )
        if list_result.page_obj.has_next()
        else ""
    )

    context = {
        "lang": lang,
        "t": t,
        "run_vm": _build_run_summary_vm(run, lang),
        "params": params,
        "rows": rows_vm,
        "detail": detail_vm,
        "filtered_count": list_result.filtered_count,
        "total_count": list_result.total_count,
        "review_count": list_result.review_count,
        "matched_count": list_result.matched_count,
        "has_active_filters": has_active_filters,
        "reason_options": reason_options,
        "page_obj": list_result.page_obj,
        "prev_url": prev_url,
        "next_url": next_url,
        "focus_ref": focus_ref,
        "tab_review_url": "/?"
        + _build_query_string(
            lang=lang,
            params=params,
            tab_override="review",
            reason_override="" if params.reason == CaseReason.MATCHED else params.reason,
            page_override=1,
        ),
        "tab_all_url": "/?"
        + _build_query_string(
            lang=lang,
            params=params,
            tab_override="all",
            page_override=1,
        ),
        "reset_filters_url": "/?"
        + _build_query_string(
            lang=lang,
            params=params,
            reason_override="",
            q_override="",
            page_override=1,
        ),
        "lang_de_url": "/?" + _build_query_string(lang="de", params=params, case_ref=selected_ref),
        "lang_en_url": "/?" + _build_query_string(lang="en", params=params, case_ref=selected_ref),
    }
    return render(request, "web/abgleich.html", context)


def demo_case_detail(request: HttpRequest, case_id: UUID) -> HttpResponse:
    """Dedicated case detail view for mobile (<1200px), direct links, and no-JS navigation."""
    lang = resolve_lang(request.GET.get("lang"))
    t = TRANSLATIONS[lang]
    params = normalize_case_list_params(
        tab=request.GET.get("tab"),
        reason=request.GET.get("reason"),
        q=request.GET.get("q"),
        sort=request.GET.get("sort"),
        page=request.GET.get("page"),
        page_size=request.GET.get("page_size"),
    )

    run = get_demo_baseline_run()
    if run is None:
        raise Http404("Demo baseline not available.")

    detail = get_scoped_case_detail(run, case_id=case_id)
    if detail is None:
        # Generic 404 for cases outside the synthetic demo scope (prevents ID enumeration).
        raise Http404("Case not found.")

    detail_vm = _format_detail_vm(detail, lang=lang, params=params)
    case_ref = detail.case.reference

    context = {
        "lang": lang,
        "t": t,
        "run_vm": _build_run_summary_vm(run, lang),
        "detail": detail_vm,
        "lang_de_url": (
            f"/demo/cases/{case_id}/?"
            + _build_query_string(lang="de", params=params, case_ref=case_ref)
        ),
        "lang_en_url": (
            f"/demo/cases/{case_id}/?"
            + _build_query_string(lang="en", params=params, case_ref=case_ref)
        ),
    }
    return render(request, "web/case_detail.html", context)


@login_required(login_url="/admin/login/")
def staff_workspace(request: HttpRequest) -> HttpResponse:
    """Protected internal area verifying deny-by-default staff organization boundary in M1."""
    lang = resolve_lang(request.GET.get("lang"))
    t = TRANSLATIONS[lang]
    memberships = list(get_active_memberships(request.user))
    if not memberships:
        return HttpResponse(t["staff_forbidden_body"], status=403, content_type="text/plain")

    return render(
        request,
        "web/staff_placeholder.html",
        {
            "lang": lang,
            "t": t,
            "memberships": memberships,
            "lang_de_url": "/workspace/?lang=de",
            "lang_en_url": "/workspace/?lang=en",
        },
    )
