"""DRF v1 API endpoints sharing the exact same domain services as HTML views and CSV export.

Public visitors may inspect the fixed synthetic demo baseline run and test isolated
demo review actions; staff endpoints enforce active organization membership, roles,
CSRF, optimistic locking, and idempotency keys.
"""

from __future__ import annotations

from datetime import UTC
from typing import Any
from uuid import UUID

from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from drf_spectacular.utils import OpenApiParameter, extend_schema
from drf_spectacular.views import SpectacularAPIView
from rest_framework import parsers, permissions
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.idempotency import IdempotencyConflictError
from apps.accounts.models import Account, MembershipRole
from apps.accounts.services import (
    get_active_membership,
    get_active_memberships,
    get_user_organization_ids,
)
from apps.demo.services import (
    DemoActionLimitError,
    DemoCaseNotFoundError,
    get_demo_baseline_run,
    get_demo_session_actions_by_case,
    reset_demo_session,
    start_demo_case_review,
)
from apps.imports.services import (
    PreviewExpiredError,
    PreviewNotFoundError,
    PreviewProcessingConflictError,
    PreviewVersionConflictError,
    confirm_import_preview,
    create_import_preview,
)
from apps.imports.validator import MAX_ERROR_EXAMPLES, MAX_FILE_BYTES
from apps.reconciliation.models import Case, Run, RunStatus
from apps.reconciliation.services import (
    DuplicateApprovalRequiredError,
    ImportValidationFailedError,
)
from apps.reporting.export import (
    build_export_filename,
    normalize_export_profile,
    render_f04_csv,
)
from apps.reporting.services import (
    ALLOWED_PAGE_SIZES,
    ALLOWED_REASONS,
    ALLOWED_REVIEW_STATES,
    ALLOWED_SORT_FIELDS,
    format_audit_timestamp,
    format_cents_integer,
    format_eur_cents,
    format_period_range,
    get_scoped_case_detail,
    list_run_cases,
    normalize_case_list_params,
)
from apps.reviews.models import Review, ReviewState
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

from .exceptions import build_api_error_response
from .serializers import (
    ApiErrorEnvelopeSerializer,
    CaseDetailSerializer,
    CaseListResponseSerializer,
    DemoReviewApiSerializer,
    ImportConfirmApiSerializer,
    ImportUploadApiSerializer,
    ReviewEventSerializer,
    RunSummarySerializer,
    StaffReviewApiSerializer,
)

STAFF_ONLY_PATH_PREFIXES: tuple[str, ...] = ("/api/v1/imports/",)


def _iso_utc(dt: Any) -> str | None:
    if dt is None:
        return None
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _review_label(state: str, lang: str) -> str:
    if not state:
        return ""
    return TRANSLATIONS[lang].get(f"review_state_{state}", state)


def _get_accessible_run(user: Any, run_id: UUID) -> Run | None:
    """Return Run if it is the public demo baseline OR inside user's active organization."""
    run = (
        Run.objects.filter(id=run_id, status=RunStatus.COMPLETED)
        .select_related("organization", "account")
        .first()
    )
    if run is None:
        return None
    if run.organization.is_demo and run.is_demo_baseline:
        return run
    org_ids = get_user_organization_ids(user)
    if run.organization_id in org_ids:
        return run
    return None


def _get_accessible_case_and_run(user: Any, case_id: UUID) -> tuple[Case, Run] | None:
    """Return (Case, Run) if parent run is public demo baseline or in user's active org."""
    case = (
        Case.objects.filter(id=case_id, run__status=RunStatus.COMPLETED)
        .select_related("run", "run__organization", "run__account", "organization")
        .first()
    )
    if case is None:
        return None
    run = case.run
    if run.organization.is_demo and run.is_demo_baseline:
        return case, run
    org_ids = get_user_organization_ids(user)
    if case.organization_id in org_ids and run.organization_id == case.organization_id:
        return case, run
    return None


