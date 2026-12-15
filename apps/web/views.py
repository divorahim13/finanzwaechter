"""Server-rendered Django views for Demo sandbox & Staff multi-org reconciliation (M1 + M2)."""

from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import urlencode
from uuid import UUID

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.idempotency import IdempotencyConflictError
from apps.accounts.models import MembershipRole
from apps.accounts.services import (
    get_active_membership,
    get_active_memberships,
    get_user_organization_ids,
)
from apps.demo.models import DemoAction
from apps.demo.services import (
    DemoActionLimitError,
    DemoCaseNotFoundError,
    get_demo_baseline_run,
    get_demo_session_actions_by_case,
    reset_demo_session,
    start_demo_case_review,
)
from apps.reconciliation.models import Case, CaseReason, Run, RunStatus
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
from apps.reviews.models import ReviewState
from apps.reviews.services import (
    InvalidReviewNoteError,
    InvalidReviewTransitionError,
    ReviewAction,
    ReviewCaseNotFoundError,
    ReviewVersionConflictError,
    get_allowed_review_actions,
    submit_review_transition,
)
from apps.web.i18n import TRANSLATIONS, build_case_explanation, reason_label, resolve_lang


def _review_state_label(state: str, lang: str) -> str:
    return TRANSLATIONS[lang].get(f"review_state_{state}", state)


def _default_note_placeholder(reference: str, lang: str) -> str:
    t = TRANSLATIONS[lang]
    if reference == "FFM-1003":
        return t["review_note_placeholder_1003"]
    if reference == "FFM-1006":
        return t["review_note_placeholder_1006"]
    return t["review_note_placeholder_default"]


def _build_query_string(
    *,
    lang: str,
    params: CaseListParams,
    demo: bool = True,
    case_ref: str | None = None,
    tab_override: str | None = None,
    reason_override: str | None = None,
    review_state_override: str | None = None,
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
    rstate_val = params.review_state if review_state_override is None else review_state_override
    if rstate_val and not demo:
        query["review_state"] = rstate_val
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
    base_list_path: str,
    detail_base_path: str,
    is_demo: bool,
    demo_actions_by_case: dict[UUID, list[DemoAction]] | None = None,
) -> dict[str, Any]:
    review_state_code = ""
    review_state_display = ""
    if case.is_exception:
        if is_demo:
            has_sim = bool(demo_actions_by_case and demo_actions_by_case.get(case.id))
            review_state_code = ReviewState.IN_REVIEW if has_sim else ReviewState.OPEN
        else:
            try:
                review_state_code = case.review.state
            except Exception:
                review_state_code = ReviewState.OPEN
        review_state_display = _review_state_label(review_state_code, lang)

    qs = _build_query_string(lang=lang, params=params, demo=is_demo, case_ref=case.reference)
    qs_suffix = f"?{qs}" if qs else ""
    return {
        "id": str(case.id),
        "reference": case.reference,
        "reason": case.reason,
        "reason_label": reason_label(case.reason, lang),
        "is_exception": case.is_exception,
        "has_date_mismatch": case.has_date_mismatch,
        "review_state": review_state_code,
        "review_state_label": review_state_display,
        "delta_display": format_eur_cents(case.delta_cents, lang, signed=True),
        "delta_cents": case.delta_cents,
        "is_selected": (selected_ref == case.reference),
        "select_url": f"{base_list_path}{qs_suffix}",
        "standalone_url": f"{detail_base_path}{case.id}/{qs_suffix}",
    }


