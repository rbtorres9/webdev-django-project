from django.contrib import messages
from django.shortcuts import render, get_object_or_404, redirect
from django.views.decorators.http import require_POST 
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db.models import ProtectedError, Prefetch
from django.http import JsonResponse

from .forms import IngredientForm, RecipeForm, IngredientLineFormSet
from .models import Ingredient, Recipe, IngredientFlag

from .recipe_apis.recipeapi_io.api_views import import_initial
from .recipe_apis.recipeapi_io.recipe_api import RecipeAPIError, source_info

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


    ingredients = Ingredient.objects.all()
    if request.user.is_authenticated:
        ingredients = ingredients.prefetch_related(Prefetch(
            'flags',
            queryset=IngredientFlag.objects.filter(user=request.user),
            to_attr='my_flags',
        ))
    for ingredient in ingredients:
        # only this user's flags; logged-out users get none
        ingredient.active_flags = {flag.flag_type for flag in getattr(ingredient, 'my_flags', [])}
    return render(request, 'foods/ingredient_list.html', {
        'ingredients': ingredients,
        'form': form,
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
        return redirect('foods:ingredient_list')

    messages.success(request, f'Deleted ingredient "{name}".')
    return redirect('foods:ingredient_list')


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

# --- RECIPE ---

def recipe_list(request):
    recipes = Recipe.objects.all()
    for recipe in recipes:
        recipe.user_can_edit = recipe.can_edit(request.user)
    return render(request, 'foods/recipe_list.html', {
        'recipes': recipes,
    })


def recipe_detail(request, pk):
    recipe = get_object_or_404(Recipe.objects.select_related("created_by", "modified_by"), pk=pk)
    lines_qs = recipe.recipeingredient_set.select_related('ingredient')
    if request.user.is_authenticated:
        lines_qs = lines_qs.prefetch_related(Prefetch(
            'ingredient__flags',
            queryset=IngredientFlag.objects.filter(user=request.user),
            to_attr='my_flags',
        ))
    lines = list(lines_qs)
    # only this user's flags; logged-out users get none
    for line in lines:
        line.ingredient_flags = getattr(line.ingredient, 'my_flags', [])

    flagged = [line for line in lines if line.ingredient_flags]
    return render(request, 'foods/recipe_detail.html', {
        'recipe': recipe,
        'lines': lines,
        'flagged': flagged,
        'can_edit': recipe.can_edit(request.user),
        'show_original': bool(recipe.original_data and recipe.modified_by_id), # only show original once something changed
    })


# separate page for the original API copy
def recipe_original(request, pk):
    recipe = get_object_or_404(Recipe, pk=pk, original_data__isnull=False)
    return render(request, 'foods/recipe_original.html', {
        'recipe': recipe,
        'original': recipe.original_data,
    })

# recipe_form.html
@login_required
def recipe_create(request):
    try:
        recipe_initial, line_initial = import_initial(request)
    except RecipeAPIError as e:
        messages.error(request, str(e))
        return redirect("foods:recipe_import")
    form = RecipeForm(request.POST or None, initial=recipe_initial)
    lines = IngredientLineFormSet(request.POST or None, prefix="lines", initial=line_initial)

    if request.method == "POST" and all([form.is_valid(), lines.is_valid()]):
        api_id = request.GET.get("import")
        source = source_info(api_id) if api_id else None   # None → model default: manual
        recipe = form.save_with_lines(lines, user=request.user, source=source, keep_original=bool(api_id))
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
    })


@login_required
def recipe_edit(request, pk):
    recipe = get_object_or_404(Recipe, pk=pk)
    if not recipe.can_edit(request.user):
        messages.error(request, "You can only edit recipes you added.")
        return redirect("foods:recipe_detail", pk=pk)

    form = RecipeForm(request.POST or None, instance=recipe)
    initial = [
        {
            "name": line.ingredient.name,
            "quantity": line.display_quantity,
            "unit": line.unit,
        }
        for line in recipe.recipeingredient_set.select_related("ingredient")
    ]
    lines = IngredientLineFormSet(request.POST or None, prefix="lines", initial=initial)
    if request.method == "POST" and all([form.is_valid(), lines.is_valid()]):
        recipe = form.save_with_lines(lines, user=request.user, track_changes=True)
        messages.success(request, f'Updated recipe "{recipe.name}".')
        return redirect("foods:recipe_detail", pk=recipe.pk)
    return render(request, "foods/recipe_form.html", {
        "form": form,
        "lines": lines,
        "all_ingredients": Ingredient.objects.order_by("name"),
        "recipe": recipe,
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

