import json
import re
from django.contrib import messages
from django.shortcuts import render, get_object_or_404, redirect
from django.views.decorators.http import require_POST 
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db.models import ProtectedError, Prefetch, Count, Q
from django.db.models.functions import Lower
from django.http import JsonResponse
from django.urls import reverse
from django.core.paginator import Paginator
from django.utils.http import url_has_allowed_host_and_scheme

from .forms import IngredientForm, RecipeForm, IngredientLineFormSet, UnitForm, save_mass_weights
from .models import Ingredient, Recipe, RecipeIngredient, Unit, IngredientCategory, IngredientWeight, DietLabel
from accounts.models import IngredientFlag, CategoryFlag

from .recipe_apis.api_models import RecipeImported
from .recipe_apis.recipeapi_io.api_views import import_initial
from .recipe_apis.recipeapi_io.recipe_api import RecipeAPIError, source_info, to_form_initial
from .recipe_apis.local_api import get_original, refresh_original, write_original_recipe


# categories left out of the category flag table (lowercase)
EXCLUDED_CATEGORIES = {"other", "misc", "condiment", "beverage"}
SWEET_MEAL_TYPES = {"dessert", "snack", "drink", "appetizer"}   # sweetener swaps only make sense in sweet-type dishes
SWEETENER_CATEGORIES = {"sweetener"}
# page sizes offered on the Ingredients list 
PAGE_SIZES = (10, 20, 50, 100)
DEFAULT_PAGE_SIZE = 20


# --- UNITS ---
def _unit_data():
    return [u.as_dict() for u in Unit.objects.all()]

# {"flour": ["cup"], ...}: weights that already have grams, so the form doesn't ask for them
def _filled_weights():
    filled = {}
    rows = IngredientWeight.objects.filter(grams__isnull=False).values_list("ingredient__name", "unit_id")
    for name, unit in rows:
        filled.setdefault(name.lower(), []).append(unit)
    return filled

# textures already used, for the form's suggestions
def _textures():
    return (RecipeIngredient.objects.exclude(texture="")
            .order_by("texture").values_list("texture", flat=True).distinct())

@require_POST
def unit_add(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Login required.'}, status=401)
    form = UnitForm(request.POST)
    if not form.is_valid():
        return JsonResponse({'errors': form.errors.get_json_data()}, status=400)
    unit = form.save(commit=False)
    unit.created_by = request.user
    unit.save()
    return JsonResponse({'unit': unit.as_dict()}, status=201)


def _category_flags(user):
    flags = {}
    if user.is_authenticated:
        for flag in CategoryFlag.objects.filter(user=user):
            flags.setdefault(flag.category_id, []).append(flag)
    return flags

def _shown_categories():
    return (IngredientCategory.objects
            .annotate(lower_name=Lower("name"))
            .exclude(lower_name__in=EXCLUDED_CATEGORIES))

# helpers for pagination and returning to the same list page
def _page_size(request):
    try:
        size = int(request.GET.get('per_page', DEFAULT_PAGE_SIZE))
    except ValueError:
        return DEFAULT_PAGE_SIZE
    return size if size in PAGE_SIZES else DEFAULT_PAGE_SIZE


# fallback page is a parameter (ingredients by default, so existing calls don't change)
def _back_to_list(request, fallback='foods:ingredient_list'):
    next_url = request.POST.get('next', '')
    if url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()},
                                       require_https=request.is_secure()):
        return redirect(next_url)
    return redirect(fallback)


# --- INGREDIENT ---

