from django.contrib import messages
from django.shortcuts import render, get_object_or_404, redirect
from django.views.decorators.http import require_POST

from .forms import IngredientForm, RecipeForm
from .models import Ingredient, Recipe


def ingredient_list(request):
    if request.method == 'POST':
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
    return render(request, 'foods/ingredient_list.html',
                  {'ingredients': ingredients, 'q': q, 'form': form})


@require_POST
def ingredient_delete(request, pk):
    ingredient = get_object_or_404(Ingredient, pk=pk)
    name = ingredient.name
    ingredient.delete()
    messages.success(request, f'Deleted ingredient "{name}".')
    return redirect('foods:ingredient_list')


def recipe_list(request):
    return render(request, 'foods/recipe_list.html',
                  {'recipes': Recipe.objects.all()})


def recipe_detail(request, pk):
    recipe = get_object_or_404(Recipe, pk=pk)
    return render(request, 'foods/recipe_detail.html', {'recipe': recipe})


def recipe_create(request):
    if request.method == 'POST':
        form = RecipeForm(request.POST)
        if form.is_valid():
            recipe = form.save()
            messages.success(request, f'Added recipe "{recipe.name}".')
            return redirect('foods:recipe_detail', pk=recipe.pk)
    else:
        form = RecipeForm()
    return render(request, 'foods/recipe_form.html', {'form': form})


@require_POST
def recipe_delete(request, pk):
    recipe = get_object_or_404(Recipe, pk=pk)
    name = recipe.name
    recipe.delete()
    messages.success(request, f'Deleted recipe "{name}".')
    return redirect('foods:recipe_list')