class RunDetailApiView(APIView):
    """GET /api/v1/runs/{run_id}/ — Summary, controls, counts, and actual Pandas runtime."""

    permission_classes = [permissions.AllowAny]

    @extend_schema(
        tags=["Runs"],
        summary="Get reconciliation run summary and FW-1 control totals",
        parameters=[
            OpenApiParameter("lang", str, description="Display language ('de' or 'en')"),
        ],
        responses={200: RunSummarySerializer, 404: ApiErrorEnvelopeSerializer},
    )
    def get(self, request: Request, run_id: UUID) -> Response:
        lang = resolve_lang(request.query_params.get("lang"))
        run = _get_accessible_run(request.user, run_id)
        if run is None:
            return build_api_error_response(
                code="NOT_FOUND",
                message="Reconciliation run not found.",
                status_code=404,
            )

        closed_cases = 0
        if not run.organization.is_demo:
            closed_cases = Review.objects.filter(
                case__run=run,
                organization_id=run.organization_id,
                state=ReviewState.CLOSED,
            ).count()

        payload = {
            "id": str(run.id),
            "organization": run.organization.name,
            "account_code": run.account.code,
            "period_start": run.period_start,
            "period_end": run.period_end,
            "period_display": format_period_range(run.period_start, run.period_end, lang),
            "profile": run.profile,
            "currency": run.currency,
            "rule_version": run.rule_version,
            "status": run.status,
            "is_demo": run.organization.is_demo,
            "bank_input_rows": run.bank_input_rows,
            "ledger_input_rows": run.ledger_input_rows,
            "bank_duplicate_rows": run.bank_duplicate_rows,
            "ledger_duplicate_rows": run.ledger_duplicate_rows,
            "bank_unique_rows": run.bank_unique_rows,
            "ledger_unique_rows": run.ledger_unique_rows,
            "total_cases": run.total_cases,
            "matched_cases": run.matched_cases,
            "exception_cases": run.exception_cases,
            "closed_cases": closed_cases,
            "bank_total_cents": run.bank_total_cents,
            "ledger_total_cents": run.ledger_total_cents,
            "net_delta_cents": run.net_delta_cents,
            "abs_delta_sum_cents": run.abs_delta_sum_cents,
            "control_passed": run.control_passed,
            "processing_duration_ms": run.processing_duration_ms,
            "completed_at_utc": _iso_utc(run.completed_at),
        }
        return Response(RunSummarySerializer(payload).data, status=200)