def ingredient_list(request):
    if request.method == 'POST':
        # check for user auth first, throw them to login page if not
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())

        form = IngredientForm(request.POST)
        if form.is_valid():
            ingredient = form.save()
            # offer Undo on the notice bar
            request.session['undo_ingredient'] = ingredient.pk
            messages.success(request, f'Added ingredient "{ingredient.name}".',
                             extra_tags='undo-ingredient')
            return redirect(request.get_full_path())
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
    else:
        form = IngredientForm()

    q = request.GET.get('q', '').strip()
    per_page = _page_size(request)

    # only non-excluded categories, stored on ingredient.shown_categories
    ingredients = Ingredient.objects.prefetch_related(
        Prefetch('categories', queryset=_shown_categories(), to_attr='shown_categories'))
    if q:
        ingredients = ingredients.filter(name__icontains=q)

    if request.user.is_authenticated:
        ingredients = ingredients.prefetch_related(Prefetch(
            'flags',
            queryset=IngredientFlag.objects.filter(user=request.user),
            to_attr='my_flags',
        ))

    page_obj = Paginator(ingredients, per_page).get_page(request.GET.get('page'))

    for ingredient in page_obj:
        # only this user's flags; logged-out users get none
        ingredient.active_flags = {flag.flag_type for flag in getattr(ingredient, 'my_flags', [])}
        # only flags the category sync made
        ingredient.synced_flags = {flag.flag_type for flag in getattr(ingredient, 'my_flags', [])
                                   if flag.source == IngredientFlag.Source.CATEGORY}

    return render(request, 'foods/ingredient_list.html', {
        'page_obj': page_obj,
        'form': form,
        'flag_types': IngredientFlag.Type.choices,
        'q': q,
        'per_page': per_page,
        'page_sizes': PAGE_SIZES,
    })


def category_list(request):
    # categories with this user's flags (empty dict when logged out)
    category_flags = _category_flags(request.user)
    categories = list(_shown_categories())
    for category in categories:
        category.active_flags = {f.flag_type for f in category_flags.get(category.pk, [])}

    return render(request, 'foods/category_list.html', {
        'categories': categories,
        'flag_types': IngredientFlag.Type.choices,
    })

@require_POST
@login_required
def ingredient_delete(request, pk):
    ingredient = get_object_or_404(Ingredient, pk=pk)
    name = ingredient.name

    # Ingredient has Protected
    try:
        ingredient.delete()
    except ProtectedError as e:
        # Get recipe entries with said ingredients, list their name values (<Recipe:recipe__name> => recipe__name),
        # convert the queryset to list, then convert the list to string in ',' separator format
        in_use = ', '.join(
            list(Recipe.objects.filter(ingredients__name=name).values_list('name', flat=True))
            )
        messages.error(request, f"\'{name}\' is used in Recipes: \'{in_use}\'. Cannot delete.")
        return _back_to_list(request)

    messages.success(request, f'Deleted ingredient "{name}".')
    return _back_to_list(request)


# Undo for "New ingredient"
@login_required
@require_POST
def ingredient_undo(request, pk):
    # only the session that just added it can undo
    if request.session.get('undo_ingredient') != pk:
        messages.error(request, "That add can no longer be undone.")
        return _back_to_list(request)
    del request.session['undo_ingredient']

    ingredient = get_object_or_404(Ingredient, pk=pk)
    name = ingredient.name
    try:
        ingredient.delete()
    except ProtectedError:
        messages.error(request, f'"{name}" is already used in a recipe, so it was kept.')
    else:
        messages.success(request, f'Undid adding "{name}".')
    return _back_to_list(request)


# --- Flags ---

@require_POST
def ingredient_flag_toggle(request, pk):

    # require login
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Login required.'}, status=401)

    ingredient = get_object_or_404(Ingredient, pk=pk)
    flag_type = request.POST.get('flag_type')
    if flag_type not in IngredientFlag.Type.values:
        return JsonResponse({'error': 'Unknown flag type.'}, status=400)

    active = request.POST.get('active') == '1'
    if active:
        IngredientFlag.objects.get_or_create(user=request.user, ingredient=ingredient, flag_type=flag_type)
    else:
        IngredientFlag.objects.filter(user=request.user, ingredient=ingredient, flag_type=flag_type).delete()

    return JsonResponse({'ingredient': ingredient.pk, 'flag_type': flag_type, 'active': active})

@require_POST
def category_flag_toggle(request, pk):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Login required.'}, status=401)

    # excluded categories can't be flagged (404)
    category = get_object_or_404(_shown_categories(), pk=pk)
    flag_type = request.POST.get('flag_type')
    if flag_type not in IngredientFlag.Type.values:
        return JsonResponse({'error': 'Unknown flag type.'}, status=400)

    active = request.POST.get('active') == '1'
    changed = CategoryFlag.set_flag(request.user, category, flag_type, active)

    return JsonResponse({'category': category.pk, 'flag_type': flag_type, 'active': active,
                         'ingredients': changed})



# --- RECIPE ---

