from django.contrib import admin
from .models import (Ingredient, Recipe, RecipeIngredient, Unit, IngredientCategory, IngredientWeight,
                     DietLabel, DietLabelException, NameWord, DishWord, NewIngredient,)

class RecipeIngredientInline(admin.TabularInline):
    model = RecipeIngredient
    extra = 1
    autocomplete_fields = ["ingredient"]

@admin.register(Recipe)
class RecipeAdmin(admin.ModelAdmin):
    inlines = [RecipeIngredientInline]
    list_display = ["name", "type", "source", "source_name", "created_by"]
    list_filter = ["type", "source", "created_by"]

@admin.register(Ingredient)
class IngredientAdmin(admin.ModelAdmin):
    search_fields = ["name"]
    # show and edit grams_per_cup in the list
    list_display = ["name", "category_list", "weight_list", "base_list"]
    list_filter = ["reviewed", "categories"]
    filter_horizontal = ["base"]
    readonly_fields = ["auto_set", "created_at"]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("categories", "base", "weights__unit")

    # the admin form saves "base" after the ingredient, which would clear the bases the
    # new-ingredient signal just set; keep them when the form's base box was left empty
    def save_related(self, request, form, formsets, change):
        auto_bases = [] if change else list(form.instance.base.all())
        super().save_related(request, form, formsets, change)
        if not form.cleaned_data.get("base"):
            form.instance.base.add(*auto_bases)
    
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

# ingredients nobody has checked yet, newest first, with what was set automatically
@admin.register(NewIngredient)
class NewIngredientAdmin(IngredientAdmin):
    list_display = ["name", "base_list", "auto_set", "category_list", "created_at"]
    list_filter = ["created_at"]
    ordering = ["-created_at", "-pk"]
    fields = ["name", "base", "auto_set", "category_list", "created_at", "reviewed"]
    readonly_fields = ["auto_set", "category_list", "created_at"]
    actions = ["mark_reviewed"]

    # new ones come from the site or the Ingredients page
    def has_add_permission(self, request):
        return False

    # only the list hides reviewed ones, so "Save and continue editing" still works after ticking Reviewed
    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if request.resolver_match.url_name == "foods_newingredient_changelist":
            queryset = queryset.filter(reviewed=False)
        return queryset

    @admin.action(description="Mark selected ingredients as reviewed", permissions=["change"])
    def mark_reviewed(self, request, queryset):
        count = queryset.update(reviewed=True)
        self.message_user(request, f"Marked {count} ingredient{'s' if count != 1 else ''} as reviewed.")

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


# words never added as base ingredients when a new ingredient is created
@admin.register(NameWord)
class NameWordAdmin(admin.ModelAdmin):
    list_display = ["word", "kind"]
    list_editable = ["kind"]
    list_filter = ["kind"]
    search_fields = ["word"]


# ingredient words that define a dish, so they get no swap suggestions
@admin.register(DishWord)
class DishWordAdmin(admin.ModelAdmin):
    list_display = ["dish", "word"]
    list_filter = ["dish"]
    search_fields = ["dish", "word"]
