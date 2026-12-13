# stored API originals (RecipeImported) shown inside the foods pages
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import render, get_object_or_404, redirect

from api.models import RecipeImported
from api.recipe_api import RecipeAPIError, to_form_initial
from api.local_api import refresh_original, write_original_recipe

from ..models import Recipe
from ._helpers import PAGE_SIZES, _page_size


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