def recipe_list(request):
    q = request.GET.get('q', '').strip()
    per_page = _page_size(request)
    hidden = [key for key in request.GET.getlist('hide') if key in Recipe.CLASSIFICATIONS]
    # excluded ingredients, comma-separated ("beef, peanut")
    exclude = request.GET.get('exclude', '').strip()
    excluded = [word.strip() for word in exclude.split(',') if word.strip()]


    # label filters + name-or-ingredient search
    diet_labels = list(DietLabel.objects.prefetch_related("blocked_categories", "exceptions"))
    labels_by_key = {diet_label.key: diet_label for diet_label in diet_labels}
    labels = [key for key in request.GET.getlist('label') if key in labels_by_key]
    recipes = Recipe.objects.all()
    if q:
        # recipes whose name matches, or that use an ingredient whose name matches
        by_ingredient = RecipeIngredient.objects.filter(ingredient__name__icontains=q).values('recipe')
        recipes = recipes.filter(Q(name__icontains=q) | Q(pk__in=by_ingredient))

    # every selected label must hold (dairy free AND sugar free)
    for key in labels:
        recipes = recipes.filter(labels_by_key[key].recipe_filter())


    # drop recipes using any excluded ingredient (by name or base)
    if excluded:
        match = Q()
        for word in excluded:
            match |= (Q(ingredient__name__iregex=r'\b' + re.escape(word))
                      | Q(ingredient__base__name__iregex=r'\b' + re.escape(word)))
        recipes = recipes.exclude(pk__in=RecipeIngredient.objects.filter(match).values('recipe'))


    # chip counts: everything matching the search, before any chip hides rows
    counts = recipes.aggregate(**{
        key: Count('pk', filter=Recipe.classification_filter(key))
        for key in Recipe.CLASSIFICATIONS
    })

    for key in hidden:
        recipes = recipes.exclude(Recipe.classification_filter(key))

    page_obj = Paginator(recipes, per_page).get_page(request.GET.get('page'))
    for recipe in page_obj:
        recipe.user_can_edit = recipe.can_edit(request.user)

    # each chip links to the current URL with its own class toggled in/out of ?hide=
    chips = []
    for key, label in Recipe.CLASSIFICATIONS.items():
        params = request.GET.copy()
        params.pop('page', None)
        params.setlist('hide', [h for h in hidden if h != key] if key in hidden else hidden + [key])
        chips.append({
            'key': key, 'label': label, 'count': counts[key],
            'on': key not in hidden, 'url': '?' + params.urlencode(),
        })

    # label chips toggle ?label= (on = filter active)
    label_chips = []
    for diet_label in diet_labels:
        key = diet_label.key
        params = request.GET.copy()
        params.pop('page', None)
        params.setlist('label', [l for l in labels if l != key] if key in labels else labels + [key])
        label_chips.append({'key': key, 'label': diet_label.name, 'on': key in labels, 'url': '?' + params.urlencode()})



    return render(request, 'foods/recipe_list.html', {
        'page_obj': page_obj,
        'chips': chips,
        'q': q,
        'exclude': exclude,
        'hidden': hidden,
        'labels': labels,
        'label_chips': label_chips,
        'per_page': per_page,
        'page_sizes': PAGE_SIZES,
    })

# --- SUGGESTIONS ---
# words that never count as a name match
# + classic/traditional/... ("Apple Pie Classic" no longer matches "Eggs Benedict Classic")
SUGGEST_STOP_WORDS = {"and", "with", "the", "of", "in", "on", "style", "easy", "homemade",
                      "classic", "traditional", "simple", "quick", "best", "basic"}

def _name_words(name, drop=()):
    words = set(re.findall(r"[a-z]+", name.lower()))
    return {w for w in words if len(w) >= 3} - SUGGEST_STOP_WORDS - set(drop)


# plural -> singular for dish words ("tacos" -> "taco", "sandwiches" -> "sandwich")
def _singular(word):
    if word.endswith(("ches", "shes", "xes", "sses")):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word

def _singular_words(name):
    return {_singular(w) for w in _name_words(name)}

# flagged lines that make the dish ("Pie dough" in "Apple Pie"); these can't be swapped
def _defining_ids(recipe, flagged):
    title = _singular_words(recipe.name)
    parts = set()
    for dish, words in Recipe.DISH_WORDS.items():
        if dish in title:
            parts |= set(words)
    return {line.ingredient_id for line in flagged if _singular_words(line.ingredient.name) & parts}

