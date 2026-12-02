from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User, IngredientFlag, CategoryFlag

admin.site.register(User, UserAdmin)

@admin.register(IngredientFlag)
class IngredientFlagAdmin(admin.ModelAdmin):
    list_display = ["user", "ingredient", "flag_type", "created"]
    list_filter = ["flag_type", "user"]

@admin.register(CategoryFlag)
class CategoryFlagAdmin(admin.ModelAdmin):
    list_display = ["user", "category", "flag_type", "created"]
    list_filter = ["flag_type", "user"]
