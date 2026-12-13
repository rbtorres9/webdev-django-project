from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from foods.models import Recipe, Unit
from .local_api import search_recipes, get_recipe
from .recipe_api import RecipeAPIError, to_form_initial, SOURCE_NAME


@login_required
def recipe_import(request):
    q = request.GET.get("q", "").strip()
    # "tomato, Basil ," -> ['tomato', 'basil'] 
    ingredients = [w.strip().lower() for w in request.GET.get("ingredients", "").split(",") if w.strip()]
    try:
        page = max(int(request.GET.get("page", 1)), 1)
    except ValueError:
        page = 1

    results, meta = [], {}
    # name, ingredients, or both
    if q or ingredients:
        payload = search_recipes(q, page, ingredients)
        results, meta = payload["data"], payload["meta"]
        if payload["error"]:
            messages.error(request, payload["error"])

    listed = set(Recipe.objects.filter(
        type=Recipe.Type.ORIGINAL, original__source_name=SOURCE_NAME,
    ).values_list("original__source_ref", flat=True))
    for r in results:
        r["already_saved"] = str(r.get("id")) in listed

    return render(request, "foods/recipe_import.html", {
        "q": q,
        "ingredients": ", ".join(ingredients),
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
    # store unknown API units right away, as Count
    for line in line_initial:
        if line.get("new_unit"):
            Unit.objects.get_or_create(
                code=line["unit"],
                defaults={"label": line["new_unit"], "dim": Unit.COUNT, "created_by": request.user},
            )
            
    if request.method == "GET":
        for warning in warnings:
            messages.warning(request, warning)
        messages.info(request, f'Imported "{recipe_initial["name"]}". Review it, then press Save.')
    return recipe_initial, line_initial