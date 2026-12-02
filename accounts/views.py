from django.contrib import messages
from django.contrib.auth import login
from django.shortcuts import redirect, render
from django.shortcuts import get_object_or_404, redirect, render
from django.db.models import Count
from foods.models import Recipe

# get_user_model returns whatever model AUTH_USER_MODEL names, so here that’s accounts.User
from django.contrib.auth import get_user_model
User = get_user_model()

from .forms import RegisterForm

# (classification key, card/heading word), in card order
PROFILE_CARDS = [("imported", "Imported"), ("customised", "Customised"), ("user", "Created")]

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
    counts = profile_user.recipes_created.aggregate(**{
        key: Count('pk', filter=Recipe.classification_filter(key))
        for key, _ in PROFILE_CARDS
    })

    # PROFILE_CARDS
    cards = [{'key': key, 'label': label, 'count': counts[key]} for key, label in PROFILE_CARDS]
    return render(request, "accounts/user_profile.html", {
        "profile_user": profile_user,
        "cards": cards,
    })


def user_recipes(request, username):
    profile_user = get_object_or_404(User, username=username)
    recipes = profile_user.recipes_created.order_by("name")
    # --- CHANGE: optional ?class= filter from the profile cards ---
    labels = dict(PROFILE_CARDS)
    kind = request.GET.get("class", "")
    if kind in labels:
        recipes = recipes.filter(Recipe.classification_filter(kind))
    return render(request, "accounts/user_recipes.html", {
        "profile_user": profile_user,
        "recipes": recipes,
        "kind_label": labels.get(kind),
    })