# flagged sweeteners get no swap suggestion outside sweet meal types
def _no_swap_ids(recipe, flagged):
    if recipe.meal_type in SWEET_MEAL_TYPES:
        return set()
    return {line.ingredient_id for line in flagged
            if any(c.name.lower() in SWEETENER_CATEGORIES for c in line.ingredient.categories.all())}


# recipes with none of the user's flagged ingredients (directly or through a base)
def _without_flagged(recipes, user):
    my_flagged = IngredientFlag.objects.filter(user=user).values("ingredient")
    return recipes.exclude(pk__in=RecipeIngredient.objects.filter(
        Q(ingredient__in=my_flagged) | Q(ingredient__base__in=my_flagged)
    ).values("recipe"))

# most ingredients in common with this recipe (flagged ones don't count) first
def _rank_by_shared(recipes, lines):
    keep_ids = [line.ingredient_id for line in lines if not line.ingredient_flags]
    return (recipes.annotate(shared=Count("recipeingredient",
                                          filter=Q(recipeingredient__ingredient_id__in=keep_ids),
                                          distinct=True))
                   .order_by("-shared", "name"))


# recipes like this one that contain none of the user's flagged ingredients
def _alternative_recipes(recipe, lines, user, limit=5):
    flagged_lines = [line for line in lines if line.ingredient_flags]
    if not user.is_authenticated or not flagged_lines:
        return []

    # "beef taco" with beef flagged -> match on "taco" only
    flagged_words = set()
    for line in flagged_lines:
        flagged_words |= _name_words(line.ingredient.name)
        # base names don't count as a match either
        for base in line.ingredient.base.all():
            flagged_words |= _name_words(base.name)
    key_words = _name_words(recipe.name, flagged_words)
    if not key_words:
        return []

    name_match = Q()
    for word in key_words:
        name_match |= Q(name__icontains=word)

    # same meal type only; shared helpers 
    candidates = Recipe.objects.exclude(pk=recipe.pk).filter(name_match)
    if recipe.meal_type:                     # recipes with no meal type aren't restricted
        candidates = candidates.filter(meal_type=recipe.meal_type)
    return list(_rank_by_shared(_without_flagged(candidates, user), lines)[:limit])


# same meal type, for when a defining ingredient is flagged
def _same_type_recipes(recipe, lines, user, skip_ids=(), limit=5):
    if not recipe.meal_type:
        return []
    candidates = (Recipe.objects.filter(meal_type=recipe.meal_type)
                  .exclude(pk=recipe.pk).exclude(pk__in=skip_ids))
    return list(_rank_by_shared(_without_flagged(candidates, user), lines)[:limit])


# Ingredient substitution Helpers

# "Ground beef" (base Beef) -> subject {"beef"}, form {"ground"}
def _subject_and_form(ingredient):
    words = _name_words(ingredient.name)
    base_words = set().union(*(_name_words(b.name) for b in ingredient.base.all()))
    subject = (words & base_words) or words
    return subject, words - subject

# for each flagged ingredient, unflagged ingredients that could replace it
# skip = ingredient ids that define the recipe (no swaps for those)
def _ingredient_substitutes(flagged, lines, user, limit=4, skip=()):
    if not user.is_authenticated or not flagged:
        return []

    my_flagged = IngredientFlag.objects.filter(user=user).values("ingredient")
    pool = list(
        Ingredient.objects.exclude(pk__in=[line.ingredient_id for line in lines])
        .exclude(pk__in=my_flagged)
        .exclude(base__in=my_flagged)
        .annotate(uses=Count("recipeingredient", distinct=True))
        .prefetch_related("categories")
    )

    results = []
    for line in flagged:

        if line.ingredient_id in skip:
            continue

        ingredient = line.ingredient
        subject, form = _subject_and_form(ingredient)

        own = {c.name.lower() for c in ingredient.categories.all()}
        for base in ingredient.base.all():
            own |= {c.name.lower() for c in base.categories.all()}
        related = IngredientCategory.related_names(own)
        specific = related - EXCLUDED_CATEGORIES

        scored = []
        for cand in pool:
            words = _name_words(cand.name)
            if words & subject:              # "Wagyu beef slice" is still beef
                continue
            cats = {c.name.lower() for c in cand.categories.all()}
            shared_form = len(words & form)
            if cats & specific:
                cat = min(cats & specific)
            elif cats & related and shared_form:   # generic ("other"): needs a form word
                cat = min(cats & related)
            else:
                continue
            scored.append((-shared_form, -len(cats & own), -cand.uses, cand.name.lower(), cat, cand))
        scored.sort(key=lambda s: s[:5])

        # best one per category first (meat, poultry, fish...), then the rest
        best_per_cat = {}
        for s in scored:
            best_per_cat.setdefault(s[4], s)
        firsts = sorted(best_per_cat.values(), key=lambda s: s[:5])
        rest = [s for s in scored if best_per_cat[s[4]] is not s]

        subs = [s[-1] for s in (firsts + rest)[:limit]]
        if subs:
            results.append({"line": line, "subs": subs})
    return results

