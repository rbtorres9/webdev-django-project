from django.contrib import admin
from .models import Ingredient, Recipe, RecipeIngredient, IngredientFlag, Unit
from .recipe_apis.api_models import RecipeOriginal

class RecipeIngredientInline(admin.TabularInline):
    model = RecipeIngredient
    extra = 1
    autocomplete_fields = ["ingredient"]

@admin.register(Recipe)
class RecipeAdmin(admin.ModelAdmin):
    inlines = [RecipeIngredientInline]
    list_display = ["name", "source", "source_name", "created_by"]
    list_filter = ["source", "created_by"]

@admin.register(RecipeOriginal)
class RecipeOriginalAdmin(admin.ModelAdmin):
    list_display = ["name", "source_name", "source_ref", "listed_by", "listed_at", "fetched_at"]
    list_filter = ["source_name", "listed_by"]
    search_fields = ["name", "source_ref"]
    readonly_fields = ["source_name", "source_ref", "data", "fetched_at"]


@admin.register(Ingredient)
class IngredientAdmin(admin.ModelAdmin):
    search_fields = ["name"]

@admin.register(IngredientFlag)
class IngredientFlagAdmin(admin.ModelAdmin):
    list_display = ["user", "ingredient", "flag_type", "created"]
    list_filter = ["flag_type", "user"]

@admin.register(Unit)
class UnitAdmin(admin.ModelAdmin):
    list_display = ["code", "label", "dim", "base", "in_metric", "in_us", "auto_metric", "auto_us", "order", "created_by"]
    list_editable = ["in_metric", "in_us", "auto_metric", "auto_us", "order"]
    list_filter = ["dim", "in_metric", "in_us"]