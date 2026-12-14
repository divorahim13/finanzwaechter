"""Staff CSV import, preview, confirmation, and synthetic sample download views (M2-01)."""

from __future__ import annotations

import uuid
from datetime import date
from pathlib import Path
from typing import Any
from uuid import UUID

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.idempotency import IdempotencyConflictError
from apps.accounts.models import MembershipRole
from apps.accounts.services import get_active_memberships, get_user_organization_ids
from apps.imports.forms import ImportConfirmForm, ImportUploadForm
from apps.imports.models import DuplicateRowRecord, ImportPairStatus
from apps.imports.services import (
    PreviewExpiredError,
    PreviewNotFoundError,
    PreviewProcessingConflictError,
    PreviewVersionConflictError,
    confirm_import_preview,
    create_import_preview,
    get_scoped_import_preview,
)
from apps.imports.validator import MAX_ERROR_EXAMPLES
from apps.reconciliation.models import Run, RunStatus
from apps.reconciliation.services import (
    DuplicateApprovalRequiredError,
    ImportValidationFailedError,
)
from apps.reporting.services import (
    format_audit_timestamp,
    format_eur_cents,
    format_period_range,
)
from apps.web.i18n import TRANSLATIONS, resolve_lang

ALLOWED_SAMPLE_FILES: frozenset[str] = frozenset(
    {"Bank-DE.csv", "Hauptbuch-DE.csv", "Bank-Fehler-DE.csv"}
)


def _user_can_import(user: Any) -> bool:
    if not getattr(user, "is_authenticated", False):
        return False
    return get_active_memberships(user).filter(role=MembershipRole.ANALYST).exists()


def _recent_org_runs_vm(user: Any, lang: str) -> list[dict[str, Any]]:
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
        .order_by("-created_at")[:10]
    )
    return [
        {
            "id": str(r.id),
            "account_code": r.account.code,
            "organization_name": r.organization.name,
            "period_display": format_period_range(r.period_start, r.period_end, lang),
            "matched_cases": r.matched_cases,
            "exception_cases": r.exception_cases,
            "total_cases": r.total_cases,
            "net_delta_display": format_eur_cents(r.net_delta_cents, lang, signed=True),
            "completed_at_display": format_audit_timestamp(r.completed_at, lang),
            "open_url": f"/abgleich/{r.id}/" + ("?lang=en" if lang == "en" else ""),
        }
        for r in runs
    ]


def import_upload_view(request: HttpRequest) -> HttpResponse:
    """Render Layar C (Importe) and handle staff Analyst CSV upload into a 30-min preview."""
    lang = resolve_lang(request.GET.get("lang") or request.POST.get("lang"))
    t = TRANSLATIONS[lang]
    is_authenticated = bool(getattr(request.user, "is_authenticated", False))
    can_import = _user_can_import(request.user)
    memberships = list(get_active_memberships(request.user)) if is_authenticated else []
    is_demo_mode = not is_authenticated

    validation_errors: list[dict[str, Any]] = []
    validation_error_counts: dict[str, int] = {}
    validation_summary: dict[str, Any] | None = None
    http_status = 200

    if request.method == "POST":
        # Demo visitors and non-analysts can never upload CSVs (AT09 / F06).
        if not can_import:
            return HttpResponse(
                t["import_readonly_role_body"], status=403, content_type="text/plain"
            )

        form = ImportUploadForm(request.POST, request.FILES, user=request.user)
        if form.is_valid():
            account = form.cleaned_data["account"]
            period_start: date = form.cleaned_data["period_start"]
            period_end: date = form.cleaned_data["period_end"]
            bank_bytes = form.cleaned_data["bank_file"].read()
            ledger_bytes = form.cleaned_data["ledger_file"].read()
            try:
                outcome = create_import_preview(
                    user=request.user,
                    account=account,
                    period_start=period_start,
                    period_end=period_end,
                    bank_bytes=bank_bytes,
                    ledger_bytes=ledger_bytes,
                )
                suffix = "?lang=en" if lang == "en" else ""
                return redirect(f"/importe/{outcome.import_pair.id}/preview/{suffix}")
            except ImportValidationFailedError as exc:
                http_status = 400
                val = exc.validation
                validation_error_counts = val.error_counts
                validation_errors = [
                    {
                        "side": err.side,
                        "line_number": err.line_number,
                        "column": err.column or "—",
                        "code": err.code,
                        "message": err.message_de if lang == "de" else err.message_en,
                    }
                    for err in val.errors[:MAX_ERROR_EXAMPLES]
                ]
                validation_summary = {
                    "bank_input_rows": val.bank.input_rows,
                    "bank_duplicate_rows": val.bank.duplicate_rows,
                    "ledger_input_rows": val.ledger.input_rows,
                    "ledger_duplicate_rows": val.ledger.duplicate_rows,
                    "total_errors": len(val.errors),
                    "shown_errors": len(validation_errors),
                }
            except PermissionDenied:
                return HttpResponse(
                    t["import_readonly_role_body"],
                    status=403,
                    content_type="text/plain",
                )
        else:
            http_status = 400
    else:
        form = ImportUploadForm(
            user=request.user,
            initial={
                "period_start": date(2026, 12, 7),
                "period_end": date(2026, 12, 11),
            },
        )

    context = {
        "lang": lang,
        "t": t,
        "active_nav": "imports",
        "is_demo_mode": is_demo_mode,
        "is_authenticated_staff": is_authenticated and bool(memberships),
        "can_import": can_import,
        "form": form,
        "validation_errors": validation_errors,
        "validation_error_counts": validation_error_counts,
        "validation_summary": validation_summary,
        "recent_runs": _recent_org_runs_vm(request.user, lang),
        "sample_files": sorted(ALLOWED_SAMPLE_FILES),
        "lang_de_url": "/importe/?lang=de" + ("&demo=1" if is_demo_mode else ""),
        "lang_en_url": "/importe/?lang=en" + ("&demo=1" if is_demo_mode else ""),
    }
    return render(request, "web/importe.html", context, status=http_status)