def recipe_detail(request, pk):
    recipe = get_object_or_404(Recipe.objects.select_related("created_by", "modified_by", "original"), pk=pk)
    # categories is many-to-many; "via" names only the categories the user flagged 
    lines_qs = (recipe.recipeingredient_set.select_related('ingredient', 'unit')
                .prefetch_related('ingredient__categories', 'ingredient__weights',
                                  'ingredient__base__categories'))


    if request.user.is_authenticated:
        lines_qs = lines_qs.prefetch_related(Prefetch(
            'ingredient__flags',
            queryset=IngredientFlag.objects.filter(user=request.user),
            to_attr='my_flags',
        ),
        Prefetch(
            'ingredient__base__flags',
            queryset=IngredientFlag.objects.filter(user=request.user),
            to_attr='my_flags',
        ),  # inherit flags from base ingredients
        )
    lines = list(lines_qs)
    flagged_categories = (set(CategoryFlag.objects.filter(user=request.user)
                              .values_list("category_id", "flag_type"))
                          if request.user.is_authenticated else set())
    # only this user's flags; logged-out users get none
    for line in lines:
        line.ingredient_flags = list(getattr(line.ingredient, 'my_flags', []))
        line.weights = json.dumps({w.unit_id: w.grams for w in line.ingredient.weights.all()})

        for flag in line.ingredient_flags:
            flag.via = (", ".join(c.name for c in line.ingredient.categories.all()
                                  if (c.pk, flag.flag_type) in flagged_categories)
                        if flag.source == IngredientFlag.Source.CATEGORY else "")

        # inherit flags from base ingredients
        # ground beef (base: beef) + beef flagged -> ground beef shows "Dislike via Beef"
        own_types = {flag.flag_type for flag in line.ingredient_flags}
        for base in line.ingredient.base.all():
            for flag in getattr(base, 'my_flags', []):
                if flag.flag_type not in own_types:
                    flag.via = base.name
                    line.ingredient_flags.append(flag)
                    own_types.add(flag.flag_type)
    flagged = list({line.ingredient_id: line for line in lines if line.ingredient_flags}.values())
    alternatives = _alternative_recipes(recipe, lines, request.user)
    # defining ingredients -> same-type recipes instead of swaps
    defining_ids = _defining_ids(recipe, flagged)
    defining = [line for line in flagged if line.ingredient_id in defining_ids]
    substitutes = _ingredient_substitutes(flagged, lines, request.user,
                                          skip=defining_ids | _no_swap_ids(recipe, flagged))
    same_type = (_same_type_recipes(recipe, lines, request.user,
                                    skip_ids=[r.pk for r in alternatives])
                 if defining else [])

    # current user's saved lists, marking the ones that already hold this recipe
    my_lists, saved_ids = [], set()
    if request.user.is_authenticated:
        my_lists = list(request.user.saved_lists.all())
        saved_ids = set(recipe.saved_in.filter(user=request.user).values_list("pk", flat=True))
        for saved_list in my_lists:
            saved_list.has_recipe = saved_list.pk in saved_ids

    # "I tried this" state + count
    tried = (request.user.is_authenticated
             and recipe.tried_by.filter(user=request.user).exists())
    tried_count = recipe.tried_by.count()


    return render(request, 'foods/recipe_detail.html', {
        'recipe': recipe,
        'lines': lines,
        'flagged': flagged,
        'can_edit': recipe.can_edit(request.user),
        'show_original': bool(
            recipe.original_id
            and (recipe.type == Recipe.Type.ORIGINAL or recipe.modified_by_id)
        ),
        'unit_data': _unit_data(),
        'my_lists': my_lists,
        'saved_in': [saved_list for saved_list in my_lists if saved_list.has_recipe],
        'in_any_list': bool(saved_ids),
        'alternatives': alternatives,
        'substitutes': substitutes,
        'defining': defining,
        'same_type': same_type,
        'tried': tried,
        'tried_count': tried_count,
    })


