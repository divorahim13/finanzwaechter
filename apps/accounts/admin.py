"""Restricted staff admin for organizations, memberships, and accounts.

Per architecture contract (04): operators manage accounts and roles only;
transaction rows and published results are not editable through admin.
"""

from __future__ import annotations

from typing import Any

from django.contrib import admin
from django.http import HttpRequest

from .models import Account, Membership, Organization


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "is_demo", "created_at")
    list_filter = ("is_demo",)
    search_fields = ("name", "slug")
    readonly_fields = ("id", "created_at")

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "organization", "role", "is_active", "created_at")
    list_filter = ("role", "is_active", "organization")
    search_fields = ("user__username", "organization__slug")
    readonly_fields = ("id", "created_at")


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "organization", "currency", "is_active", "created_at")
    list_filter = ("is_active", "currency", "organization")
    search_fields = ("code", "name", "organization__slug")
    readonly_fields = ("id", "created_at")

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False
