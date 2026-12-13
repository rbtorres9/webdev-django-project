from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.shortcuts import redirect, render
from django.shortcuts import get_object_or_404, redirect, render
from django.db import transaction
from django.db.models import Count
from datetime import timedelta
from django.db.models import Q
from django.utils import timezone
from django.db.models.functions import Lower

from django.http import Http404, JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_POST

from foods.models import Recipe, Ingredient, IngredientCategory

from .models import SavedList, RecipeTried, IngredientFlag, CategoryFlag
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
        "tried_count": profile_user.tried_recipes.count(),
    })


DELETABLE_CLASSES = ("customised", "user")

def user_recipes(request, username):
    profile_user = get_object_or_404(User, username=username)
    recipes = profile_user.recipes_created.order_by("name")
    labels = dict(PROFILE_CARDS)
    kind = request.GET.get("class", "")
    if kind in labels:
        recipes = recipes.filter(Recipe.classification_filter(kind))
    return render(request, "accounts/user_recipes.html", {
        "profile_user": profile_user,
        "recipes": recipes,
        "kind_label": labels.get(kind),
        "kind": kind,
        "can_delete": request.user == profile_user and kind in DELETABLE_CLASSES,
    })


# --- Recipes Tried View ---
def user_tried(request, username):
    profile_user = get_object_or_404(User, username=username)
    tried = profile_user.tried_recipes.select_related("recipe")
    return render(request, "accounts/user_tried_recipes.html", {
        "profile_user": profile_user,
        "tried": tried,
    })

# --- Manage Food Flags View ---

# {"value", "label", "via"} for each flag, in IngredientFlag.Type order
def _flag_items(flags, name_of, via_of=lambda flag: ""):
    order = {value: i for i, value in enumerate(IngredientFlag.Type.values)}
    labels = dict(IngredientFlag.Type.choices)
    items = {}
    for flag in flags:
        obj = name_of(flag)
        item = items.setdefault(obj.pk, {"obj": obj, "flags": []})
        item["flags"].append({"value": flag.flag_type, "label": labels[flag.flag_type], "via": via_of(flag)})
    for item in items.values():
        item["flags"].sort(key=lambda f: order[f["value"]])
    return sorted(items.values(), key=lambda item: item["obj"].name.lower())


# posted "<pk>:<flag_type>" values named `name`, as a set of (pk, flag_type)
def _posted_flags(request, name):
    flags = set()
    for value in request.POST.getlist(name):
        pk, _, flag_type = value.partition(":")
        if pk.isdigit():
            flags.add((int(pk), flag_type))
    return flags


# {(ingredient_id, flag_type): source} / {(category_id, flag_type)} for this user
def _flag_snapshot(user):
    ingredients = {(i, t): src for i, t, src in
                   IngredientFlag.objects.filter(user=user).values_list("ingredient_id", "flag_type", "source")}
    categories = set(CategoryFlag.objects.filter(user=user).values_list("category_id", "flag_type"))
    return ingredients, categories


# Save: every flag whose box was unticked is turned off; ticked boxes stay on.
# A browser doesn't send unticked boxes, so the page also posts every flag it showed
# (shown_*): flags added since the page was opened aren't in there and are left alone.
# Returns (number of boxes unticked, what Undo needs to put back)
def _save_flags(request, user):
    kept_ingredients = _posted_flags(request, "ingredient_flag")
    before_ingredients, before_categories = _flag_snapshot(user)
    off_categories = before_categories & (
        _posted_flags(request, "shown_category_flag") - _posted_flags(request, "category_flag"))
    off_ingredients = before_ingredients.keys() & (
        _posted_flags(request, "shown_ingredient_flag") - kept_ingredients)
    removed = len(off_categories) + len(off_ingredients)
    with transaction.atomic():
        for flag in CategoryFlag.objects.filter(user=user).select_related("category"):
            if (flag.category_id, flag.flag_type) in off_categories:
                CategoryFlag.set_flag(user, flag.category, flag.flag_type, False)
        # an unticked category also drops the ingredient flags it synced; put back the ones left ticked
        # (only if they were still on: one removed in another tab stays removed)
        existing = set(IngredientFlag.objects.filter(user=user).values_list("ingredient_id", "flag_type"))
        for ingredient_id, flag_type in kept_ingredients & before_ingredients.keys():
            if (ingredient_id, flag_type) not in existing:
                IngredientFlag.objects.get_or_create(user=user, ingredient_id=ingredient_id, flag_type=flag_type)
        for flag in IngredientFlag.objects.filter(user=user):
            if (flag.ingredient_id, flag.flag_type) in off_ingredients:
                flag.delete()

    # Undo restores every flag that went away or changed source (incl. ones a category synced)
    after_ingredients, after_categories = _flag_snapshot(user)
    undo = {
        "categories": [list(key) for key in before_categories - after_categories],
        "ingredients": [[i, t, src] for (i, t), src in before_ingredients.items()
                        if after_ingredients.get((i, t)) != src],
    }
    return removed, undo