# list of every stored RecipeImported
def imported_list(request):
    # server search + pagination
    q = request.GET.get('q', '').strip()
    per_page = _page_size(request)

    imports = RecipeImported.objects.all()
    if q:
        imports = imports.filter(name__icontains=q)

    page_obj = Paginator(imports, per_page).get_page(request.GET.get('page'))
    return render(request, 'foods/recipe_imported_list.html', {
        'page_obj': page_obj,
        'q': q,
        'per_page': per_page,
        'page_sizes': PAGE_SIZES,
    })


# separate page for the original API copy
def recipe_imported(request, pk):
    imported = get_object_or_404(RecipeImported, pk=pk)
    recipe_data, lines, _ = to_form_initial(imported.data)
    return render(request, 'foods/recipe_imported_detail.html', {
        'imported': imported,
        'recipe_data': recipe_data,
        'lines': lines,
        'in_recipe_list': imported.recipes.filter(type=Recipe.Type.ORIGINAL).exists(),
    })


# add a stored import to the recipe list as "Imported from API"
@login_required
def imported_add(request, pk):
    imported = get_object_or_404(RecipeImported, pk=pk)
    # keep the Recipe so we can redirect to it
    recipe = imported.recipes.filter(type=Recipe.Type.ORIGINAL).first()
    if recipe:
        messages.info(request, f'"{imported.name}" is already in the recipe list.')
    else:
        recipe = write_original_recipe(imported, user=request.user)
        messages.success(request, f'Added "{imported.name}" to the recipe list.')
    return redirect('foods:recipe_detail', pk=recipe.pk)



# customise with an ingredient swap
# "12:34" -> (12, 34); anything else -> None
def _parse_swap(value):
    try:
        old_id, new_id = (int(x) for x in (value or "").split(":"))
    except ValueError:
        return None
    return old_id, new_id

# Add form initial data copied from an existing recipe; only the swapped line changes
def _copy_initial(src, swap):
    old_id, new = swap or (None, None)
    recipe_initial = {
        "name": src.name,
        "description": src.description,
        "instructions": src.instructions,
        "servings": src.servings,
        "source_url": src.source_url,
        "meal_type": src.meal_type,
    }
    line_initial = []
    for line in src.recipeingredient_set.select_related("ingredient"):
        line_initial.append({
            "name": new.name if line.ingredient_id == old_id else line.ingredient.name,
            "texture": line.texture,
            "quantity": line.form_quantity,
            "unit": line.unit_id,
            "optional": line.optional,
            "unit_type": Unit.MASS if line.as_mass else "",
        })
    return recipe_initial, line_initial


