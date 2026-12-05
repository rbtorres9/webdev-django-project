from django.contrib import admin
from .models import (Ingredient, Recipe, RecipeIngredient, Unit, IngredientCategory, IngredientWeight,
                     DietLabel, DietLabelException,)
from .recipe_apis.api_models import RecipeImported

class RecipeIngredientInline(admin.TabularInline):
    model = RecipeIngredient
    extra = 1
    autocomplete_fields = ["ingredient"]

@admin.register(Recipe)
class RecipeAdmin(admin.ModelAdmin):
    inlines = [RecipeIngredientInline]
    list_display = ["name", "type", "source", "source_name", "created_by"]
    list_filter = ["type", "source", "created_by"]

@admin.register(RecipeImported)
class RecipeImportedAdmin(admin.ModelAdmin):
    list_display = ["name", "source_name", "source_ref", "fetched_at"]
    list_filter = ["source_name"]
    search_fields = ["name", "source_ref"]
    readonly_fields = ["source_name", "source_ref", "data", "fetched_at"]

@admin.register(Ingredient)
class IngredientAdmin(admin.ModelAdmin):
    search_fields = ["name"]
    # show and edit grams_per_cup in the list
    list_display = ["name", "category_list", "weight_list", "base_list"]
    list_filter = ["categories"]
    filter_horizontal = ["base"]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("categories", "base", "weights__unit")
    
    @admin.display(description="Categories")
    def category_list(self, obj):
        return ", ".join(c.name for c in obj.categories.all()) or "-"

    @admin.display(description="Weights")
    def weight_list(self, obj):
        return ", ".join(f"{w.unit.label} = {w.grams:g} g" if w.grams is not None else f"{w.unit.label} = ?"
                         for w in obj.weights.all()) or "-"


    @admin.display(description="Base")
    def base_list(self, obj):
        return ", ".join(b.name for b in obj.base.all()) or "-"

@admin.register(IngredientCategory)
class IngredientCategoryAdmin(admin.ModelAdmin):
    search_fields = ["name"]
    autocomplete_fields = ["ingredients"]

@admin.register(Unit)
class UnitAdmin(admin.ModelAdmin):
    list_display = ["code", "label", "dim", "base", "in_metric", "in_us", "auto_metric", "auto_us", "order", "created_by"]
    list_editable = ["in_metric", "in_us", "auto_metric", "auto_us", "order"]
    list_filter = ["dim", "in_metric", "in_us"]

@admin.register(IngredientWeight)
class IngredientWeightAdmin(admin.ModelAdmin):
    list_display = ["ingredient", "unit", "grams"]
    list_editable = ["grams"]
    list_filter = ["unit"]
    search_fields = ["ingredient__name"]
    autocomplete_fields = ["ingredient"]
    list_select_related = ["ingredient", "unit"]

    # only volume units can be picked (the model's clean() also checks this)
    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "unit":
            kwargs["queryset"] = Unit.objects.filter(dim=Unit.VOLUME)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


# merge to DietLabel model admin holder (as an inline)
class DietLabelExceptionInline(admin.TabularInline):
    model = DietLabelException
    extra = 1

@admin.register(DietLabel)
class DietLabelAdmin(admin.ModelAdmin):
    list_display = ["name", "key", "category_list", "exception_list", "order"]
    list_editable = ["order"]
    prepopulated_fields = {"key": ("name",)}
    filter_horizontal = ["blocked_categories"]
    inlines = [DietLabelExceptionInline]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("blocked_categories", "exceptions")

    @admin.display(description="Blocked categories")
    def category_list(self, obj):
        return ", ".join(c.name for c in obj.blocked_categories.all()) or "-"

    @admin.display(description="Exceptions")
    def exception_list(self, obj):
        return ", ".join(e.word for e in obj.exceptions.all()) or "-"