class RunCasesListApiView(APIView):
    """GET /api/v1/runs/{run_id}/cases/ — Filtered, sorted, paginated cases with global totals."""

    permission_classes = [permissions.AllowAny]

    @extend_schema(
        tags=["Runs"],
        summary="List filtered and paginated cases for a reconciliation run",
        parameters=[
            OpenApiParameter("tab", str, description="'review' (default) or 'all'"),
            OpenApiParameter("reason", str, description="FW-1 reason code filter"),
            OpenApiParameter("review_state", str, description="OPEN, IN_REVIEW, or CLOSED"),
            OpenApiParameter("q", str, description="Reference substring search"),
            OpenApiParameter(
                "sort", str, description="reference, -reference, delta, -delta, reason, -reason"
            ),
            OpenApiParameter("page", int, description="1-based page number"),
            OpenApiParameter("page_size", int, description="25 (default), 50, or 100"),
            OpenApiParameter("lang", str, description="Display language ('de' or 'en')"),
        ],
        responses={
            200: CaseListResponseSerializer,
            400: ApiErrorEnvelopeSerializer,
            404: ApiErrorEnvelopeSerializer,
        },
    )
    def get(self, request: Request, run_id: UUID) -> Response:
        lang = resolve_lang(request.query_params.get("lang"))
        run = _get_accessible_run(request.user, run_id)
        if run is None:
            return build_api_error_response(
                code="NOT_FOUND",
                message="Reconciliation run not found.",
                status_code=404,
            )

        # Explicitly validate strict API allowlists (F05 / AT13).
        raw_sort = request.query_params.get("sort")
        if raw_sort and raw_sort not in ALLOWED_SORT_FIELDS:
            return build_api_error_response(
                code="INVALID_SORT",
                message="Unsupported sort parameter.",
                status_code=400,
                field_errors={"sort": ["Allowed values: " + ", ".join(ALLOWED_SORT_FIELDS)]},
            )
        raw_reason = request.query_params.get("reason")
        if raw_reason and raw_reason not in ALLOWED_REASONS:
            return build_api_error_response(
                code="INVALID_REASON",
                message="Unsupported reason filter.",
                status_code=400,
                field_errors={"reason": ["Invalid FW-1 reason code."]},
            )
        raw_rstate = request.query_params.get("review_state")
        if raw_rstate and raw_rstate not in ALLOWED_REVIEW_STATES:
            return build_api_error_response(
                code="INVALID_REVIEW_STATE",
                message="Unsupported review_state filter.",
                status_code=400,
                field_errors={"review_state": ["Invalid review_state value."]},
            )
        raw_page_size = request.query_params.get("page_size")
        if raw_page_size:
            try:
                ps_int = int(raw_page_size)
            except ValueError:
                ps_int = -1
            if ps_int not in ALLOWED_PAGE_SIZES:
                return build_api_error_response(
                    code="INVALID_PAGE_SIZE",
                    message="page_size must be one of 25, 50, or 100.",
                    status_code=400,
                    field_errors={"page_size": ["Allowed values: 25, 50, 100."]},
                )

        params = normalize_case_list_params(
            tab=request.query_params.get("tab"),
            reason=raw_reason,
            review_state=raw_rstate,
            q=request.query_params.get("q"),
            sort=raw_sort,
            page=request.query_params.get("page"),
            page_size=raw_page_size,
        )
        list_result = list_run_cases(run, params)
        is_demo = run.organization.is_demo
        demo_actions = get_demo_session_actions_by_case(request._request, run) if is_demo else {}

        items: list[dict[str, Any]] = []
        for case in list_result.page_obj.object_list:
            rev_code = ""
            if case.is_exception:
                if is_demo:
                    rev_code = (
                        ReviewState.IN_REVIEW if demo_actions.get(case.id) else ReviewState.OPEN
                    )
                else:
                    try:
                        rev_code = case.review.state
                    except Review.DoesNotExist:
                        rev_code = ReviewState.OPEN
            items.append(
                {
                    "id": str(case.id),
                    "run_id": str(run.id),
                    "reference": case.reference,
                    "reason": case.reason,
                    "reason_label": reason_label(case.reason, lang),
                    "is_exception": case.is_exception,
                    "has_date_mismatch": case.has_date_mismatch,
                    "review_state": rev_code,
                    "review_state_label": _review_label(rev_code, lang),
                    "bank_row_count": case.bank_row_count,
                    "ledger_row_count": case.ledger_row_count,
                    "bank_total_cents": case.bank_total_cents,
                    "ledger_total_cents": case.ledger_total_cents,
                    "delta_cents": case.delta_cents,
                    "delta_display": format_eur_cents(case.delta_cents, lang, signed=True),
                    "currency": case.currency,
                }
            )

        payload = {
            "results": items,
            "count": list_result.filtered_count,
            "page": list_result.page_obj.number,
            "page_size": params.page_size,
            "sort": params.sort,
            "run_totals": {
                "total_cases": run.total_cases,
                "matched_cases": run.matched_cases,
                "exception_cases": run.exception_cases,
                "open_review_cases": list_result.open_review_count,
                "closed_cases": list_result.closed_count,
                "bank_total_cents": run.bank_total_cents,
                "ledger_total_cents": run.ledger_total_cents,
                "net_delta_cents": run.net_delta_cents,
                "abs_delta_sum_cents": run.abs_delta_sum_cents,
                "currency": run.currency,
            },
        }
        return Response(CaseListResponseSerializer(payload).data, status=200)


