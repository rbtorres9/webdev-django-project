from django.urls import path
from django.views.generic import RedirectView
from . import views

app_name = 'foods'

urlpatterns = [
    path('', RedirectView.as_view(pattern_name='foods:recipe_list', permanent=False)),
    path('ingredients/', views.ingredient_list, name='ingredient_list'),
    path('ingredients/<int:pk>/delete/', views.ingredient_delete, name='ingredient_delete'),
    path('ingredients/<int:pk>/flag/', views.ingredient_flag_toggle, name='ingredient_flag_toggle'),
    path('recipes/', views.recipe_list, name='recipe_list'),
    path('recipes/new/', views.recipe_create, name='recipe_create'),
    path('recipes/<int:pk>/', views.recipe_detail, name='recipe_detail'),
    path('recipes/<int:pk>/edit/', views.recipe_edit, name='recipe_edit'),
    path('recipes/<int:pk>/delete/', views.recipe_delete, name='recipe_delete'),
]