# recipe_form.html
@login_required
def recipe_create(request):
    # ?from=<recipe pk>&swap=<old>:<new> -> customised copy
    src = None      # holds the recipe from recipe_detail -> swap ingredient
    from_id = request.GET.get("from", "")
    if from_id.isdigit():
        src = get_object_or_404(Recipe.objects.select_related("original"), pk=from_id)
        swap = None
        parsed = _parse_swap(request.GET.get("swap"))
        if parsed:
            old_id, new_id = parsed
            new = Ingredient.objects.filter(pk=new_id).first()
            if new and src.recipeingredient_set.filter(ingredient_id=old_id).exists():
                swap = (old_id, new)
        recipe_initial, line_initial = _copy_initial(src, swap)
        if request.method == "GET":
            messages.info(request, f'Customising "{src.name}". Review it, then press Save.')
    else:
        try:
            recipe_initial, line_initial = import_initial(request)
        except RecipeAPIError as e:
            messages.error(request, str(e))
            return redirect("foods:recipe_import")


    # build lines first, pass it in, handle unchanged imports
    lines = IngredientLineFormSet(request.POST or None, prefix="lines",
                                  initial=line_initial)
    form = RecipeForm(request.POST or None, initial=recipe_initial,
                      import_lines=lines if recipe_initial else None,
                      manual=not recipe_initial)

    if request.method == "POST" and all([form.is_valid(), lines.is_valid()]):
        api_id = request.GET.get("import")
        # unchanged import -> one "original" Recipe per API recipe
        if api_id and form.is_unchanged:
            original = get_original(api_id)  # stored by import_initial() -> get_recipe() above
            if original.recipes.filter(type=Recipe.Type.ORIGINAL).exists():
                messages.info(request, f'"{original.name}" is already in the recipe list.')
            else:
                write_original_recipe(original, user=request.user)
                messages.success(request, f'Added original "{original.name}".')
            save_mass_weights(lines)
            return redirect("foods:recipe_list")
        else:
            source = source_info(api_id) if api_id else None  # None -> model default: manual
            original = get_original(api_id) if api_id else None
            # a copy keeps where the source recipe came from >>>
            if src:
                source = {"source": src.source, "source_name": src.source_name}
                original = src.original
            recipe = form.save_with_lines(lines, user=request.user, source=source, original=original)
            save_mass_weights(lines)
            messages.success(request, f'Added recipe "{recipe.name}".')     

            # go to the new copy
            if src:
                return redirect("foods:recipe_detail", pk=recipe.pk)
     
            # if the recipe add came from importing from API, pull them back to the import from API page
            if request.GET.get("import"):
                return redirect("foods:recipe_import")
            # else, pull them back to the recipe list
            return redirect("foods:recipe_list")
    return render(request, "foods/recipe_form.html", {
        "form": form,
        "lines": lines,
        "all_ingredients": Ingredient.objects.order_by("name"),
        "all_textures": _textures(),
        "unit_data": _unit_data(),
        "weight_data": _filled_weights(),
    })


@login_required
def recipe_edit(request, pk):
    recipe = get_object_or_404(Recipe.objects.select_related("original"), pk=pk)

    # imported entries go to Customise instead
    if recipe.classification == "imported" and recipe.original_id:
        messages.info(request, "Imported recipes aren't edited directly. Customise it to make your own copy.")
        return redirect(f"{reverse('foods:recipe_create')}?import={recipe.original.source_ref}")

    if not recipe.can_edit(request.user):
        messages.error(request, "You can only edit recipes you added.")
        return redirect("foods:recipe_detail", pk=pk)
    
    initial = [
        {
            "name": line.ingredient.name,
            "texture": line.texture,
            "quantity": line.form_quantity,
            "unit": line.unit_id,
            "optional": line.optional,
            "unit_type": Unit.MASS if line.as_mass else "",
        }
        for line in recipe.recipeingredient_set.select_related("ingredient")
    ]
    lines = IngredientLineFormSet(request.POST or None, prefix="lines", initial=initial)
    form = RecipeForm(request.POST or None, instance=recipe, import_lines=lines)

    if request.method == "POST" and all([form.is_valid(), lines.is_valid()]):
        if form.is_unchanged:
            save_mass_weights(lines)
            messages.info(request, "No changes made.")
            return redirect("foods:recipe_detail", pk=recipe.pk)
        recipe = form.save_with_lines(lines, user=request.user, track_changes=True)
        save_mass_weights(lines)
        messages.success(request, f'Updated recipe "{recipe.name}".')
        return redirect("foods:recipe_detail", pk=recipe.pk)
    
    return render(request, "foods/recipe_form.html", {
        "form": form,
        "lines": lines,
        "all_ingredients": Ingredient.objects.order_by("name"),
        "recipe": recipe,
        "unit_data": _unit_data(),
        "weight_data": _filled_weights(),
    })


@require_POST
@login_required
def recipe_delete(request, pk):
    recipe = get_object_or_404(Recipe, pk=pk)

    if not recipe.can_edit(request.user):
        messages.error(request, "You can only delete recipes you added.")
        return redirect("foods:recipe_detail", pk=pk)
    name = recipe.name
    recipe.delete()
    messages.success(request, f'Deleted recipe "{name}".')
    return _back_to_list(request, 'foods:recipe_list')


@login_required
def imported_refresh(request, pk):
    imported = get_object_or_404(RecipeImported, pk=pk)
    try:
        updated = refresh_original(imported)
    except RecipeAPIError as e:
        messages.error(request, str(e))
    else:
        if updated:
            messages.success(request, f'Updated "{imported.name}" from {imported.source_name}.')
        else:
            messages.info(request, "Already up to date.")
    return redirect("foods:recipe_imported", pk=pk)