def _format_detail_vm(
    detail: CaseDetailResult,
    *,
    lang: str,
    params: CaseListParams,
    base_list_path: str,
    detail_base_path: str,
    is_demo: bool,
    user: Any,
    demo_actions: list[DemoAction] | None = None,
    draft_note: str = "",
    review_error: str = "",
    conflict_detected: bool = False,
) -> dict[str, Any]:
    case = detail.case
    qs_curr = _build_query_string(lang=lang, params=params, demo=is_demo, case_ref=case.reference)
    qs_back = _build_query_string(
        lang=lang,
        params=params,
        demo=is_demo,
        case_ref=case.reference,
        focus_ref=case.reference,
    )

    events_vm: list[dict[str, Any]] = []
    review_state_code = ""
    review_state_display = ""
    review_version = 1
    allowed_actions: list[str] = []
    sod_blocked_for_user = False

    if case.is_exception:
        if is_demo:
            sim_list = demo_actions or []
            review_state_code = ReviewState.IN_REVIEW if sim_list else ReviewState.OPEN
            review_state_display = _review_state_label(review_state_code, lang)
            allowed_actions = [ReviewAction.START_REVIEW]
            events_vm = [
                {
                    "version": idx + 1,
                    "actor_name": TRANSLATIONS[lang]["demo_sim_badge"],
                    "actor_role": "DEMO",
                    "to_state": ReviewState.IN_REVIEW,
                    "to_state_label": _review_state_label(ReviewState.IN_REVIEW, lang),
                    "note": act.note,
                    "created_at_display": format_audit_timestamp(act.created_at, lang),
                }
                for idx, act in enumerate(sim_list)
            ]
        else:
            rev = detail.review
            review_state_code = rev.state if rev is not None else ReviewState.OPEN
            review_state_display = _review_state_label(review_state_code, lang)
            review_version = rev.version if rev is not None else 1
            allowed_actions = get_allowed_review_actions(user, case, rev)
            if (
                rev is not None
                and rev.opened_by_id == getattr(user, "id", None)
                and rev.state in (ReviewState.IN_REVIEW, ReviewState.CLOSED)
            ):
                sod_blocked_for_user = True
            events_vm = [
                {
                    "version": ev.version,
                    "actor_name": ev.actor.get_username(),
                    "actor_role": ev.actor_role,
                    "to_state": ev.to_state,
                    "to_state_label": _review_state_label(ev.to_state, lang),
                    "note": ev.note,
                    "created_at_display": format_audit_timestamp(ev.created_at, lang),
                }
                for ev in detail.review_events
            ]

    action_url = (
        f"/demo/cases/{case.id}/start-review/"
        if is_demo
        else f"/abgleich/{detail.run.id}/cases/{case.id}/review/"
    )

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
        "review_state": review_state_code,
        "review_state_label": review_state_display,
        "review_version": review_version,
        "allowed_actions": allowed_actions,
        "can_start_review": ReviewAction.START_REVIEW in allowed_actions,
        "can_close_review": ReviewAction.CLOSE_REVIEW in allowed_actions,
        "can_reopen_review": ReviewAction.REOPEN_REVIEW in allowed_actions,
        "sod_blocked_for_user": sod_blocked_for_user,
        "events": events_vm,
        "action_url": action_url,
        "idempotency_key": str(uuid.uuid4()),
        "draft_note": draft_note,
        "note_placeholder": _default_note_placeholder(case.reference, lang),
        "review_error": review_error,
        "conflict_detected": conflict_detected,
        "reload_url": f"{base_list_path}" + (f"?{qs_curr}" if qs_curr else ""),
        "return_query": qs_curr,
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
        "standalone_url": f"{detail_base_path}{case.id}/" + (f"?{qs_curr}" if qs_curr else ""),
        "back_url": f"{base_list_path}" + (f"?{qs_back}" if qs_back else ""),
    }


def _build_run_summary_vm(run: Run, lang: str, *, closed_count: int = 0) -> dict[str, Any]:
    matched_pct = (
        round((run.matched_cases / run.total_cases) * 100.0, 1) if run.total_cases else 0.0
    )
    matched_pct_str = (
        f"{matched_pct:.1f}".replace(".", ",") + " %" if lang == "de" else f"{matched_pct:.1f}%"
    )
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
        "matched_pct_display": matched_pct_str,
        "exception_cases": run.exception_cases,
        "open_review_cases": max(0, run.exception_cases - closed_count),
        "closed_cases": closed_count,
        "bank_total_display": format_eur_cents(run.bank_total_cents, lang),
        "bank_total_cents_display": format_cents_integer(run.bank_total_cents, lang),
        "ledger_total_display": format_eur_cents(run.ledger_total_cents, lang),
        "ledger_total_cents_display": format_cents_integer(run.ledger_total_cents, lang),
        "net_delta_cents": run.net_delta_cents,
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


