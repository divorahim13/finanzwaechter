"""Web URL routes for M1 local demo and protected staff boundary."""

from django.urls import path

from . import auth_views, import_views, ops_views, report_views, views

app_name = "web"

urlpatterns = [
    # Operational liveness & readiness probes
    path("healthz/", ops_views.healthz_view, name="healthz"),
    path("readyz/", ops_views.readyz_view, name="readyz"),
    # Demo synthetic routes (no login required)
    path("", views.reconciliation_overview, name="abgleich"),
    path("ergebnis/", report_views.demo_run_details_view, name="demo_run_details"),
    path("nachweise/", report_views.security_evidence_view, name="security_evidence"),
    path("demo/export/", report_views.demo_export_csv_view, name="demo_export_csv"),
    path("demo/cases/<uuid:case_id>/", views.demo_case_detail, name="demo_case_detail"),
    path(
        "demo/cases/<uuid:case_id>/start-review/",
        views.demo_start_review_view,
        name="demo_start_review",
    ),
    path("demo/reset/", views.demo_reset_view, name="demo_reset"),
    # Staff auth
    path("login/", auth_views.staff_login_view, name="login"),
    path("logout/", auth_views.staff_logout_view, name="logout"),
    # Staff multi-org reconciliation, details, export & human review routes
    path("abgleich/", views.staff_abgleich_index, name="staff_abgleich_index"),
    path("abgleich/<uuid:run_id>/", views.staff_run_overview, name="staff_run_overview"),
    path(
        "abgleich/<uuid:run_id>/ergebnis/",
        report_views.staff_run_details_view,
        name="staff_run_details",
    ),
    path(
        "abgleich/<uuid:run_id>/export/",
        report_views.staff_export_csv_view,
        name="staff_export_csv",
    ),
    path(
        "abgleich/<uuid:run_id>/cases/<uuid:case_id>/",
        views.staff_case_detail,
        name="staff_case_detail",
    ),
    path(
        "abgleich/<uuid:run_id>/cases/<uuid:case_id>/review/",
        views.staff_case_review_action,
        name="staff_case_review_action",
    ),
    # Staff CSV imports & sample fixtures
    path("importe/", import_views.import_upload_view, name="importe"),
    path(
        "importe/<uuid:import_pair_id>/preview/",
        import_views.import_preview_view,
        name="import_preview",
    ),
    path(
        "importe/<uuid:import_pair_id>/confirm/",
        import_views.import_confirm_view,
        name="import_confirm",
    ),
    path(
        "importe/samples/<str:filename>",
        import_views.download_sample_csv,
        name="download_sample_csv",
    ),
    path("workspace/", views.staff_workspace, name="staff_workspace"),
]
