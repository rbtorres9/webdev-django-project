from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.shortcuts import redirect, render
from django.shortcuts import get_object_or_404, redirect, render
from django.db.models import Count
from django.http import JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_POST

from foods.models import Recipe

from .models import SavedList
# get_user_model returns whatever model AUTH_USER_MODEL names, so here that’s accounts.User
from django.contrib.auth import get_user_model
User = get_user_model()



from .forms import RegisterForm, SettingsForm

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


@login_required
def account_settings(request):
    account_form = SettingsForm(instance=request.user)
    password_form = PasswordChangeForm(user=request.user)

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "profile":
            account_form = SettingsForm(request.POST, instance=request.user)
            if account_form.is_valid():
                account_form.save()
                messages.success(request, "Your details were updated.")
                return redirect("accounts:settings")

        elif action == "password":
            password_form = PasswordChangeForm(user=request.user, data=request.POST)
            if password_form.is_valid():
                user = password_form.save()
                update_session_auth_hash(request, user)
                messages.success(request, "Your password was changed.")
                return redirect("accounts:settings")

    return render(request, "accounts/user_settings.html", {
        "account_form": account_form,
        "password_form": password_form,
    })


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
        "saved_list_count": profile_user.saved_lists.count(),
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


def saved_lists(request, username):
    profile_user = get_object_or_404(User, username=username)
    lists = profile_user.saved_lists.annotate(recipe_count=Count("recipes"))
    return render(request, "accounts/user_saved_list.html", {
        "profile_user": profile_user,
        "lists": lists,
    })


def saved_list_detail(request, username, pk):
    saved_list = get_object_or_404(SavedList, pk=pk, user__username=username)
    return render(request, "accounts/user_saved_detail.html", {
        "profile_user": saved_list.user,
        "saved_list": saved_list,
        "recipes": saved_list.recipes.order_by("name"),
    })



#  JSON endpoints for the Save menu on recipe detail
def _list_json(saved_list):
    return {
        "id": saved_list.pk,
        "name": saved_list.name,
        "url": reverse("saved_list_detail", args=[saved_list.user.username, saved_list.pk]),
        "toggle_url": reverse("accounts:saved_list_toggle", args=[saved_list.pk]),
    }


@require_POST
def saved_list_toggle(request, pk):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Login required."}, status=401)

    saved_list = get_object_or_404(SavedList, pk=pk, user=request.user)
    recipe = get_object_or_404(Recipe, pk=request.POST.get("recipe"))

    active = request.POST.get("active") == "1"
    if active:
        saved_list.recipes.add(recipe)
    else:
        saved_list.recipes.remove(recipe)

    return JsonResponse({"list": _list_json(saved_list), "recipe": recipe.pk, "active": active})


@require_POST
def saved_list_create(request):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Login required."}, status=401)

    name = request.POST.get("name", "").strip()
    if not name:
        return JsonResponse({"error": "Enter a list name."}, status=400)
    if len(name) > SavedList._meta.get_field("name").max_length:
        return JsonResponse({"error": "List name is too long."}, status=400)
    if request.user.saved_lists.filter(name__iexact=name).exists():
        return JsonResponse({"error": f'You already have a list called "{name}".'}, status=400)

    saved_list = SavedList.objects.create(user=request.user, name=name)

    # optionally save the current recipe into the new list straight away
    recipe_id = request.POST.get("recipe")
    if recipe_id:
        saved_list.recipes.add(get_object_or_404(Recipe, pk=recipe_id))

    return JsonResponse({"list": _list_json(saved_list), "recipe": recipe_id, "active": bool(recipe_id)},
                        status=201)