@require_GET
def import_preview_view(request: HttpRequest, import_pair_id: UUID) -> HttpResponse:
    """Display private preview counts, duplicate warnings, and confirmation form."""
    if not request.user.is_authenticated:
        return redirect(f"/login/?next=/importe/{import_pair_id}/preview/")

    lang = resolve_lang(request.GET.get("lang"))
    t = TRANSLATIONS[lang]

    pair = get_scoped_import_preview(user=request.user, import_pair_id=import_pair_id)
    if pair is None:
        raise Http404("Import preview not found.")

    duplicates = list(
        DuplicateRowRecord.objects.filter(import_pair=pair).order_by("side", "line_number")
    )
    has_duplicates = (pair.bank_duplicate_rows + pair.ledger_duplicate_rows) > 0
    is_owner = pair.owner_id == request.user.id
    can_confirm = (
        is_owner and _user_can_import(request.user) and pair.status == ImportPairStatus.PREVIEW
    )

    confirm_form = ImportConfirmForm(
        initial={
            "version": pair.version,
            "idempotency_key": str(uuid.uuid4()),
            "approve_duplicates": False,
        }
    )

    existing_run = Run.objects.filter(
        import_pair=pair,
        organization_id=pair.organization_id,
    ).first()

    context = {
        "lang": lang,
        "t": t,
        "active_nav": "imports",
        "is_demo_mode": False,
        "is_authenticated_staff": True,
        "pair": pair,
        "period_display": format_period_range(pair.period_start, pair.period_end, lang),
        "expires_display": format_audit_timestamp(pair.expires_at, lang),
        "duplicates": duplicates,
        "has_duplicates": has_duplicates,
        "can_confirm": can_confirm,
        "is_expired": pair.status == ImportPairStatus.EXPIRED,
        "is_confirmed": pair.status == ImportPairStatus.CONFIRMED,
        "existing_run_url": (
            f"/abgleich/{existing_run.id}/" + ("?lang=en" if lang == "en" else "")
            if existing_run is not None
            else ""
        ),
        "confirm_form": confirm_form,
        "error_message": "",
        "lang_de_url": f"/importe/{import_pair_id}/preview/?lang=de",
        "lang_en_url": f"/importe/{import_pair_id}/preview/?lang=en",
    }
    status_code = 410 if pair.status == ImportPairStatus.EXPIRED else 200
    return render(request, "web/import_preview.html", context, status=status_code)


@require_POST
def import_confirm_view(request: HttpRequest, import_pair_id: UUID) -> HttpResponse:
    """Confirm a private import preview idempotently and redirect to the published Run."""
    if not request.user.is_authenticated:
        return HttpResponse("Authentication required.", status=403, content_type="text/plain")

    lang = resolve_lang(request.POST.get("lang") or request.GET.get("lang"))
    t = TRANSLATIONS[lang]
    form = ImportConfirmForm(request.POST)

    if not form.is_valid():
        return HttpResponse("Invalid confirmation payload.", status=400, content_type="text/plain")

    try:
        outcome = confirm_import_preview(
            user=request.user,
            import_pair_id=import_pair_id,
            expected_version=form.cleaned_data["version"],
            approve_duplicates=bool(form.cleaned_data["approve_duplicates"]),
            idempotency_key=form.cleaned_data["idempotency_key"],
        )
        suffix = "?lang=en" if lang == "en" else ""
        return redirect(f"/abgleich/{outcome.run.id}/{suffix}")
    except PreviewNotFoundError as exc:
        raise Http404("Import preview not found.") from exc
    except PermissionDenied:
        return HttpResponse(t["import_readonly_role_body"], status=403, content_type="text/plain")
    except PreviewExpiredError:
        return HttpResponse(t["import_preview_expired_msg"], status=410, content_type="text/plain")
    except (
        PreviewProcessingConflictError,
        PreviewVersionConflictError,
        IdempotencyConflictError,
    ):
        return HttpResponse(t["import_preview_conflict_msg"], status=409, content_type="text/plain")
    except DuplicateApprovalRequiredError:
        return HttpResponse(t["import_preview_dup_warning"], status=400, content_type="text/plain")


@require_GET
def download_sample_csv(request: HttpRequest, filename: str) -> FileResponse:
    """Serve only the three allowlisted synthetic CSV fixtures cleanly."""
    if filename not in ALLOWED_SAMPLE_FILES:
        raise Http404("Sample file not found.")
    path: Path = settings.BASE_DIR / "data" / "synthetic" / filename
    if not path.is_file():
        raise Http404("Sample file missing.")
    response = FileResponse(path.open("rb"), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response