class CaseDetailApiView(APIView):
    """GET /api/v1/cases/{case_id}/ — Full case detail, source rows, review state & events."""

    permission_classes = [permissions.AllowAny]

    @extend_schema(
        tags=["Cases"],
        summary="Inspect one case with traceable bank and ledger source rows",
        parameters=[
            OpenApiParameter("lang", str, description="Display language ('de' or 'en')"),
        ],
        responses={200: CaseDetailSerializer, 404: ApiErrorEnvelopeSerializer},
    )
    def get(self, request: Request, case_id: UUID) -> Response:
        lang = resolve_lang(request.query_params.get("lang"))
        pair = _get_accessible_case_and_run(request.user, case_id)
        if pair is None:
            return build_api_error_response(
                code="NOT_FOUND",
                message="Case not found.",
                status_code=404,
            )
        _, run = pair
        detail = get_scoped_case_detail(run, case_id=case_id)
        if detail is None:
            return build_api_error_response(
                code="NOT_FOUND",
                message="Case not found.",
                status_code=404,
            )

        case = detail.case
        is_demo = run.organization.is_demo
        review_state = ""
        review_version = 1
        allowed_actions: list[str] = []
        events_data: list[dict[str, Any]] = []

        if case.is_exception:
            if is_demo:
                sim_actions = get_demo_session_actions_by_case(request._request, run).get(
                    case.id, []
                )
                review_state = ReviewState.IN_REVIEW if sim_actions else ReviewState.OPEN
                allowed_actions = [ReviewAction.START_REVIEW]
                events_data = [
                    {
                        "id": str(act.id),
                        "version": idx + 1,
                        "actor": TRANSLATIONS[lang]["demo_sim_badge"],
                        "actor_role": "DEMO",
                        "from_state": ReviewState.OPEN,
                        "to_state": ReviewState.IN_REVIEW,
                        "to_state_label": _review_label(ReviewState.IN_REVIEW, lang),
                        "note": act.note,
                        "created_at_utc": _iso_utc(act.created_at) or "",
                        "created_at_display": format_audit_timestamp(act.created_at, lang),
                    }
                    for idx, act in enumerate(sim_actions)
                ]
            else:
                rev = detail.review
                review_state = rev.state if rev is not None else ReviewState.OPEN
                review_version = rev.version if rev is not None else 1
                allowed_actions = get_allowed_review_actions(request.user, case, rev)
                events_data = [
                    {
                        "id": str(ev.id),
                        "version": ev.version,
                        "actor": ev.actor.get_username(),
                        "actor_role": ev.actor_role,
                        "from_state": ev.from_state,
                        "to_state": ev.to_state,
                        "to_state_label": _review_label(ev.to_state, lang),
                        "note": ev.note,
                        "created_at_utc": _iso_utc(ev.created_at) or "",
                        "created_at_display": format_audit_timestamp(ev.created_at, lang),
                    }
                    for ev in detail.review_events
                ]

        payload = {
            "id": str(case.id),
            "run_id": str(run.id),
            "reference": case.reference,
            "reason": case.reason,
            "reason_label": reason_label(case.reason, lang),
            "is_exception": case.is_exception,
            "has_date_mismatch": case.has_date_mismatch,
            "explanation": build_case_explanation(case, lang),
            "bank_row_count": case.bank_row_count,
            "ledger_row_count": case.ledger_row_count,
            "bank_total_cents": case.bank_total_cents,
            "ledger_total_cents": case.ledger_total_cents,
            "bank_total_display": format_eur_cents(case.bank_total_cents, lang),
            "ledger_total_display": format_eur_cents(case.ledger_total_cents, lang),
            "delta_cents": case.delta_cents,
            "delta_display": format_eur_cents(case.delta_cents, lang, signed=True),
            "delta_cents_display": format_cents_integer(case.delta_cents, lang, signed=True),
            "currency": case.currency,
            "review_state": review_state,
            "review_state_label": _review_label(review_state, lang),
            "review_version": review_version,
            "allowed_actions": allowed_actions,
            "is_demo": is_demo,
            "bank_rows": [
                {
                    "source_id": r.source_id,
                    "side": r.side,
                    "line_number": r.line_number,
                    "booking_date": r.booking_date,
                    "reference": r.reference,
                    "amount_cents": r.amount_cents,
                    "currency": r.currency,
                }
                for r in detail.bank_rows
            ],
            "ledger_rows": [
                {
                    "source_id": r.source_id,
                    "side": r.side,
                    "line_number": r.line_number,
                    "booking_date": r.booking_date,
                    "reference": r.reference,
                    "amount_cents": r.amount_cents,
                    "currency": r.currency,
                }
                for r in detail.ledger_rows
            ],
            "events": events_data,
        }
        return Response(CaseDetailSerializer(payload).data, status=200)


class CaseEventsApiView(APIView):
    """GET /api/v1/cases/{case_id}/events/ — Ordered review audit log (or visitor demo log)."""

    permission_classes = [permissions.AllowAny]

    @extend_schema(
        tags=["Cases"],
        summary="List ordered review events for one case",
        parameters=[
            OpenApiParameter("lang", str, description="Display language ('de' or 'en')"),
        ],
        responses={200: ReviewEventSerializer(many=True), 404: ApiErrorEnvelopeSerializer},
    )
    def get(self, request: Request, case_id: UUID) -> Response:
        lang = resolve_lang(request.query_params.get("lang"))
        pair = _get_accessible_case_and_run(request.user, case_id)
        if pair is None:
            return build_api_error_response(
                code="NOT_FOUND",
                message="Case not found.",
                status_code=404,
            )
        case, run = pair
        if run.organization.is_demo:
            sim_actions = get_demo_session_actions_by_case(request._request, run).get(case.id, [])
            events_data = [
                {
                    "id": str(act.id),
                    "version": idx + 1,
                    "actor": TRANSLATIONS[lang]["demo_sim_badge"],
                    "actor_role": "DEMO",
                    "from_state": ReviewState.OPEN,
                    "to_state": ReviewState.IN_REVIEW,
                    "to_state_label": _review_label(ReviewState.IN_REVIEW, lang),
                    "note": act.note,
                    "created_at_utc": _iso_utc(act.created_at) or "",
                    "created_at_display": format_audit_timestamp(act.created_at, lang),
                }
                for idx, act in enumerate(sim_actions)
            ]
        else:
            detail = get_scoped_case_detail(run, case_id=case.id)
            if detail is None:
                return build_api_error_response(
                    code="NOT_FOUND",
                    message="Case not found.",
                    status_code=404,
                )
            events_data = [
                {
                    "id": str(ev.id),
                    "version": ev.version,
                    "actor": ev.actor.get_username(),
                    "actor_role": ev.actor_role,
                    "from_state": ev.from_state,
                    "to_state": ev.to_state,
                    "to_state_label": _review_label(ev.to_state, lang),
                    "note": ev.note,
                    "created_at_utc": _iso_utc(ev.created_at) or "",
                    "created_at_display": format_audit_timestamp(ev.created_at, lang),
                }
                for ev in detail.review_events
            ]
        return Response(ReviewEventSerializer(events_data, many=True).data, status=200)


