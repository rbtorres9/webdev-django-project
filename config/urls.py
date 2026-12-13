"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.views.generic import RedirectView, TemplateView

from accounts import views as account_views


urlpatterns = [
    path('admin/', admin.site.urls),
    path('', account_views.home, name='home'),
    path('foods/', include('foods.urls')),
    path('accounts/', include('accounts.urls')), # now uses the new 'accounts' app for user auth
    path('user/<str:username>/', account_views.user_profile, name='user_profile'),
    path('user/<str:username>/recipes/', account_views.user_recipes, name='user_recipes'),
    path('user/<str:username>/saved/', account_views.saved_lists, name='saved_lists'),
    path('user/<str:username>/saved/<int:pk>/', account_views.saved_list_detail, name='saved_list_detail'),
    path('user/<str:username>/tried/', account_views.user_tried, name='user_tried'),
    path('user/<str:username>/flags/', account_views.user_flags, name='user_flags'),
    path('dashboard/', account_views.dashboard, name='dashboard'),

    ]

