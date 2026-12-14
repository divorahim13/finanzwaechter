"""Layar D (Ergebnisdetails) and strict F04 CSV export views for Demo and Staff (M2-03)."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode
from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.accounts.models import MembershipRole
from apps.accounts.services import (
    get_active_membership,
    get_active_memberships,
    get_user_organization_ids,
)
from apps.demo.services import get_demo_baseline_run, get_demo_session_actions_by_case
from apps.reconciliation.models import CaseReason, Run, RunStatus
from apps.reporting.evidence import get_public_security_evidence
from apps.reporting.export import (
    F04_EXPORT_COLUMNS,
    build_export_filename,
    normalize_export_profile,
    render_f04_csv,
)
from apps.reporting.services import (
    build_run_reason_breakdown,
    format_audit_timestamp,
    format_cents_integer,
    format_eur_cents,
    format_period_range,
    normalize_case_list_params,
)
from apps.reviews.models import Review, ReviewState
from apps.web.i18n import TRANSLATIONS, reason_label, resolve_lang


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


def _render_run_details(
    request: HttpRequest,
    *,
    run: Run,
    is_demo: bool,
    back_list_path: str,
    details_path: str,
    export_base_path: str,
) -> HttpResponse:
    lang = resolve_lang(request.GET.get("lang"))
    t = TRANSLATIONS[lang]
    is_authenticated_staff = bool(not is_demo and getattr(request.user, "is_authenticated", False))
    can_import = bool(
        is_authenticated_staff
        and get_active_memberships(request.user).filter(role=MembershipRole.ANALYST).exists()
    )
    active_membership = (
        get_active_membership(request.user, run.organization_id) if is_authenticated_staff else None
    )
    can_export = is_demo or (
        active_membership is not None
        and active_membership.role in {MembershipRole.ANALYST.value, MembershipRole.REVIEWER.value}
    )

    breakdown = build_run_reason_breakdown(run)
    max_count = max((item.count for item in breakdown), default=1) or 1

    review_counts = {"OPEN": 0, "IN_REVIEW": 0, "CLOSED": 0}
    if is_demo:
        sim_map = get_demo_session_actions_by_case(request, run)
        in_rev = sum(1 for acts in sim_map.values() if acts)
        review_counts["IN_REVIEW"] = in_rev
        review_counts["OPEN"] = max(0, run.exception_cases - in_rev)
    else:
        for state in (ReviewState.OPEN, ReviewState.IN_REVIEW, ReviewState.CLOSED):
            review_counts[state] = Review.objects.filter(
                case__run=run,
                organization_id=run.organization_id,
                state=state,
            ).count()

    breakdown_vm: list[dict[str, Any]] = []
    for item in breakdown:
        q_dict: dict[str, str] = {"reason": item.reason}
        if is_demo:
            q_dict["demo"] = "1"
        if lang != "de":
            q_dict["lang"] = lang
        if item.reason == CaseReason.MATCHED:
            q_dict["tab"] = "all"
        pct = round((item.count / run.total_cases) * 100) if run.total_cases > 0 else 0
        breakdown_vm.append(
            {
                "reason": item.reason,
                "label": reason_label(item.reason, lang),
                "count": item.count,
                "pct": pct,
                "abs_delta_display": format_eur_cents(item.abs_delta_cents, lang),
                "abs_delta_cents_display": format_cents_integer(item.abs_delta_cents, lang),
                "net_delta_display": format_eur_cents(item.net_delta_cents, lang, signed=True),
                "filter_url": f"{back_list_path}?{urlencode(q_dict)}",
            }
        )

    clear_q = {"tab": "all"}
    if is_demo:
        clear_q["demo"] = "1"
    if lang != "de":
        clear_q["lang"] = lang

    run_vm = {
        "id": str(run.id),
        "account_code": run.account.code,
        "organization_name": run.organization.name,
        "period_display": format_period_range(run.period_start, run.period_end, lang),
        "currency": run.currency,
        "rule_version": run.rule_version,
        "profile": run.profile,
        "bank_input_rows": run.bank_input_rows,
        "ledger_input_rows": run.ledger_input_rows,
        "bank_duplicate_rows": run.bank_duplicate_rows,
        "ledger_duplicate_rows": run.ledger_duplicate_rows,
        "bank_unique_rows": run.bank_unique_rows,
        "ledger_unique_rows": run.ledger_unique_rows,
        "total_unique_rows": run.bank_unique_rows + run.ledger_unique_rows,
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
        "processing_duration_ms": run.processing_duration_ms,
        "control_passed": run.control_passed,
        "completed_at_display": format_audit_timestamp(run.completed_at, lang),
    }

    return render(
        request,
        "web/ergebnisdetails.html",
        {
            "lang": lang,
            "t": t,
            "active_nav": "run_details",
            "is_demo_mode": is_demo,
            "is_authenticated_staff": is_authenticated_staff,
            "can_import": can_import,
            "can_export": can_export,
            "run_vm": run_vm,
            "breakdown": breakdown_vm,
            "max_count": max_count,
            "review_counts": review_counts,
            "clear_filter_url": f"{back_list_path}?{urlencode(clear_q)}",
            "back_list_url": (
                f"{back_list_path}?demo=1" + ("&lang=en" if lang == "en" else "")
                if is_demo
                else f"{back_list_path}" + ("?lang=en" if lang == "en" else "")
            ),
            "export_de_url": f"{export_base_path}?profile=DE-1&tab=all",
            "export_en_url": f"{export_base_path}?profile=EN-1&tab=all",
            "run_details_url": details_path + ("?demo=1" if is_demo else ""),
            "lang_de_url": details_path + ("?demo=1&lang=de" if is_demo else "?lang=de"),
            "lang_en_url": details_path + ("?demo=1&lang=en" if is_demo else "?lang=en"),
        },
    )


@require_GET
def demo_run_details_view(request: HttpRequest) -> HttpResponse:
    """Layar D (Ergebnisdetails) for the synthetic demo run."""
    run = get_demo_baseline_run()
    if run is None:
        raise Http404("Demo baseline not available.")
    return _render_run_details(
        request,
        run=run,
        is_demo=True,
        back_list_path="/",
        details_path="/ergebnis/",
        export_base_path="/demo/export/",
    )


@login_required(login_url="/login/")
@require_GET
def staff_run_details_view(request: HttpRequest, run_id: UUID) -> HttpResponse:
    """Organization-scoped Layar D (Ergebnisdetails) for a staff Run."""
    lang = resolve_lang(request.GET.get("lang"))
    t = TRANSLATIONS[lang]
    if not get_user_organization_ids(request.user):
        return HttpResponse(t["staff_forbidden_body"], status=403, content_type="text/plain")
    run = _get_scoped_staff_run(request.user, run_id)
    if run is None:
        raise Http404("Run not found.")
    return _render_run_details(
        request,
        run=run,
        is_demo=False,
        back_list_path=f"/abgleich/{run.id}/",
        details_path=f"/abgleich/{run.id}/ergebnis/",
        export_base_path=f"/abgleich/{run.id}/export/",
    )


@require_GET
def demo_export_csv_view(request: HttpRequest) -> HttpResponse:
    """F04 CSV export for the synthetic demo run using active filter & sort across all pages."""
    run = get_demo_baseline_run()
    if run is None:
        raise Http404("Demo baseline not available.")

    lang = resolve_lang(request.GET.get("lang"))
    profile = normalize_export_profile(request.GET.get("profile"), lang)
    params = normalize_case_list_params(
        tab=request.GET.get("tab"),
        reason=request.GET.get("reason"),
        q=request.GET.get("q"),
        sort=request.GET.get("sort"),
    )
    demo_actions = get_demo_session_actions_by_case(request, run)
    csv_text, _ = render_f04_csv(
        run=run,
        params=params,
        profile=profile,
        demo_actions_by_case=demo_actions,
    )
    filename = build_export_filename(run, profile)
    response = HttpResponse(csv_text, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required(login_url="/login/")
@require_GET
def staff_export_csv_view(request: HttpRequest, run_id: UUID) -> HttpResponse:
    """Organization-scoped F04 CSV export (Analysts & Reviewers only; Operators receive 403)."""
    lang = resolve_lang(request.GET.get("lang"))
    t = TRANSLATIONS[lang]
    run = _get_scoped_staff_run(request.user, run_id)
    if run is None:
        raise Http404("Run not found.")

    membership = get_active_membership(request.user, run.organization_id)
    if membership is None or membership.role not in {
        MembershipRole.ANALYST.value,
        MembershipRole.REVIEWER.value,
    }:
        return HttpResponse(t["staff_forbidden_body"], status=403, content_type="text/plain")

    profile = normalize_export_profile(request.GET.get("profile"), lang)
    params = normalize_case_list_params(
        tab=request.GET.get("tab"),
        reason=request.GET.get("reason"),
        review_state=request.GET.get("review_state"),
        q=request.GET.get("q"),
        sort=request.GET.get("sort"),
    )
    csv_text, _ = render_f04_csv(
        run=run,
        params=params,
        profile=profile,
    )
    filename = build_export_filename(run, profile)
    response = HttpResponse(csv_text, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["X-Content-Type-Options"] = "nosniff"
    return response


@require_GET
def security_evidence_view(request: HttpRequest) -> HttpResponse:
    """Layar E (/nachweise/) — Public sanitized 8-control security register & F04 exercise card."""
    lang = resolve_lang(request.GET.get("lang"))
    t = TRANSLATIONS[lang]
    is_staff = bool(
        getattr(request.user, "is_authenticated", False)
        and get_active_memberships(request.user).exists()
    )
    from_case = (request.GET.get("from_case") or "").strip().upper()[:35]

    demo_run = get_demo_baseline_run()
    records = get_public_security_evidence()

    controls_vm = [
        {
            "control_id": rec.control_id,
            "priority": rec.priority,
            "priority_label": t.get(f"ev_priority_{rec.priority}", rec.priority),
            "category": rec.category,
            "status": rec.status,
            "status_label": t.get(f"ev_status_{rec.status}", rec.status),
            "automated_tested": rec.automated_tested,
            "manual_verified": rec.manual_verified,
            "is_exercise": rec.is_exercise,
            "kind_label": t["ev_kind_exercise"] if rec.is_exercise else t["ev_kind_real"],
            "title": rec.title_de if lang == "de" else rec.title_en,
            "summary": rec.summary_de if lang == "de" else rec.summary_en,
            "evidence": rec.evidence_de if lang == "de" else rec.evidence_en,
            "test_references": rec.test_references,
            "release_revision": rec.release_revision,
            "verified_at_display": format_audit_timestamp(rec.verified_at, lang),
        }
        for rec in records
    ]

    back_query = {"demo": "1"}
    if lang != "de":
        back_query["lang"] = lang
    if from_case:
        back_query["case"] = from_case

    run_vm = None
    if demo_run is not None:
        run_vm = {
            "id": str(demo_run.id),
            "account_code": demo_run.account.code,
            "period_display": format_period_range(demo_run.period_start, demo_run.period_end, lang),
            "rule_version": demo_run.rule_version,
            "profile": demo_run.profile,
            "bank_total_display": format_eur_cents(demo_run.bank_total_cents, lang),
            "bank_total_cents_display": format_cents_integer(demo_run.bank_total_cents, lang),
            "ledger_total_display": format_eur_cents(demo_run.ledger_total_cents, lang),
            "ledger_total_cents_display": format_cents_integer(demo_run.ledger_total_cents, lang),
            "net_delta_display": format_eur_cents(demo_run.net_delta_cents, lang, signed=True),
            "net_delta_cents_display": format_cents_integer(
                demo_run.net_delta_cents, lang, signed=True
            ),
            "abs_delta_display": format_eur_cents(demo_run.abs_delta_sum_cents, lang),
            "abs_delta_cents_display": format_cents_integer(demo_run.abs_delta_sum_cents, lang),
            "total_unique_rows": demo_run.bank_unique_rows + demo_run.ledger_unique_rows,
            "processing_duration_ms": demo_run.processing_duration_ms,
            "completed_at_display": format_audit_timestamp(demo_run.completed_at, lang),
        }

    return render(
        request,
        "web/nachweise.html",
        {
            "lang": lang,
            "t": t,
            "active_nav": "evidence",
            "is_demo_mode": not is_staff,
            "is_authenticated_staff": is_staff,
            "run_vm": run_vm,
            "controls": controls_vm,
            "f04_columns": F04_EXPORT_COLUMNS,
            "from_case": from_case,
            "back_url": f"/?{urlencode(back_query)}",
            "lang_de_url": "/nachweise/?lang=de" + (f"&from_case={from_case}" if from_case else ""),
            "lang_en_url": "/nachweise/?lang=en" + (f"&from_case={from_case}" if from_case else ""),
        },
    )
