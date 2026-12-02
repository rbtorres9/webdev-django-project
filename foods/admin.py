from django.contrib import admin
from .models import Ingredient, Recipe, RecipeIngredient, IngredientFlag, Unit, IngredientCategory, CategoryFlag
from .recipe_apis.api_models import RecipeOriginal

class RecipeIngredientInline(admin.TabularInline):
    model = RecipeIngredient
    extra = 1
    autocomplete_fields = ["ingredient"]

@admin.register(Recipe)
class RecipeAdmin(admin.ModelAdmin):
    inlines = [RecipeIngredientInline]
    list_display = ["name", "type", "source", "source_name", "created_by"]
    list_filter = ["type", "source", "created_by"]

@admin.register(RecipeOriginal)
class RecipeOriginalAdmin(admin.ModelAdmin):
    list_display = ["name", "source_name", "source_ref", "fetched_at"]
    list_filter = ["source_name"]
    search_fields = ["name", "source_ref"]
    readonly_fields = ["source_name", "source_ref", "data", "fetched_at"]


@admin.register(Ingredient)
class IngredientAdmin(admin.ModelAdmin):
    search_fields = ["name"]
    # categories is many-to-many
    list_display = ["name", "category_list", "base_list"]
    list_filter = ["categories"]
    filter_horizontal = ["base"]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("categories", "base")

    @admin.display(description="Categories")
    def category_list(self, obj):
        return ", ".join(c.name for c in obj.categories.all()) or "-"

    @admin.display(description="Base")
    def base_list(self, obj):
        return ", ".join(b.name for b in obj.base.all()) or "-"

@admin.register(IngredientCategory)
class IngredientCategoryAdmin(admin.ModelAdmin):
    search_fields = ["name"]
    autocomplete_fields = ["ingredients"]


@admin.register(IngredientFlag)
class IngredientFlagAdmin(admin.ModelAdmin):
    list_display = ["user", "ingredient", "flag_type", "created"]
    list_filter = ["flag_type", "user"]

@admin.register(CategoryFlag)
class CategoryFlagAdmin(admin.ModelAdmin):
    list_display = ["user", "category", "flag_type", "created"]
    list_filter = ["flag_type", "user"]

@admin.register(Unit)
class UnitAdmin(admin.ModelAdmin):
    list_display = ["code", "label", "dim", "base", "in_metric", "in_us", "auto_metric", "auto_us", "order", "created_by"]
    list_editable = ["in_metric", "in_us", "auto_metric", "auto_us", "order"]
    list_filter = ["dim", "in_metric", "in_us"]