"""Django admin registrations for ScopeLock."""

from django.contrib import admin

from proposals.models import ChangeRequest, ChangeRequestItem


class ChangeRequestItemInline(admin.TabularInline):
    model = ChangeRequestItem
    extra = 0
    fields = ("display_order", "name", "description", "price")
    ordering = ("display_order", "id")


@admin.register(ChangeRequest)
class ChangeRequestAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "client_name",
        "project_name",
        "title",
        "total_amount",
        "currency",
        "additional_days",
        "status",
        "owner",
        "created_at",
    )
    list_filter = ("status", "currency", "created_at")
    search_fields = ("client_name", "project_name", "title", "id")
    readonly_fields = ("reference", "total_amount", "public_token", "created_at", "updated_at", "published_at", "decided_at")
    inlines = [ChangeRequestItemInline]
    ordering = ("-created_at", "-id")


@admin.register(ChangeRequestItem)
class ChangeRequestItemAdmin(admin.ModelAdmin):
    list_display = ("name", "change_request", "price", "display_order")
    search_fields = ("name", "description", "change_request__client_name")
    ordering = ("change_request", "display_order", "id")
