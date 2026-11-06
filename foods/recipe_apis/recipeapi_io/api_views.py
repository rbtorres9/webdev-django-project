from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from ...models import Recipe
from .recipe_api import RecipeAPIError, search_recipes, get_recipe, to_form_initial


@login_required
def recipe_import(request):
    q = request.GET.get("q", "").strip()
    try:
        page = max(int(request.GET.get("page", 1)), 1)
    except ValueError:
        page = 1

    results, meta = [], {}
    if q:
        try:
            payload = search_recipes(q, page)
        except RecipeAPIError as e:
            messages.error(request, str(e))
        else:
            results = payload.get("data", [])
            meta = payload.get("meta", {})

    saved = {name.lower() for name in Recipe.objects.values_list("name", flat=True)}
    for r in results:
        r["already_saved"] = (r.get("name") or "").strip().lower() in saved

    return render(request, "foods/recipe_import.html", {
        "q": q,
        "results": results,
        "meta": meta,
    })


def import_initial(request):
    """For GET /recipes/new/?import=<id>: return (recipe_initial, line_initial) for the Add form.

    Returns (None, None) when there's nothing to import. Raises RecipeAPIError if the API call fails.
    """
    api_id = request.GET.get("import")
    if not api_id:
        return None, None

    data = get_recipe(api_id)   # cached for a week, so the POST costs no extra API call
    recipe_initial, line_initial, warnings = to_form_initial(data)
    if request.method == "GET":
        for warning in warnings:
            messages.warning(request, warning)
        messages.info(request, f'Imported "{recipe_initial["name"]}". Review it, then press Save.')
    return recipe_initial, line_initial