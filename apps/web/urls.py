"""Web URL routes for M1 local demo and protected staff boundary."""

from django.urls import path

from . import views

app_name = "web"

urlpatterns = [
    path("", views.reconciliation_overview, name="abgleich"),
    path("demo/cases/<uuid:case_id>/", views.demo_case_detail, name="demo_case_detail"),
    path("workspace/", views.staff_workspace, name="staff_workspace"),
]
