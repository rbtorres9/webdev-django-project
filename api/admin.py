from django.contrib import admin
from .models import RecipeImported


@admin.register(RecipeImported)
class RecipeImportedAdmin(admin.ModelAdmin):
    list_display = ["name", "source_name", "source_ref", "fetched_at"]
    list_filter = ["source_name"]
    search_fields = ["name", "source_ref"]
    readonly_fields = ["source_name", "source_ref", "data", "fetched_at"]
