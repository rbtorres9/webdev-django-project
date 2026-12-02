from django.contrib import messages
from django.shortcuts import render, get_object_or_404, redirect
from django.views.decorators.http import require_POST 
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db.models import ProtectedError, Prefetch
from django.http import JsonResponse

from .forms import IngredientForm, RecipeForm, IngredientLineFormSet, UnitForm
from .models import Ingredient, Recipe, IngredientFlag, Unit, CategoryFlag, IngredientCategory

from .recipe_apis.api_models import RecipeOriginal

from .recipe_apis.recipeapi_io.api_views import import_initial
from .recipe_apis.recipeapi_io.recipe_api import RecipeAPIError, source_info, to_form_initial

from .recipe_apis.local_api import get_original, refresh_original, write_original_recipe


# --- UNITS ---
def _unit_data():
    return [u.as_dict() for u in Unit.objects.all()]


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
    """{category_id: [CategoryFlag, ...]} for this user; empty when logged out."""
    flags = {}
    if user.is_authenticated:
        for flag in CategoryFlag.objects.filter(user=user):
            flags.setdefault(flag.category_id, []).append(flag)
    return flags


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
            return redirect('foods:ingredient_list')
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
    else:
        form = IngredientForm()


    ingredients = Ingredient.objects.prefetch_related('categories')

    # categories with this user's flags
    category_flags = _category_flags(request.user)
    categories = list(IngredientCategory.objects.all())
    for category in categories:
        category.active_flags = {f.flag_type for f in category_flags.get(category.pk, [])}

    if request.user.is_authenticated:
        ingredients = ingredients.prefetch_related(Prefetch(
            'flags',
            queryset=IngredientFlag.objects.filter(user=request.user),
            to_attr='my_flags',
        ))
    for ingredient in ingredients:
        # only this user's flags; logged-out users get none
        ingredient.active_flags = {flag.flag_type for flag in getattr(ingredient, 'my_flags', [])}
        # only flags the category sync made
        ingredient.synced_flags = {flag.flag_type for flag in getattr(ingredient, 'my_flags', [])
                                   if flag.source == IngredientFlag.Source.CATEGORY}


    return render(request, 'foods/ingredient_list.html', {
        'ingredients': ingredients,
        'form': form,
        'flag_types': IngredientFlag.Type.choices,
        'categories': categories,          # ← NEW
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
        return redirect('foods:ingredient_list')

    messages.success(request, f'Deleted ingredient "{name}".')
    return redirect('foods:ingredient_list')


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

    category = get_object_or_404(IngredientCategory, pk=pk)
    flag_type = request.POST.get('flag_type')
    if flag_type not in IngredientFlag.Type.values:
        return JsonResponse({'error': 'Unknown flag type.'}, status=400)

    active = request.POST.get('active') == '1'
    changed = CategoryFlag.set_flag(request.user, category, flag_type, active)

    return JsonResponse({'category': category.pk, 'flag_type': flag_type, 'active': active,
                         'ingredients': changed})



# --- RECIPE ---

def recipe_list(request):
    recipes = list(Recipe.objects.all())
    for recipe in recipes:
        recipe.user_can_edit = recipe.can_edit(request.user)
    return render(request, 'foods/recipe_list.html', {
        'recipes': recipes,
    })


def recipe_detail(request, pk):
    recipe = get_object_or_404(Recipe.objects.select_related("created_by", "modified_by", "original"), pk=pk)
    # categories is many-to-many; "via" names only the categories the user flagged 
    lines_qs = (recipe.recipeingredient_set.select_related('ingredient', 'unit')
                .prefetch_related('ingredient__categories'))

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
        for flag in line.ingredient_flags:
            flag.via = (", ".join(c.name for c in line.ingredient.categories.all()
                                  if (c.pk, flag.flag_type) in flagged_categories)
                        if flag.source == IngredientFlag.Source.CATEGORY else "")

    flagged = [line for line in lines if line.ingredient_flags]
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
    })


# separate page for the original API copy
def recipe_original(request, pk):
    original = get_object_or_404(RecipeOriginal, pk=pk)
    recipe_data, lines, _ = to_form_initial(original.data)
    return render(request, 'foods/recipe_original.html', {
        'original': original,
        'recipe_data': recipe_data,
        'lines': lines,
        'recipes': original.recipes.all(),
    })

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
            original = get_original(api_id)       # stored by import_initial() -> get_recipe() above
            if original.recipes.filter(type=Recipe.Type.ORIGINAL).exists():
                messages.info(request, f'"{original.name}" is already in the recipe list.')
            else:
                write_original_recipe(original, user=request.user)
                messages.success(request, f'Added original "{original.name}".')
                return redirect("foods:recipe_list")
        else:
            source = source_info(api_id) if api_id else None   # None -> model default: manual
            # pass the stored RecipeOriginal
            original = get_original(api_id) if api_id else None
            recipe = form.save_with_lines(lines, user=request.user, source=source, original=original)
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
        "unit_data": _unit_data(),
    })


@login_required
def recipe_edit(request, pk):
    recipe = get_object_or_404(Recipe, pk=pk)

    if not recipe.can_edit(request.user):
        messages.error(request, "You can only edit recipes you added.")
        return redirect("foods:recipe_detail", pk=pk)
    
    initial = [
        {
            "name": line.ingredient.name,
            "quantity": line.display_quantity,
            "unit": line.unit_id,
            "optional": line.optional,
        }
        for line in recipe.recipeingredient_set.select_related("ingredient")
    ]
    lines = IngredientLineFormSet(request.POST or None, prefix="lines", initial=initial)
    form = RecipeForm(request.POST or None, instance=recipe, import_lines=lines)

    if request.method == "POST" and all([form.is_valid(), lines.is_valid()]):
        if form.is_unchanged:
            messages.info(request, "No changes made.")
            return redirect("foods:recipe_detail", pk=recipe.pk)
        recipe = form.save_with_lines(lines, user=request.user, track_changes=True)
        messages.success(request, f'Updated recipe "{recipe.name}".')
        return redirect("foods:recipe_detail", pk=recipe.pk)
    
    return render(request, "foods/recipe_form.html", {
        "form": form,
        "lines": lines,
        "all_ingredients": Ingredient.objects.order_by("name"),
        "recipe": recipe,
        "unit_data": _unit_data(),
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
    return redirect('foods:recipe_list')


@login_required
def original_refresh(request, pk):
    original = get_object_or_404(RecipeOriginal, pk=pk)
    try:
        updated = refresh_original(original)
    except RecipeAPIError as e:
        messages.error(request, str(e))
    else:
        if updated:
            messages.success(request, f'Updated "{original.name}" from {original.source_name}.')
        else:
            messages.info(request, "Already up to date.")
    return redirect("foods:recipe_original", pk=pk)
