from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", auth_views.LoginView.as_view(template_name="registration/login.html", redirect_authenticated_user=True,), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("register/", views.register, name="register"),
    path("settings/", views.account_settings, name="settings"),
    path("saved/recipe/<int:recipe_pk>/", views.recipe_saved_lists, name="recipe_saved_lists"),
    path("saved/delete/", views.saved_lists_delete, name="saved_lists_delete"),
    path("saved/new/", views.saved_list_create, name="saved_list_create"),
    path("saved/<int:pk>/remove/", views.saved_list_remove_recipes, name="saved_list_remove_recipes"),
    path("saved/<int:pk>/rename/", views.saved_list_rename, name="saved_list_rename"),
    path("tried/recipe/<int:recipe_pk>/", views.recipe_tried_toggle, name="recipe_tried_toggle"),
    path("flags/undo/", views.user_flags_undo, name="user_flags_undo"),
    path("recipes/delete/", views.user_recipes_delete, name="user_recipes_delete"),
]