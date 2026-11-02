from django.contrib import admin
from .models import Ingredient, Recipe, RecipeIngredient, IngredientFlag

class RecipeIngredientInline(admin.TabularInline):
    model = RecipeIngredient
    extra = 1
    autocomplete_fields = ["ingredient"]

@admin.register(Recipe)
class RecipeAdmin(admin.ModelAdmin):
    inlines = [RecipeIngredientInline]

@admin.register(Ingredient)
class IngredientAdmin(admin.ModelAdmin):
    search_fields = ["name"]

@admin.register(IngredientFlag)
class IngredientFlagAdmin(admin.ModelAdmin):
    list_display = ["user", "ingredient", "kind", "created"]
    list_filter = ["kind", "user"]