# put back the flags from the last Save (stored in the session by user_flags)
def _restore_flags(user, undo):
    category_ids = set(IngredientCategory.objects.filter(
        pk__in=[c for c, _ in undo["categories"]]).values_list("pk", flat=True))
    ingredient_ids = set(Ingredient.objects.filter(
        pk__in=[i for i, _, _ in undo["ingredients"]]).values_list("pk", flat=True))
    with transaction.atomic():
        for category_id, flag_type in undo["categories"]:
            if category_id in category_ids:      # skip anything deleted since
                CategoryFlag.objects.get_or_create(user=user, category_id=category_id, flag_type=flag_type)
        for ingredient_id, flag_type, source in undo["ingredients"]:
            if ingredient_id in ingredient_ids:
                IngredientFlag.objects.update_or_create(
                    user=user, ingredient_id=ingredient_id, flag_type=flag_type,
                    defaults={"source": source})


# only the owner sees their flags; unticked flags are removed when Save is pressed
@login_required
def user_flags(request, username):
    profile_user = get_object_or_404(User, username=username)
    if request.user != profile_user:
        raise Http404

    if request.method == "POST":
        removed, undo = _save_flags(request, profile_user)
        if removed:
            # Undo on the notice bar
            request.session["undo_flags"] = undo
            messages.success(request, f"Removed {removed} flag{'s' if removed != 1 else ''}.",
                             extra_tags="undo-flags")
        else:
            request.session.pop("undo_flags", None)
            messages.info(request, "No changes made.")
        return redirect("user_flags", username=username)

    category_flags = list(CategoryFlag.objects.filter(user=profile_user).select_related("category"))
    flagged = {(f.category_id, f.flag_type) for f in category_flags}

    # flags synced from a category say which flagged categories they came from
    def via(flag):
        if flag.source != IngredientFlag.Source.CATEGORY:
            return ""
        return ", ".join(c.name for c in flag.ingredient.categories.all()
                         if (c.pk, flag.flag_type) in flagged)

    ingredient_flags = (IngredientFlag.objects.filter(user=profile_user)
                        .select_related("ingredient").prefetch_related("ingredient__categories"))
    return render(request, "accounts/user_flags.html", {
        "profile_user": profile_user,
        "categories": _flag_items(category_flags, lambda f: f.category),
        "ingredients": _flag_items(ingredient_flags, lambda f: f.ingredient, via),
    })


# Undo for the last "Removed N flags."
@login_required
@require_POST
def user_flags_undo(request):
    undo = request.session.pop("undo_flags", None)
    if not undo:
        messages.error(request, "That change can no longer be undone.")
    else:
        _restore_flags(request.user, undo)
        messages.success(request, "Flags restored.")
    return redirect("user_flags", username=request.user.username)


# --- Saved List Views ---

def saved_lists(request, username):
    profile_user = get_object_or_404(User, username=username)
    lists = profile_user.saved_lists.annotate(recipe_count=Count("recipes"))
    return render(request, "accounts/user_saved_list.html", {
        "profile_user": profile_user,
        "lists": lists,
        "is_owner": request.user == profile_user,
    })


