from django.utils import timezone


from .api_models import RecipeOriginal
from .recipeapi_io import recipe_api as remote
from .recipeapi_io.recipe_api import RecipeAPIError, SOURCE_NAME, to_form_initial

from ..forms import build_snapshot


def _ref(api_id):
    try:
        return str(int(api_id))
    except (TypeError, ValueError):
        raise RecipeAPIError("That isn't a valid recipe id.")


def get_original(api_id):
    """The stored RecipeOriginal for this API id, or None."""
    return RecipeOriginal.objects.filter(source_name=SOURCE_NAME, source_ref=_ref(api_id)).first()


def save_original(data, api_id):
    original, _ = RecipeOriginal.objects.get_or_create(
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


def search_recipes(query, page=1):
    """Local matches first (page 1 only), then recipeapi.io results, each marked local or not."""
    local = []
    if page == 1:
        local = [o.data for o in RecipeOriginal.objects.filter(source_name=SOURCE_NAME, name__icontains=query)]

    try:
        payload = remote.search_recipes(query, page)
    except RecipeAPIError as e:
        results, meta, error = local, {}, str(e)
    else:
        local_ids = {str(r.get("id")) for r in local}
        remote_results = [r for r in payload.get("data", []) if str(r.get("id")) not in local_ids]
        results, meta, error = local + remote_results, payload.get("meta", {}), None

    saved_refs = set(RecipeOriginal.objects.filter(
        source_name=SOURCE_NAME,
        source_ref__in=[str(r.get("id")) for r in results],
    ).values_list("source_ref", flat=True))
    for r in results:
        r["local"] = str(r.get("id")) in saved_refs

    return {"data": results, "meta": meta, "error": error}


def _content(data):
    recipe_initial, line_initial, _ = to_form_initial(data)
    return build_snapshot(recipe_initial, line_initial)


def refresh_original(original):
    """Fetch the API copy again; update the stored one if the recipe content changed.
    Returns True if it was updated. Raises RecipeAPIError if the API can't be reached."""
    data = remote.get_recipe(original.source_ref, fresh=True)
    if _content(data) == _content(original.data):
        return False
    original.data = data
    original.name = " ".join((data.get("name") or "").split())
    original.fetched_at = timezone.now()
    original.save(update_fields=["data", "name", "fetched_at"])
    return True
