from django.urls import path
from django.views.generic import RedirectView
from . import views
from .special_utils import json_views
from .recipe_apis.recipeapi_io import api_views

app_name = 'foods'

urlpatterns = [
    path('', RedirectView.as_view(pattern_name='foods:recipe_list', permanent=False)),
    path('ingredients/', views.ingredient_list, name='ingredient_list'),
    path('ingredients/<int:pk>/delete/', views.ingredient_delete, name='ingredient_delete'),
    path('ingredients/<int:pk>/flag/', views.ingredient_flag_toggle, name='ingredient_flag_toggle'),
    path('categories/<int:pk>/flag/', views.category_flag_toggle, name='category_flag_toggle'),
    
    path('units/add/', views.unit_add, name='unit_add'),

    path('recipes/', views.recipe_list, name='recipe_list'),
    path('recipes/new/', views.recipe_create, name='recipe_create'),
    path('recipes/import/', api_views.recipe_import, name='recipe_import'),
    path('recipes/export/', json_views.recipe_export, name='recipe_export'),
    path('recipes/<int:pk>/', views.recipe_detail, name='recipe_detail'),
    path('recipes/<int:pk>/edit/', views.recipe_edit, name='recipe_edit'),
    path('recipes/<int:pk>/delete/', views.recipe_delete, name='recipe_delete'),

    path('recipes/originals/<int:pk>/', views.recipe_original, name='recipe_original'),
    path('recipes/originals/<int:pk>/refresh/', views.original_refresh, name='original_refresh'),

]