class RunExportApiView(APIView):
    """GET /api/v1/runs/{run_id}/export/ — Strict F04 CSV export matching active filters."""

    permission_classes = [permissions.AllowAny]

    @extend_schema(
        tags=["Runs"],
        summary="Export filtered run cases as F04 CSV (DE-1 or EN-1, zero free-text fields)",
        parameters=[
            OpenApiParameter("profile", str, description="'DE-1' (semicolon) or 'EN-1' (comma)"),
            OpenApiParameter("tab", str, description="'review' or 'all'"),
            OpenApiParameter("reason", str, description="Optional FW-1 reason filter"),
            OpenApiParameter("q", str, description="Optional reference filter"),
            OpenApiParameter("sort", str, description="Allowed sort field"),
        ],
        responses={200: bytes, 403: ApiErrorEnvelopeSerializer, 404: ApiErrorEnvelopeSerializer},
    )
    def get(self, request: Request, run_id: UUID) -> HttpResponse:
        lang = resolve_lang(request.query_params.get("lang"))
        run = _get_accessible_run(request.user, run_id)
        if run is None:
            return build_api_error_response(
                code="NOT_FOUND",
                message="Reconciliation run not found.",
                status_code=404,
            )

        if not run.organization.is_demo:
            membership = get_active_membership(request.user, run.organization_id)
            if membership is None or membership.role not in {
                MembershipRole.ANALYST.value,
                MembershipRole.REVIEWER.value,
            }:
                return build_api_error_response(
                    code="PERMISSION_DENIED",
                    message="Export is permitted only for Analysts and Reviewers.",
                    status_code=403,
                )

        profile = normalize_export_profile(request.query_params.get("profile"), lang)
        params = normalize_case_list_params(
            tab=request.query_params.get("tab"),
            reason=request.query_params.get("reason"),
            review_state=request.query_params.get("review_state"),
            q=request.query_params.get("q"),
            sort=request.query_params.get("sort"),
        )
        demo_actions = (
            get_demo_session_actions_by_case(request._request, run)
            if run.organization.is_demo
            else None
        )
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


