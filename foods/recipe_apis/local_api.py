from django.utils import timezone
from django.db import transaction

from .api_models import RecipeImported
from .recipeapi_io import recipe_api as remote
from .recipeapi_io.recipe_api import RecipeAPIError, SOURCE_NAME, to_form_initial, source_info

from ..forms import build_snapshot
from ..models import Recipe, Ingredient, RecipeIngredient, Unit, IngredientCategory


def _ref(api_id):
    try:
        return str(int(api_id))
    except (TypeError, ValueError):
        raise RecipeAPIError("That isn't a valid recipe id.")


def get_original(api_id):
    return RecipeImported.objects.filter(source_name=SOURCE_NAME, source_ref=_ref(api_id)).first()


def save_original(data, api_id):
    original, _ = RecipeImported.objects.get_or_create(
        source_name=SOURCE_NAME,
        source_ref=_ref(api_id),
        defaults={"name": " ".join((data.get("name") or "").split()), "data": data},
    )
    return original


def get_recipe(api_id):
    """Local first: database → (miss) recipeapi.io, then store it locally."""
    original = get_original(api_id)
    if original:
        return original.data
    data = remote.get_recipe(api_id)
    save_original(data, api_id)
    return data


def _uses_any(data, ingredients):
    if not ingredients:
        return True
    names = [(i.get("name") or "").lower() for i in data.get("ingredients", [])]
    return any(word in name for word in ingredients for name in names)


def search_recipes(query, page=1, ingredients=()):
    """Local matches first (page 1 only), then recipeapi.io results, each marked local or not."""
    local = []
    if page == 1:
        originals = RecipeImported.objects.filter(source_name=SOURCE_NAME)
        if query:
            originals = originals.filter(name__icontains=query)
        local = [o.data for o in originals if _uses_any(o.data, ingredients)]

    try:
        payload = remote.search_recipes(query, page, ingredients)
    except RecipeAPIError as e:
        results, meta, error = local, {}, str(e)
    else:
        local_ids = {str(r.get("id")) for r in local}
        remote_results = [r for r in payload.get("data", []) if str(r.get("id")) not in local_ids]
        results, meta, error = local + remote_results, payload.get("meta", {}), None

    saved_refs = set(RecipeImported.objects.filter(
        source_name=SOURCE_NAME,
        source_ref__in=[str(r.get("id")) for r in results],
    ).values_list("source_ref", flat=True))
    for r in results:
        r["local"] = str(r.get("id")) in saved_refs

    return {"data": results, "meta": meta, "error": error}


# create/update the "original" Recipe that mirrors a RecipeImported
def write_original_recipe(original, user=None):
    recipe_initial, line_initial, _ = to_form_initial(original.data)
    with transaction.atomic():
        recipe = original.recipes.filter(type=Recipe.Type.ORIGINAL).first()
        if recipe is None:
            recipe = Recipe(type=Recipe.Type.ORIGINAL, original=original, created_by=user,
                            **source_info(original.source_ref))
        for field in ("name", "description", "instructions", "servings", "meal_type"):
            setattr(recipe, field, recipe_initial[field])
        recipe.save()

        recipe.recipeingredient_set.all().delete()
        for line in line_initial:
            if not line["quantity"]:
                continue                          # API gave no amount; can't be stored
            if line.get("new_unit"):
                Unit.objects.get_or_create(
                    code=line["unit"],
                    defaults={"label": line["new_unit"], "dim": Unit.COUNT, "created_by": user},
                )
            ingredient = (
                Ingredient.objects.filter(name__iexact=line["name"]).first()
                or Ingredient.objects.create(name=line["name"])
            )
            if line.get("category"):
                IngredientCategory.from_label(line["category"]).ingredients.add(ingredient)

            RecipeIngredient.objects.create(
                recipe=recipe, ingredient=ingredient, quantity=line["quantity"],
                unit_id=line["unit"], optional=line["optional"],
            )
    return recipe


def _content(data):
    recipe_initial, line_initial, _ = to_form_initial(data)
    return build_snapshot(recipe_initial, line_initial)


# Fetch the API copy again; update the stored one if the recipe content changed
# Returns True if it was updated. Raises RecipeAPIError if the API can't be reached
def refresh_original(original):
    data = remote.get_recipe(original.source_ref, fresh=True)
    if _content(data) == _content(original.data):
        return False
    original.data = data
    original.name = " ".join((data.get("name") or "").split())
    original.fetched_at = timezone.now()
    original.save(update_fields=["data", "name", "fetched_at"])

    # keep the "original" Recipe in sync (custom ones are never touched)
    if original.recipes.filter(type=Recipe.Type.ORIGINAL).exists():
        write_original_recipe(original)

    return True
