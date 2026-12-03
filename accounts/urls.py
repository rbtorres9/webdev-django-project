from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", auth_views.LoginView.as_view(template_name="registration/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("register/", views.register, name="register"),
    path("settings/", views.account_settings, name="settings"),
    path("saved/new/", views.saved_list_create, name="saved_list_create"),
    path("saved/<int:pk>/toggle/", views.saved_list_toggle, name="saved_list_toggle"),
]