def saved_list_detail(request, username, pk):
    saved_list = get_object_or_404(SavedList, pk=pk, user__username=username)
    return render(request, "accounts/user_saved_detail.html", {
        "profile_user": saved_list.user,
        "saved_list": saved_list,
        "recipes": saved_list.recipes.order_by("name"),
        "is_owner": request.user == saved_list.user,
    })


# bulk delete lists / remove recipes from a list
def _posted_ids(request):
    return [int(i) for i in request.POST.getlist("ids") if i.isdigit()]


@login_required
@require_POST
def saved_lists_delete(request):
    lists = request.user.saved_lists.filter(pk__in=_posted_ids(request))
    count = lists.count()
    lists.delete()
    if count:
        messages.success(request, f"Deleted {count} list{'s' if count != 1 else ''}.")
    return redirect("saved_lists", username=request.user.username)


@login_required
@require_POST
def saved_list_remove_recipes(request, pk):
    saved_list = get_object_or_404(SavedList, pk=pk, user=request.user)
    recipes = saved_list.recipes.filter(pk__in=_posted_ids(request))
    count = recipes.count()
    saved_list.recipes.remove(*recipes)
    if count:
        messages.success(request, f"Removed {count} recipe{'s' if count != 1 else ''} from \"{saved_list.name}\".")
    return redirect("saved_list_detail", username=request.user.username, pk=saved_list.pk)

@login_required
@require_POST
def user_recipes_delete(request):
    kind = request.POST.get("class", "")
    back = reverse("user_recipes", args=[request.user.username])
    if kind not in DELETABLE_CLASSES:
        return redirect(back)

    recipes = request.user.recipes_created.filter(Recipe.classification_filter(kind),
                                                  pk__in=_posted_ids(request))
    count = recipes.count()
    recipes.delete()
    if count:
        messages.success(request, f"Deleted {count} recipe{'s' if count != 1 else ''}.")
    return redirect(f"{back}?class={kind}")


# one name check for create + rename
def _list_name_error(user, name, exclude_pk=None):
    max_len = SavedList._meta.get_field("name").max_length
    if not name:
        return "Enter a list name."
    if len(name) > max_len:
        return "List name is too long."
    taken = user.saved_lists.filter(name__iexact=name)
    if exclude_pk:
        taken = taken.exclude(pk=exclude_pk)
    if taken.exists():
        return f'You already have a list called "{name}".'
    return None


# create new list in Saved List view
@login_required
@require_POST
def saved_list_create(request):
    name = request.POST.get("name", "").strip()
    error = _list_name_error(request.user, name)
    if error:
        messages.error(request, error)
    else:
        SavedList.objects.create(user=request.user, name=name)
        messages.success(request, f'Created list "{name}".')
    return redirect("saved_lists", username=request.user.username)


# rename one of your own lists
@login_required
@require_POST
def saved_list_rename(request, pk):
    saved_list = get_object_or_404(SavedList, pk=pk, user=request.user)
    name = request.POST.get("name", "").strip()

    # same checks as create; ignore this list itself for duplicates
    error = _list_name_error(request.user, name, exclude_pk=saved_list.pk)
    if error:
        messages.error(request, error)
    elif name != saved_list.name:
        old_name = saved_list.name
        saved_list.name = name
        saved_list.save(update_fields=["name"])
        messages.success(request, f'Renamed "{old_name}" to "{name}".')

    return redirect("saved_list_detail", username=request.user.username, pk=saved_list.pk)


#  JSON endpoints for the Save menu on recipe detail
def _list_json(saved_list):
    return {
        "id": saved_list.pk,
        "name": saved_list.name,
        "url": reverse("saved_list_detail", args=[saved_list.user.username, saved_list.pk]),
    }



