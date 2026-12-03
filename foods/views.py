import json
from django.contrib import messages
from django.shortcuts import render, get_object_or_404, redirect
from django.views.decorators.http import require_POST 
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db.models import ProtectedError, Prefetch, Count
from django.db.models.functions import Lower
from django.http import JsonResponse
from django.urls import reverse
from django.core.paginator import Paginator
from django.utils.http import url_has_allowed_host_and_scheme

from .forms import IngredientForm, RecipeForm, IngredientLineFormSet, UnitForm, save_mass_weights
from .models import Ingredient, Recipe, RecipeIngredient, Unit, IngredientCategory, IngredientWeight
from accounts.models import IngredientFlag, CategoryFlag

from .recipe_apis.api_models import RecipeImported

from .recipe_apis.recipeapi_io.api_views import import_initial
from .recipe_apis.recipeapi_io.recipe_api import RecipeAPIError, source_info, to_form_initial

from .recipe_apis.local_api import get_original, refresh_original, write_original_recipe


# categories left out of the category flag table (lowercase)
EXCLUDED_CATEGORIES = {"other", "misc", "condiment", "beverage"}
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
            messages.success(request, f'Added ingredient "{ingredient.name}".')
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

    recipes = Recipe.objects.all()
    if q:
        recipes = recipes.filter(name__icontains=q)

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

    return render(request, 'foods/recipe_list.html', {
        'page_obj': page_obj,
        'chips': chips,
        'q': q,
        'hidden': hidden,
        'per_page': per_page,
        'page_sizes': PAGE_SIZES,
    })



def recipe_detail(request, pk):
    recipe = get_object_or_404(Recipe.objects.select_related("created_by", "modified_by", "original"), pk=pk)
    # categories is many-to-many; "via" names only the categories the user flagged 
    lines_qs = (recipe.recipeingredient_set.select_related('ingredient', 'unit')
                .prefetch_related('ingredient__categories', 'ingredient__weights'))

    if request.user.is_authenticated:
        lines_qs = lines_qs.prefetch_related(Prefetch(
            'ingredient__flags',
            queryset=IngredientFlag.objects.filter(user=request.user),
            to_attr='my_flags',
        ))
    lines = list(lines_qs)
    flagged_categories = (set(CategoryFlag.objects.filter(user=request.user)
                              .values_list("category_id", "flag_type"))
                          if request.user.is_authenticated else set())
    # only this user's flags; logged-out users get none
    for line in lines:
        line.ingredient_flags = getattr(line.ingredient, 'my_flags', [])
        line.weights = json.dumps({w.unit_id: w.grams for w in line.ingredient.weights.all()})

        for flag in line.ingredient_flags:
            flag.via = (", ".join(c.name for c in line.ingredient.categories.all()
                                  if (c.pk, flag.flag_type) in flagged_categories)
                        if flag.source == IngredientFlag.Source.CATEGORY else "")

    flagged = list({line.ingredient_id: line for line in lines if line.ingredient_flags}.values())


    # current user's saved lists, marking the ones that already hold this recipe
    my_lists, saved_ids = [], set()
    if request.user.is_authenticated:
        my_lists = list(request.user.saved_lists.all())
        saved_ids = set(recipe.saved_in.filter(user=request.user).values_list("pk", flat=True))
        for saved_list in my_lists:
            saved_list.has_recipe = saved_list.pk in saved_ids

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


# recipe_form.html
@login_required
def recipe_create(request):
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
            recipe = form.save_with_lines(lines, user=request.user, source=source, original=original)
            save_mass_weights(lines)
            messages.success(request, f'Added recipe "{recipe.name}".')        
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
