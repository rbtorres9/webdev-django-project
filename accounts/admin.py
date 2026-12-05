from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User, IngredientFlag, CategoryFlag, SavedList, RecipeTried

admin.site.register(User, UserAdmin)

@admin.register(IngredientFlag)
class IngredientFlagAdmin(admin.ModelAdmin):
    list_display = ["user", "ingredient", "flag_type", "created"]
    list_filter = ["flag_type", "user"]

@admin.register(CategoryFlag)
class CategoryFlagAdmin(admin.ModelAdmin):
    list_display = ["user", "category", "flag_type", "created"]
    list_filter = ["flag_type", "user"]

@admin.register(SavedList)
class SavedListAdmin(admin.ModelAdmin):
    list_display = ["name", "user", "created"]
    list_filter = ["user"]
    filter_horizontal = ["recipes"] 

@admin.register(RecipeTried)
class RecipeTriedAdmin(admin.ModelAdmin):
    list_display = ["user", "recipe", "tried_on"]
    list_filter = ["user"]
    search_fields = ["recipe__name"]