class StaffImportCreateApiView(APIView):
    """POST /api/v1/imports/ — Staff Analyst uploads two DE-1 CSV files into a 30-min preview."""

    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [parsers.MultiPartParser, parsers.FormParser]

    @extend_schema(
        tags=["Staff Imports"],
        summary="[Staff Analyst] Upload and validate two DE-1 CSV files into a preview",
        request=ImportUploadApiSerializer,
        responses={
            201: dict,
            400: ApiErrorEnvelopeSerializer,
            403: ApiErrorEnvelopeSerializer,
            404: ApiErrorEnvelopeSerializer,
            413: ApiErrorEnvelopeSerializer,
        },
    )
    def post(self, request: Request) -> Response:
        lang = resolve_lang(request.query_params.get("lang"))
        serializer = ImportUploadApiSerializer(data=request.data)
        if not serializer.is_valid():
            return build_api_error_response(
                code="VALIDATION_ERROR",
                message="Invalid import upload fields.",
                status_code=400,
                field_errors=serializer.errors,
            )

        data = serializer.validated_data
        bank_file = data["bank_file"]
        ledger_file = data["ledger_file"]
        if bank_file.size > MAX_FILE_BYTES or ledger_file.size > MAX_FILE_BYTES:
            return build_api_error_response(
                code="PAYLOAD_TOO_LARGE",
                message="Uploaded CSV exceeds the 5 MiB limit.",
                status_code=413,
            )

        org_ids = get_user_organization_ids(request.user)
        account = (
            Account.objects.filter(id=data["account_id"], organization_id__in=org_ids)
            .select_related("organization")
            .first()
        )
        if account is None:
            return build_api_error_response(
                code="NOT_FOUND",
                message="Account not found in your active organization.",
                status_code=404,
            )

        try:
            outcome = create_import_preview(
                user=request.user,
                account=account,
                period_start=data["period_start"],
                period_end=data["period_end"],
                bank_bytes=bank_file.read(),
                ledger_bytes=ledger_file.read(),
            )
        except PermissionDenied:
            return build_api_error_response(
                code="PERMISSION_DENIED",
                message="Analyst role is required to create imports.",
                status_code=403,
            )
        except ImportValidationFailedError as exc:
            val = exc.validation
            return build_api_error_response(
                code="CSV_VALIDATION_FAILED",
                message="Import pair validation failed.",
                status_code=400,
                field_errors={
                    "error_counts": val.error_counts,
                    "examples": [
                        {
                            "side": e.side,
                            "line_number": e.line_number,
                            "column": e.column,
                            "code": e.code,
                            "message": e.message_de if lang == "de" else e.message_en,
                        }
                        for e in val.errors[:MAX_ERROR_EXAMPLES]
                    ],
                },
            )

        pair = outcome.import_pair
        return Response(
            {
                "id": str(pair.id),
                "status": pair.status,
                "version": pair.version,
                "account_code": pair.account.code,
                "period_start": str(pair.period_start),
                "period_end": str(pair.period_end),
                "profile": pair.profile,
                "bank_input_rows": pair.bank_input_rows,
                "bank_duplicate_rows": pair.bank_duplicate_rows,
                "bank_unique_rows": pair.bank_unique_rows,
                "ledger_input_rows": pair.ledger_input_rows,
                "ledger_duplicate_rows": pair.ledger_duplicate_rows,
                "ledger_unique_rows": pair.ledger_unique_rows,
                "requires_duplicate_approval": outcome.validation.has_duplicates,
                "expires_at_utc": _iso_utc(pair.expires_at),
            },
            status=201,
        )


class StaffImportConfirmApiView(APIView):
    """POST /api/v1/imports/{import_pair_id}/confirm/ — Idempotent preview confirmation."""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        tags=["Staff Imports"],
        summary="[Staff Analyst] Confirm own import preview and publish Run",
        request=ImportConfirmApiSerializer,
        responses={
            200: dict,
            201: dict,
            400: ApiErrorEnvelopeSerializer,
            403: ApiErrorEnvelopeSerializer,
            404: ApiErrorEnvelopeSerializer,
            409: ApiErrorEnvelopeSerializer,
            410: ApiErrorEnvelopeSerializer,
        },
    )
    def post(self, request: Request, import_pair_id: UUID) -> Response:
        serializer = ImportConfirmApiSerializer(data=request.data)
        if not serializer.is_valid():
            return build_api_error_response(
                code="VALIDATION_ERROR",
                message="Invalid confirmation payload.",
                status_code=400,
                field_errors=serializer.errors,
            )

        data = serializer.validated_data
        try:
            outcome = confirm_import_preview(
                user=request.user,
                import_pair_id=import_pair_id,
                expected_version=data["version"],
                approve_duplicates=data["approve_duplicates"],
                idempotency_key=data["idempotency_key"],
            )
        except PreviewNotFoundError:
            return build_api_error_response(
                code="NOT_FOUND",
                message="Import preview not found.",
                status_code=404,
            )
        except PermissionDenied as exc:
            return build_api_error_response(
                code="PERMISSION_DENIED",
                message=str(exc),
                status_code=403,
            )
        except PreviewExpiredError as exc:
            return build_api_error_response(
                code="PREVIEW_EXPIRED",
                message=str(exc),
                status_code=410,
            )
        except (
            PreviewProcessingConflictError,
            PreviewVersionConflictError,
            IdempotencyConflictError,
        ) as exc:
            return build_api_error_response(
                code="CONFLICT",
                message=str(exc),
                status_code=409,
            )
        except DuplicateApprovalRequiredError as exc:
            return build_api_error_response(
                code="DUPLICATE_APPROVAL_REQUIRED",
                message=str(exc),
                status_code=400,
            )

        run = outcome.run
        return Response(
            {
                "run_id": str(run.id),
                "created": outcome.created,
                "rule_version": run.rule_version,
                "total_cases": run.total_cases,
                "matched_cases": run.matched_cases,
                "exception_cases": run.exception_cases,
                "net_delta_cents": run.net_delta_cents,
                "abs_delta_sum_cents": run.abs_delta_sum_cents,
                "processing_duration_ms": run.processing_duration_ms,
            },
            status=outcome.http_status,
        )