# in recipe_detail Saved list view
@require_POST
def recipe_saved_lists(request, recipe_pk):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Login required."}, status=401)

    recipe = get_object_or_404(Recipe, pk=recipe_pk)

    # existing lists the user left ticked (ignore anything that isn't a number)
    wanted_ids = [int(i) for i in request.POST.getlist("lists") if i.isdigit()]

    # new list names: trimmed, blanks dropped, same name in different case kept once
    new_names = {}
    for name in request.POST.getlist("new_lists"):
        name = name.strip()
        if name:
            new_names.setdefault(name.lower(), name)

    max_len = SavedList._meta.get_field("name").max_length
    if any(len(name) > max_len for name in new_names.values()):
        return JsonResponse({"error": "List name is too long."}, status=400)

    taken = (request.user.saved_lists.annotate(lower_name=Lower("name"))
             .filter(lower_name__in=new_names).values_list("name", flat=True).first())
    if taken:
        return JsonResponse({"error": f'You already have a list called "{taken}".'}, status=400)

    with transaction.atomic():
        my_lists = request.user.saved_lists
        recipe.saved_in.add(*my_lists.filter(pk__in=wanted_ids))
        recipe.saved_in.remove(*recipe.saved_in.filter(user=request.user).exclude(pk__in=wanted_ids))

        created = [SavedList.objects.create(user=request.user, name=name) for name in new_names.values()]
        recipe.saved_in.add(*created)

    saved_in = recipe.saved_in.filter(user=request.user).order_by("name")
    return JsonResponse({
        "saved_in": [_list_json(s) for s in saved_in],
        "created": [_list_json(s) for s in created],
    })


# "I tried this" button on recipe detail
@require_POST
def recipe_tried_toggle(request, recipe_pk):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Login required."}, status=401)

    recipe = get_object_or_404(Recipe, pk=recipe_pk)

    # the button sends the state it wants: "1" = mark tried, "0" = undo
    want_tried = request.POST.get("tried") == "1"

    if want_tried:
        RecipeTried.objects.get_or_create(user=request.user, recipe=recipe)
    else:
        RecipeTried.objects.filter(user=request.user, recipe=recipe).delete()

    return JsonResponse({
        "tried": want_tried,
        "count": recipe.tried_by.count(),
    })



# --- User Dashboard ---

ACTIVITY_LABELS = {"imported": "Imported", "customised": "Customised", "user": "Manual Input"}
ACTIVITY_LIMIT = 10
TRIED_PERIODS = [("week", "This Week"), ("month", "This Month"), ("all", "All-time")]
TRIED_LIMIT = 10
TRIED_WINDOW_DAYS = {"week": 7, "month": 30}
LIST_EXPLORER_NEWEST = 10      # shown when the search box is empty
LIST_EXPLORER_LIMIT = 20       # max search results

def _period_start(period):
    """Start of the rolling window (last 7 / 30 days from now); None = all-time."""
    days = TRIED_WINDOW_DAYS.get(period)
    return timezone.now() - timedelta(days=days) if days else None



@login_required
def dashboard(request):

    # Activity Block
    recent = (Recipe.objects.filter(created_at__isnull=False)
                            .select_related("created_by")
                            .order_by("-created_at")[:ACTIVITY_LIMIT])
    activity = [
        {"recipe": r, "key": r.classification, "label": ACTIVITY_LABELS[r.classification]}
        for r in recent
    ]

    # Tried Recipes Block
    period = request.GET.get("tried", "week")
    if period not in dict(TRIED_PERIODS):
        period = "week"
    start = _period_start(period)
    in_period = Q(tried_by__tried_on__gte=start) if start else Q()
    tried_ranking = (Recipe.objects
                     .annotate(tried_count=Count("tried_by", filter=in_period))
                     .filter(tried_count__gt=0)
                     .order_by("-tried_count", "name")[:TRIED_LIMIT])

    # List Explorer Block
    list_query = " ".join(request.GET.get("lists", "").split())
    lists = SavedList.objects.select_related("user").annotate(recipe_count=Count("recipes"))
    if list_query:
        lists = lists.filter(name__icontains=list_query).order_by(Lower("name"))[:LIST_EXPLORER_LIMIT]
    else:
        lists = lists.order_by("-created")[:LIST_EXPLORER_NEWEST]



    return render(request, "accounts/user_dashboard.html", {
        "activity": activity,
        "tried_ranking": tried_ranking,
        "tried_periods": TRIED_PERIODS,
        "tried_period": period,
        "list_query": list_query,
        "explorer_lists": lists,
    })


# --- Home Page ---

# home page; logged-in users go straight to the dashboard
def home(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    return render(request, "home.html")