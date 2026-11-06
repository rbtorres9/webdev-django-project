from django.contrib import messages
from django.contrib.auth import login
from django.shortcuts import redirect, render
from django.shortcuts import get_object_or_404, redirect, render

# get_user_model returns whatever model AUTH_USER_MODEL names, so here that’s accounts.User
from django.contrib.auth import get_user_model
User = get_user_model()

from .forms import RegisterForm


def register(request):
    if request.user.is_authenticated:
        return redirect("foods:recipe_list")

    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, f"Welcome, {user.username}! Your account is ready.")            
            return redirect("foods:recipe_list")
    else:
        form = RegisterForm()

    return render(request, "registration/register.html", {"form": form})

def user_profile(request, username):
    profile_user = get_object_or_404(User, username=username)
    return render(request, "accounts/user_profile.html", {"profile_user": profile_user})


def user_recipes(request, username):
    profile_user = get_object_or_404(User, username=username)
    recipes = profile_user.recipes_created.order_by("name")
    return render(request, "accounts/user_recipes.html", {
        "profile_user": profile_user,
        "recipes": recipes,
    })