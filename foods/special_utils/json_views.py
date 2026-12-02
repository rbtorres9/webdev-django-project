from django.http import HttpResponse
from django.utils import timezone

from ..models import Recipe
from .recipe_to_json import recipes_to_json


def recipe_export(request):
    recipes = (
        Recipe.objects
        .select_related("original")
        .prefetch_related("recipeingredient_set__ingredient__categories")
    )
    response = HttpResponse(recipes_to_json(recipes), content_type="application/json; charset=utf-8")
    filename = f"recipes-{timezone.localdate():%Y-%m-%d}.json"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response