def _render_reconciliation_page(
    request: HttpRequest,
    *,
    run: Run | None,
    is_demo: bool,
    base_list_path: str,
    detail_base_path: str,
    staff_runs: list[dict[str, Any]] | None = None,
    override_case_ref: str = "",
    draft_note: str = "",
    review_error: str = "",
    conflict_detected: bool = False,
    http_status: int = 200,
) -> HttpResponse:
    lang = resolve_lang(request.GET.get("lang") or request.POST.get("lang"))
    t = TRANSLATIONS[lang]
    params = normalize_case_list_params(
        tab=request.GET.get("tab"),
        reason=request.GET.get("reason"),
        review_state=request.GET.get("review_state"),
        q=request.GET.get("q"),
        sort=request.GET.get("sort"),
        page=request.GET.get("page"),
        page_size=request.GET.get("page_size"),
    )

    is_authenticated_staff = bool(not is_demo and getattr(request.user, "is_authenticated", False))
    can_import = bool(
        is_authenticated_staff
        and get_active_memberships(request.user).filter(role=MembershipRole.ANALYST).exists()
    )

    if run is None:
        return render(
            request,
            "web/abgleich.html",
            {
                "lang": lang,
                "t": t,
                "active_nav": "reconciliation",
                "is_demo_mode": is_demo,
                "is_authenticated_staff": is_authenticated_staff,
                "can_import": can_import,
                "run_vm": None,
                "lang_de_url": base_list_path
                + "?"
                + _build_query_string(lang="de", params=params, demo=is_demo),
                "lang_en_url": base_list_path
                + "?"
                + _build_query_string(lang="en", params=params, demo=is_demo),
            },
            status=http_status,
        )

    list_result = list_run_cases(run, params)
    page_cases = list(list_result.page_obj.object_list)
    demo_actions_by_case = get_demo_session_actions_by_case(request, run) if is_demo else {}
    has_demo_actions = any(demo_actions_by_case.values())

    requested_ref = (override_case_ref or request.GET.get("case") or "").strip().upper()
    selected_detail: CaseDetailResult | None = None
    if requested_ref:
        selected_detail = get_scoped_case_detail(run, reference=requested_ref)
    if selected_detail is None and page_cases:
        preferred = next((c for c in page_cases if c.reference == "FFM-1003"), page_cases[0])
        selected_detail = get_scoped_case_detail(run, case_id=preferred.id)

    selected_ref = selected_detail.case.reference if selected_detail is not None else None
    rows_vm = [
        _format_case_row_vm(
            case,
            lang=lang,
            params=params,
            selected_ref=selected_ref,
            base_list_path=base_list_path,
            detail_base_path=detail_base_path,
            is_demo=is_demo,
            demo_actions_by_case=demo_actions_by_case,
        )
        for case in page_cases
    ]
    detail_vm = (
        _format_detail_vm(
            selected_detail,
            lang=lang,
            params=params,
            base_list_path=base_list_path,
            detail_base_path=detail_base_path,
            is_demo=is_demo,
            user=request.user,
            demo_actions=demo_actions_by_case.get(selected_detail.case.id, []),
            draft_note=draft_note,
            review_error=review_error,
            conflict_detected=conflict_detected,
        )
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

    review_state_options = [
        {
            "value": st,
            "label": _review_state_label(st, lang),
            "selected": params.review_state == st,
        }
        for st in (ReviewState.OPEN, ReviewState.IN_REVIEW, ReviewState.CLOSED)
    ]

    has_active_filters = bool(params.reason or params.q or params.review_state)
    focus_ref = (request.GET.get("focus") or "").strip().upper()

    def _url_with(**kwargs: Any) -> str:
        qs = _build_query_string(lang=lang, params=params, demo=is_demo, **kwargs)
        return f"{base_list_path}?{qs}" if qs else base_list_path

    # In-memory Meridian diverging bar chart geometry (0 extra SQL queries, pure SVG attributes).
    chart_slice = page_cases[:10]
    max_side_mag = (
        max(
            (
                max(abs(c.bank_total_cents or 0), abs(c.ledger_total_cents or 0))
                for c in chart_slice
            ),
            default=1,
        )
        or 1
    )
    chart_bars: list[dict[str, Any]] = []
    for case, row_vm in zip(chart_slice, rows_vm[:10], strict=True):
        bank_h = (
            max(4, int(round((abs(case.bank_total_cents) / max_side_mag) * 46)))
            if case.bank_total_cents is not None
            else 0
        )
        ledger_h = (
            max(4, int(round((abs(case.ledger_total_cents) / max_side_mag) * 46)))
            if case.ledger_total_cents is not None
            else 0
        )
        chart_bars.append(
            {
                "id": row_vm["id"],
                "reference": case.reference,
                "delta_cents": case.delta_cents,
                "delta_display": row_vm["delta_display"],
                "bank_h": bank_h,
                "bank_y": 53 - bank_h,
                "ledger_h": ledger_h,
                "select_url": row_vm["select_url"],
                "standalone_url": row_vm["standalone_url"],
                "is_selected": row_vm["is_selected"],
            }
        )

    reason_chips = [
        {
            "value": "",
            "label": t["filter_reason_all"],
            "active": params.reason == "",
            "url": _url_with(reason_override="", page_override=1),
        }
    ] + [
        {
            "value": opt["value"],
            "label": opt["label"],
            "active": bool(opt["selected"]),
            "url": _url_with(
                tab_override="all" if opt["value"] == CaseReason.MATCHED else params.tab,
                reason_override=opt["value"],
                page_override=1,
            ),
        }
        for opt in reason_options
        if opt["value"] != CaseReason.MATCHED or params.tab == "all"
    ]

    prev_url = (
        _url_with(page_override=list_result.page_obj.previous_page_number())
        if list_result.page_obj.has_previous()
        else ""
    )
    next_url = (
        _url_with(page_override=list_result.page_obj.next_page_number())
        if list_result.page_obj.has_next()
        else ""
    )

    current_qs = _build_query_string(lang=lang, params=params, demo=is_demo)
    export_base_path = f"/abgleich/{run.id}/export/" if not is_demo else "/demo/export/"
    details_path = f"/abgleich/{run.id}/ergebnis/" if not is_demo else "/ergebnis/"

    active_membership = (
        get_active_membership(request.user, run.organization_id) if is_authenticated_staff else None
    )
    user_can_export = is_demo or (
        active_membership is not None
        and active_membership.role in {MembershipRole.ANALYST.value, MembershipRole.REVIEWER.value}
    )

    context = {
        "lang": lang,
        "t": t,
        "active_nav": "reconciliation",
        "is_demo_mode": is_demo,
        "is_authenticated_staff": is_authenticated_staff,
        "can_import": can_import,
        "can_export": user_can_export,
        "base_list_path": base_list_path,
        "run_vm": _build_run_summary_vm(run, lang, closed_count=list_result.closed_count),
        "staff_runs": staff_runs or [],
        "params": params,
        "rows": rows_vm,
        "detail": detail_vm,
        "filtered_count": list_result.filtered_count,
        "total_count": list_result.total_count,
        "review_count": list_result.open_review_count,
        "closed_count": list_result.closed_count,
        "matched_count": list_result.matched_count,
        "has_active_filters": has_active_filters,
        "has_demo_actions": has_demo_actions,
        "reason_options": reason_options,
        "reason_chips": reason_chips,
        "chart_bars": chart_bars,
        "review_state_options": review_state_options,
        "page_obj": list_result.page_obj,
        "prev_url": prev_url,
        "next_url": next_url,
        "focus_ref": focus_ref,
        "tab_review_url": _url_with(
            tab_override="review",
            reason_override="" if params.reason == CaseReason.MATCHED else params.reason,
            review_state_override=(
                "" if params.review_state == ReviewState.CLOSED else params.review_state
            ),
            page_override=1,
        ),
        "tab_all_url": _url_with(tab_override="all", page_override=1),
        "reset_filters_url": _url_with(
            reason_override="",
            review_state_override="",
            q_override="",
            page_override=1,
        ),
        "export_de_url": (
            f"{export_base_path}?profile=DE-1" + (f"&{current_qs}" if current_qs else "")
        ),
        "export_en_url": (
            f"{export_base_path}?profile=EN-1" + (f"&{current_qs}" if current_qs else "")
        ),
        "run_details_url": (
            f"{details_path}"
            + (f"?lang={lang}" if lang != "de" else "")
            + ("&demo=1" if (is_demo and lang != "de") else ("?demo=1" if is_demo else ""))
        ),
        "lang_de_url": base_list_path
        + "?"
        + _build_query_string(lang="de", params=params, demo=is_demo, case_ref=selected_ref),
        "lang_en_url": base_list_path
        + "?"
        + _build_query_string(lang="en", params=params, demo=is_demo, case_ref=selected_ref),
    }
    return render(request, "web/abgleich.html", context, status=http_status)


def reconciliation_overview(request: HttpRequest) -> HttpResponse:
    """Render the public synthetic demo reconciliation overview (/?demo=1 or /)."""
    run = get_demo_baseline_run()
    return _render_reconciliation_page(
        request,
        run=run,
        is_demo=True,
        base_list_path="/",
        detail_base_path="/demo/cases/",
    )


def demo_case_detail(request: HttpRequest, case_id: UUID) -> HttpResponse:
    """Dedicated demo case detail view for mobile (<1200px), direct links, and no-JS."""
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
        raise Http404("Case not found.")

    demo_actions = get_demo_session_actions_by_case(request, run).get(case_id, [])
    detail_vm = _format_detail_vm(
        detail,
        lang=lang,
        params=params,
        base_list_path="/",
        detail_base_path="/demo/cases/",
        is_demo=True,
        user=request.user,
        demo_actions=demo_actions,
    )
    case_ref = detail.case.reference

    return render(
        request,
        "web/case_detail.html",
        {
            "lang": lang,
            "t": t,
            "active_nav": "reconciliation",
            "is_demo_mode": True,
            "is_authenticated_staff": False,
            "run_vm": _build_run_summary_vm(run, lang),
            "detail": detail_vm,
            "lang_de_url": (
                f"/demo/cases/{case_id}/?"
                + _build_query_string(lang="de", params=params, demo=True, case_ref=case_ref)
            ),
            "lang_en_url": (
                f"/demo/cases/{case_id}/?"
                + _build_query_string(lang="en", params=params, demo=True, case_ref=case_ref)
            ),
        },
    )


@require_POST
def demo_start_review_view(request: HttpRequest, case_id: UUID) -> HttpResponse:
    """Record a simulated demo note inside the visitor's isolated DemoSession only."""
    lang = resolve_lang(request.POST.get("lang") or request.GET.get("lang"))
    t = TRANSLATIONS[lang]
    raw_note = request.POST.get("note") or ""
    return_query = request.POST.get("return_query") or f"demo=1&lang={lang}"
    is_standalone = request.POST.get("standalone") == "1"

    try:
        action = start_demo_case_review(request=request, case_id=case_id, note=raw_note)
        messages.success(request, t["review_started_msg"])
        if is_standalone:
            return redirect(f"/demo/cases/{case_id}/?{return_query}")
        return redirect(f"/?{return_query}&case={action.case.reference}")
    except DemoCaseNotFoundError as exc:
        raise Http404("Demo case not found.") from exc
    except (InvalidReviewNoteError, DemoActionLimitError) as exc:
        run = get_demo_baseline_run()
        if run is None:
            raise Http404("Demo baseline not available.") from exc
        detail = get_scoped_case_detail(run, case_id=case_id)
        if detail is None:
            raise Http404("Demo case not found.") from exc
        err_msg = t["review_note_invalid"] if isinstance(exc, InvalidReviewNoteError) else str(exc)
        return _render_reconciliation_page(
            request,
            run=run,
            is_demo=True,
            base_list_path="/",
            detail_base_path="/demo/cases/",
            override_case_ref=detail.case.reference,
            draft_note=raw_note,
            review_error=err_msg,
            http_status=400,
        )


@require_POST
def demo_reset_view(request: HttpRequest) -> HttpResponse:
    """Reset only the current visitor's simulated DemoSession actions."""
    lang = resolve_lang(request.POST.get("lang") or request.GET.get("lang"))
    t = TRANSLATIONS[lang]
    reset_demo_session(request)
    messages.info(request, t["demo_reset_done"])
    suffix = "&lang=en" if lang == "en" else ""
    return redirect(f"/?demo=1{suffix}")


def _get_scoped_staff_run(user: Any, run_id: UUID) -> Run | None:
    org_ids = get_user_organization_ids(user)
    if not org_ids:
        return None
    return (
        Run.objects.filter(
            id=run_id,
            organization_id__in=org_ids,
            organization__is_demo=False,
            status=RunStatus.COMPLETED,
        )
        .select_related("organization", "account", "import_pair")
        .first()
    )


def _list_staff_runs_switcher(user: Any, current_run_id: UUID, lang: str) -> list[dict[str, Any]]:
    org_ids = get_user_organization_ids(user)
    if not org_ids:
        return []
    runs = (
        Run.objects.filter(
            organization_id__in=org_ids,
            organization__is_demo=False,
            status=RunStatus.COMPLETED,
        )
        .select_related("account", "organization")
        .order_by("-created_at")[:15]
    )
    suffix = "?lang=en" if lang == "en" else ""
    return [
        {
            "id": str(r.id),
            "label": (
                f"{r.account.code} · {format_period_range(r.period_start, r.period_end, lang)}"
            ),
            "url": f"/abgleich/{r.id}/{suffix}",
            "is_current": r.id == current_run_id,
        }
        for r in runs
    ]


@login_required(login_url="/login/")
def staff_abgleich_index(request: HttpRequest) -> HttpResponse:
    """Redirect authenticated staff user to their organization's latest completed Run."""
    lang = resolve_lang(request.GET.get("lang"))
    t = TRANSLATIONS[lang]
    org_ids = get_user_organization_ids(request.user)
    if not org_ids:
        return HttpResponse(t["staff_forbidden_body"], status=403, content_type="text/plain")

    latest_run = (
        Run.objects.filter(
            organization_id__in=org_ids,
            organization__is_demo=False,
            status=RunStatus.COMPLETED,
        )
        .order_by("-created_at")
        .first()
    )
    suffix = "?lang=en" if lang == "en" else ""
    if latest_run is None:
        return redirect(f"/importe/{suffix}")
    return redirect(f"/abgleich/{latest_run.id}/{suffix}")


@login_required(login_url="/login/")
def staff_run_overview(request: HttpRequest, run_id: UUID) -> HttpResponse:
    """Organization-scoped staff reconciliation view with live human review actions."""
    lang = resolve_lang(request.GET.get("lang"))
    t = TRANSLATIONS[lang]
    if not get_user_organization_ids(request.user):
        return HttpResponse(t["staff_forbidden_body"], status=403, content_type="text/plain")

    run = _get_scoped_staff_run(request.user, run_id)
    if run is None:
        raise Http404("Run not found.")

    return _render_reconciliation_page(
        request,
        run=run,
        is_demo=False,
        base_list_path=f"/abgleich/{run.id}/",
        detail_base_path=f"/abgleich/{run.id}/cases/",
        staff_runs=_list_staff_runs_switcher(request.user, run.id, lang),
    )


@login_required(login_url="/login/")
def staff_case_detail(request: HttpRequest, run_id: UUID, case_id: UUID) -> HttpResponse:
    """Organization-scoped staff standalone case detail with full audit history."""
    lang = resolve_lang(request.GET.get("lang"))
    t = TRANSLATIONS[lang]
    if not get_user_organization_ids(request.user):
        return HttpResponse(t["staff_forbidden_body"], status=403, content_type="text/plain")

    run = _get_scoped_staff_run(request.user, run_id)
    if run is None:
        raise Http404("Run not found.")

    params = normalize_case_list_params(
        tab=request.GET.get("tab"),
        reason=request.GET.get("reason"),
        review_state=request.GET.get("review_state"),
        q=request.GET.get("q"),
        sort=request.GET.get("sort"),
        page=request.GET.get("page"),
        page_size=request.GET.get("page_size"),
    )
    detail = get_scoped_case_detail(run, case_id=case_id)
    if detail is None:
        raise Http404("Case not found.")

    detail_vm = _format_detail_vm(
        detail,
        lang=lang,
        params=params,
        base_list_path=f"/abgleich/{run.id}/",
        detail_base_path=f"/abgleich/{run.id}/cases/",
        is_demo=False,
        user=request.user,
    )
    case_ref = detail.case.reference

    return render(
        request,
        "web/case_detail.html",
        {
            "lang": lang,
            "t": t,
            "active_nav": "reconciliation",
            "is_demo_mode": False,
            "is_authenticated_staff": True,
            "run_vm": _build_run_summary_vm(run, lang),
            "detail": detail_vm,
            "lang_de_url": (
                f"/abgleich/{run.id}/cases/{case_id}/?"
                + _build_query_string(lang="de", params=params, demo=False, case_ref=case_ref)
            ),
            "lang_en_url": (
                f"/abgleich/{run.id}/cases/{case_id}/?"
                + _build_query_string(lang="en", params=params, demo=False, case_ref=case_ref)
            ),
        },
    )


@require_POST
def staff_case_review_action(
    request: HttpRequest,
    run_id: UUID,
    case_id: UUID,
) -> HttpResponse:
    """Execute one staff review transition (START, CLOSE, REOPEN) with version & SoD checks."""
    if not request.user.is_authenticated:
        return HttpResponse("Authentication required.", status=403, content_type="text/plain")

    lang = resolve_lang(request.POST.get("lang") or request.GET.get("lang"))
    t = TRANSLATIONS[lang]

    run = _get_scoped_staff_run(request.user, run_id)
    if run is None:
        raise Http404("Run not found.")

    action = (request.POST.get("action") or "").strip()
    raw_note = request.POST.get("note") or ""
    idempotency_key = (request.POST.get("idempotency_key") or "").strip()
    return_query = request.POST.get("return_query") or ""
    is_standalone = request.POST.get("standalone") == "1"

    try:
        expected_version = int(request.POST.get("version") or "0")
    except ValueError:
        return HttpResponse("Invalid version parameter.", status=400, content_type="text/plain")

    # Verify case actually belongs to the requested run_id.
    case_in_run = Case.objects.filter(
        id=case_id,
        run=run,
        organization_id=run.organization_id,
    ).first()
    if case_in_run is None:
        raise Http404("Case not found.")

    try:
        submit_review_transition(
            user=request.user,
            case_id=case_id,
            action=action,
            note=raw_note,
            expected_version=expected_version,
            idempotency_key=idempotency_key,
        )
        if action == ReviewAction.START_REVIEW:
            messages.success(request, t["review_started_msg"])
        elif action == ReviewAction.CLOSE_REVIEW:
            messages.success(request, t["review_closed_msg"])
        else:
            messages.success(request, t["review_reopened_msg"])

        if is_standalone:
            qs_suffix = f"?{return_query}" if return_query else ""
            return redirect(f"/abgleich/{run.id}/cases/{case_id}/{qs_suffix}")
        qs_suffix = f"?{return_query}" if return_query else f"?case={case_in_run.reference}"
        return redirect(f"/abgleich/{run.id}/{qs_suffix}")

    except ReviewCaseNotFoundError as exc:
        raise Http404("Case not found.") from exc
    except PermissionDenied as exc:
        return HttpResponse(str(exc), status=403, content_type="text/plain")
    except ReviewVersionConflictError:
        return _render_reconciliation_page(
            request,
            run=run,
            is_demo=False,
            base_list_path=f"/abgleich/{run.id}/",
            detail_base_path=f"/abgleich/{run.id}/cases/",
            staff_runs=_list_staff_runs_switcher(request.user, run.id, lang),
            override_case_ref=case_in_run.reference,
            draft_note=raw_note,
            review_error=t["review_version_conflict"],
            conflict_detected=True,
            http_status=409,
        )
    except IdempotencyConflictError:
        return HttpResponse(t["review_version_conflict"], status=409, content_type="text/plain")
    except (InvalidReviewNoteError, InvalidReviewTransitionError) as exc:
        err_msg = t["review_note_invalid"] if isinstance(exc, InvalidReviewNoteError) else str(exc)
        return _render_reconciliation_page(
            request,
            run=run,
            is_demo=False,
            base_list_path=f"/abgleich/{run.id}/",
            detail_base_path=f"/abgleich/{run.id}/cases/",
            staff_runs=_list_staff_runs_switcher(request.user, run.id, lang),
            override_case_ref=case_in_run.reference,
            draft_note=raw_note,
            review_error=err_msg,
            http_status=400,
        )


@login_required(login_url="/admin/login/")
def staff_workspace(request: HttpRequest) -> HttpResponse:
    """Protected internal area verifying deny-by-default staff organization boundary."""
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
            "active_nav": "reconciliation",
            "is_demo_mode": False,
            "is_authenticated_staff": True,
            "memberships": memberships,
            "lang_de_url": "/workspace/?lang=de",
            "lang_en_url": "/workspace/?lang=en",
        },
    )
