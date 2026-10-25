from django.contrib import messages
from django.shortcuts import render, get_object_or_404, redirect
from django.views.decorators.http import require_POST 
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db.models import ProtectedError
from django.http import JsonResponse

from .forms import IngredientForm, RecipeForm, IngredientLineFormSet
from .models import Ingredient, Recipe, IngredientFlag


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

    q = request.GET.get('q', '').strip()
    ingredients = Ingredient.objects.filter(name__icontains=q) if q else Ingredient.objects.all()
    ingredients = ingredients.prefetch_related('flags')
    for ingredient in ingredients:
        # only activate flags when user is logged in
        ingredient.active_flags = (
            {flag.kind for flag in ingredient.flags.all()}
            if request.user.is_authenticated else set()
        )
    return render(request, 'foods/ingredient_list.html', {
        'ingredients': ingredients,
        'q': q,
        'form': form,
        'flag_kinds': IngredientFlag.Kind.choices,
    })

@require_POST
@login_required
def ingredient_delete(request, pk):
    ingredient = get_object_or_404(Ingredient, pk=pk)
    name = ingredient.name
    ingredient.delete()
    messages.success(request, f'Deleted ingredient "{name}".')
    return redirect('foods:ingredient_list')


@require_POST
def ingredient_flag_toggle(request, pk):

    # require login
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Login required.'}, status=401)

    ingredient = get_object_or_404(Ingredient, pk=pk)
    kind = request.POST.get('kind')
    if kind not in IngredientFlag.Kind.values:
        return JsonResponse({'error': 'Unknown flag type.'}, status=400)

    active = request.POST.get('active') == '1'
    if active:
        IngredientFlag.objects.get_or_create(ingredient=ingredient, kind=kind)
    else:
        IngredientFlag.objects.filter(ingredient=ingredient, kind=kind).delete()

    return JsonResponse({'ingredient': ingredient.pk, 'kind': kind, 'active': active})

def recipe_list(request):
    return render(request, 'foods/recipe_list.html',
                  {'recipes': Recipe.objects.all()})


def recipe_detail(request, pk):
    recipe = get_object_or_404(Recipe, pk=pk)
    lines = list(
        recipe.recipeingredient_set
        .select_related('ingredient')
        .prefetch_related('ingredient__flags')
    )
    # only activate ingredient flags when user is logged in
    show_flags = request.user.is_authenticated
    for line in lines:
        line.ingredient_flags = list(line.ingredient.flags.all()) if show_flags else []
    flagged = [line for line in lines if line.ingredient_flags]
    return render(request, 'foods/recipe_detail.html', {
        'recipe': recipe,
        'lines': lines,
        'flagged': flagged,
    })

# recipe_form.html
@login_required
def recipe_create(request):
    form = RecipeForm(request.POST or None)
    lines = IngredientLineFormSet(request.POST or None, prefix="lines")
    if request.method == "POST" and all([form.is_valid(), lines.is_valid()]):
        recipe = form.save_with_lines(lines)
        messages.success(request, f'Added recipe "{recipe.name}".')
        return redirect("foods:recipe_list")
    return render(request, "foods/recipe_form.html", {
        "form": form,
        "lines": lines,
        "all_ingredients": Ingredient.objects.order_by("name"),
    })


@login_required
def recipe_edit(request, pk):
    recipe = get_object_or_404(Recipe, pk=pk)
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
        recipe = form.save_with_lines(lines)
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
    name = recipe.name
    recipe.delete()
    messages.success(request, f'Deleted recipe "{name}".')
    return redirect('foods:recipe_list')