class StaffCaseReviewApiView(APIView):
    """POST /api/v1/cases/{case_id}/reviews/ — Staff versioned & four-eyes review transition."""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        tags=["Staff Reviews"],
        summary="[Staff] Start, close, or reopen a case review with optimistic locking",
        request=StaffReviewApiSerializer,
        responses={
            200: dict,
            201: dict,
            400: ApiErrorEnvelopeSerializer,
            403: ApiErrorEnvelopeSerializer,
            404: ApiErrorEnvelopeSerializer,
            409: ApiErrorEnvelopeSerializer,
        },
    )
    def post(self, request: Request, case_id: UUID) -> Response:
        lang = resolve_lang(request.query_params.get("lang"))
        serializer = StaffReviewApiSerializer(data=request.data)
        if not serializer.is_valid():
            return build_api_error_response(
                code="VALIDATION_ERROR",
                message="Invalid review payload.",
                status_code=400,
                field_errors=serializer.errors,
            )

        data = serializer.validated_data
        try:
            outcome = submit_review_transition(
                user=request.user,
                case_id=case_id,
                action=data["action"],
                note=data["note"],
                expected_version=data["version"],
                idempotency_key=data["idempotency_key"],
            )
        except ReviewCaseNotFoundError:
            return build_api_error_response(
                code="NOT_FOUND",
                message="Case not found.",
                status_code=404,
            )
        except PermissionDenied as exc:
            return build_api_error_response(
                code="PERMISSION_DENIED",
                message=str(exc),
                status_code=403,
            )
        except ReviewVersionConflictError as exc:
            return build_api_error_response(
                code="VERSION_CONFLICT",
                message=str(exc),
                status_code=409,
                field_errors={
                    "current_version": exc.current_version,
                    "current_state": exc.current_state,
                },
            )
        except IdempotencyConflictError as exc:
            return build_api_error_response(
                code="IDEMPOTENCY_CONFLICT",
                message=str(exc),
                status_code=409,
            )
        except (InvalidReviewNoteError, InvalidReviewTransitionError) as exc:
            return build_api_error_response(
                code="INVALID_REVIEW_REQUEST",
                message=str(exc),
                status_code=400,
            )

        ev = outcome.event
        return Response(
            {
                "case_id": str(case_id),
                "review_state": outcome.review.state,
                "review_state_label": _review_label(outcome.review.state, lang),
                "version": outcome.review.version,
                "created": outcome.created,
                "event": ReviewEventSerializer(
                    {
                        "id": str(ev.id),
                        "version": ev.version,
                        "actor": ev.actor.get_username(),
                        "actor_role": ev.actor_role,
                        "from_state": ev.from_state,
                        "to_state": ev.to_state,
                        "to_state_label": _review_label(ev.to_state, lang),
                        "note": ev.note,
                        "created_at_utc": _iso_utc(ev.created_at) or "",
                        "created_at_display": format_audit_timestamp(ev.created_at, lang),
                    }
                ).data,
            },
            status=outcome.http_status,
        )


class DemoReviewCreateApiView(APIView):
    """POST /api/v1/demo/reviews/ — Isolated visitor demo simulation (never writes staff data)."""

    permission_classes = [permissions.AllowAny]

    @extend_schema(
        tags=["Demo"],
        summary="Simulate starting a review on a synthetic demo case (session-isolated)",
        request=DemoReviewApiSerializer,
        responses={
            201: dict,
            400: ApiErrorEnvelopeSerializer,
            404: ApiErrorEnvelopeSerializer,
            429: ApiErrorEnvelopeSerializer,
        },
    )
    def post(self, request: Request) -> Response:
        lang = resolve_lang(request.query_params.get("lang"))
        serializer = DemoReviewApiSerializer(data=request.data)
        if not serializer.is_valid():
            return build_api_error_response(
                code="VALIDATION_ERROR",
                message="Invalid demo review payload.",
                status_code=400,
                field_errors=serializer.errors,
            )
        data = serializer.validated_data
        try:
            action = start_demo_case_review(
                request=request._request,
                case_id=data["case_id"],
                note=data["note"],
            )
        except DemoCaseNotFoundError:
            return build_api_error_response(
                code="NOT_FOUND",
                message="Synthetic demo exception case not found.",
                status_code=404,
            )
        except InvalidReviewNoteError as exc:
            return build_api_error_response(
                code="INVALID_NOTE",
                message=str(exc),
                status_code=400,
            )
        except DemoActionLimitError as exc:
            return build_api_error_response(
                code="DEMO_ACTION_LIMIT",
                message=str(exc),
                status_code=429,
            )

        return Response(
            {
                "id": str(action.id),
                "case_id": str(action.case_id),
                "review_state": ReviewState.IN_REVIEW,
                "review_state_label": _review_label(ReviewState.IN_REVIEW, lang),
                "note": action.note,
                "created_at_utc": _iso_utc(action.created_at),
            },
            status=201,
        )


