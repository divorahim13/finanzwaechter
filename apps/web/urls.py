"""Web URL routes for M1 local demo and protected staff boundary."""

from django.urls import path

from . import import_views, views

app_name = "web"

urlpatterns = [
    path("", views.reconciliation_overview, name="abgleich"),
    path("demo/cases/<uuid:case_id>/", views.demo_case_detail, name="demo_case_detail"),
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
