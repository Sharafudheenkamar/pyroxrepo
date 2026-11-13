"""Waste app admin (administrators manage categories and rules)."""
from django.contrib import admin

from apps.waste.models import (
    BinRecommendationRule,
    ReportImage,
    WasteCategory,
    WasteReport,
)


@admin.register(WasteCategory)
class WasteCategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "slug", "is_supported", "created_at"]
    list_filter = ["is_supported"]
    search_fields = ["name", "slug"]
    prepopulated_fields = {"slug": ("name",)}


class ReportImageInline(admin.TabularInline):
    model = ReportImage
    extra = 0
    readonly_fields = [
        "storage_key",
        "mime_type",
        "size_bytes",
        "checksum_sha256",
        "width",
        "height",
        "created_at",
    ]
    can_delete = False

    def has_add_permission(self, request, obj=None):
        # Images are created only through the validated upload API.
        return False


@admin.register(WasteReport)
class WasteReportAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "owner",
        "status",
        "category",
        "weight_kg",
        "weight_source",
        "location_consent",
        "created_at",
    ]
    list_filter = ["status", "weight_source", "location_consent"]
    search_fields = ["id", "owner__email", "description"]
    readonly_fields = [
        "owner",
        "created_at",
        "updated_at",
        "location_consent_at",
        "weight_kg",
    ]
    inlines = [ReportImageInline]


@admin.register(BinRecommendationRule)
class BinRecommendationRuleAdmin(admin.ModelAdmin):
    list_display = [
        "category",
        "region",
        "version",
        "is_active",
        "updated_at",
    ]
    list_filter = ["is_active", "category"]
    search_fields = ["category__name", "category__slug", "region"]
