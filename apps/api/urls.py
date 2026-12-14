"""URL routing for DRF v1 API, scoped OpenAPI schema, and self-hosted Swagger UI."""

from django.urls import path

from . import views

app_name = "api"

urlpatterns = [
    path("", views.api_guide_view, name="guide"),
    path("schema/", views.ScopedOpenApiSchemaView.as_view(), name="schema"),
    path("docs/", views.self_hosted_swagger_ui_view, name="swagger_ui"),
    path("v1/imports/", views.StaffImportCreateApiView.as_view(), name="v1_imports"),
    path(
        "v1/imports/<uuid:import_pair_id>/confirm/",
        views.StaffImportConfirmApiView.as_view(),
        name="v1_import_confirm",
    ),
    path("v1/runs/<uuid:run_id>/", views.RunDetailApiView.as_view(), name="v1_run_detail"),
    path(
        "v1/runs/<uuid:run_id>/cases/",
        views.RunCasesListApiView.as_view(),
        name="v1_run_cases",
    ),
    path(
        "v1/runs/<uuid:run_id>/export/",
        views.RunExportApiView.as_view(),
        name="v1_run_export",
    ),
    path("v1/cases/<uuid:case_id>/", views.CaseDetailApiView.as_view(), name="v1_case_detail"),
    path(
        "v1/cases/<uuid:case_id>/events/",
        views.CaseEventsApiView.as_view(),
        name="v1_case_events",
    ),
    path(
        "v1/cases/<uuid:case_id>/reviews/",
        views.StaffCaseReviewApiView.as_view(),
        name="v1_case_reviews",
    ),
    path("v1/demo/reviews/", views.DemoReviewCreateApiView.as_view(), name="v1_demo_reviews"),
    path("v1/demo/reset/", views.DemoResetApiView.as_view(), name="v1_demo_reset"),
]