class DemoResetApiView(APIView):
    """POST /api/v1/demo/reset/ — Clear only this visitor's isolated demo session."""

    permission_classes = [permissions.AllowAny]

    @extend_schema(
        tags=["Demo"],
        summary="Reset simulated actions in the current visitor demo session only",
        request=None,
        responses={204: None},
    )
    def post(self, request: Request) -> Response:
        reset_demo_session(request._request)
        return Response(status=204)


@extend_schema(exclude=True)
class ScopedOpenApiSchemaView(SpectacularAPIView):
    """Expose public read/demo schema to visitors; full internal spec only to staff (04 & AT13)."""

    permission_classes = [permissions.AllowAny]

    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        response = super().get(request, *args, **kwargs)
        is_staff_member = bool(
            getattr(request.user, "is_authenticated", False)
            and get_active_memberships(request.user).exists()
        )
        if not is_staff_member and isinstance(response.data, dict):
            paths = response.data.get("paths")
            if isinstance(paths, dict):
                filtered_paths: dict[str, Any] = {}
                for path_key, path_item in paths.items():
                    if any(path_key.startswith(pref) for pref in STAFF_ONLY_PATH_PREFIXES):
                        continue
                    if path_key.endswith("/reviews/") and "/demo/" not in path_key:
                        continue
                    filtered_paths[path_key] = path_item
                response.data["paths"] = filtered_paths
            schemas = response.data.get("components", {}).get("schemas")
            if isinstance(schemas, dict):
                for staff_schema in (
                    "ActionEnum",
                    "ImportConfirmApi",
                    "ImportUploadApi",
                    "StaffReviewApi",
                ):
                    schemas.pop(staff_schema, None)
        return response


def self_hosted_swagger_ui_view(request: HttpRequest) -> HttpResponse:
    """Render Swagger UI using strictly self-hosted static assets (zero CDN, strict CSP)."""
    lang = resolve_lang(request.GET.get("lang"))
    t = TRANSLATIONS[lang]
    is_staff = bool(
        getattr(request.user, "is_authenticated", False)
        and get_active_memberships(request.user).exists()
    )
    return render(
        request,
        "api/swagger_ui.html",
        {
            "lang": lang,
            "t": t,
            "active_nav": "api",
            "is_demo_mode": not is_staff,
            "is_authenticated_staff": is_staff,
            "schema_url": "/api/schema/",
            "lang_de_url": "/api/docs/?lang=de",
            "lang_en_url": "/api/docs/?lang=en",
        },
    )


def api_guide_view(request: HttpRequest) -> HttpResponse:
    """Layar F (/api/) — Three-step guide to DRF v1 endpoints, synthetic IDs, and HTTP codes."""
    lang = resolve_lang(request.GET.get("lang"))
    t = TRANSLATIONS[lang]
    is_staff = bool(
        getattr(request.user, "is_authenticated", False)
        and get_active_memberships(request.user).exists()
    )

    demo_run = get_demo_baseline_run()
    c1003 = None
    c1006 = None
    if demo_run is not None:
        c1003 = Case.objects.filter(run=demo_run, reference="FFM-1003").first()
        c1006 = Case.objects.filter(run=demo_run, reference="FFM-1006").first()

    return render(
        request,
        "web/api_guide.html",
        {
            "lang": lang,
            "t": t,
            "active_nav": "api",
            "is_demo_mode": not is_staff,
            "is_authenticated_staff": is_staff,
            "demo_run_id": str(demo_run.id) if demo_run is not None else "",
            "case_1003_id": str(c1003.id) if c1003 is not None else "",
            "case_1006_id": str(c1006.id) if c1006 is not None else "",
            "lang_de_url": "/api/?lang=de",
            "lang_en_url": "/api/?lang=en",
        },
    )
