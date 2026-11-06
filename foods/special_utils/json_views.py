from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import render, redirect
from django.utils import timezone

from ..models import Recipe
from .recipe_to_json import (
    RecipeFileError,
    parse_recipe_file,
    prepare_entries,
    save_entries,
    recipes_to_json,
)


JSON_IMPORT_KEY = "json_import"


def _import_page(request, entries):
    return render(request, "foods/extra/recipe_import_file.html", {
        "previews": prepare_entries(entries) if entries else [],
        "existing_names": {name.lower(): name for name in Recipe.objects.values_list("name", flat=True)},
    })


@login_required
def recipe_import_file(request):
    if request.method != "POST":
        # Opening the page (link, nav bar, typed URL) always starts with a fresh upload form.
        request.session.pop(JSON_IMPORT_KEY, None)
        return _import_page(request, [])

    action = request.POST.get("action")

    if action == "upload":
        upload = request.FILES.get("file")
        if not upload:
            messages.error(request, "Choose a JSON file first.")
            return _import_page(request, [])
        try:
            entries, skipped = parse_recipe_file(upload)
        except RecipeFileError as e:
            messages.error(request, str(e))
            return _import_page(request, [])
        request.session[JSON_IMPORT_KEY] = entries
        if skipped:
            messages.warning(request, f"Skipped {skipped} item(s) that weren't recipes.")
        return _import_page(request, entries)

    if action == "save":
        entries = request.session.get(JSON_IMPORT_KEY)
        if not entries:
            messages.error(request, "That preview has expired. Upload the file again.")
            return redirect("foods:recipe_import_file")

        picked = set(request.POST.getlist("pick"))
        for i, entry in enumerate(entries):
            entry["recipe"]["name"] = request.POST.get(f"name-{i}", entry["recipe"]["name"])
            entry["picked"] = str(i) in picked
        request.session[JSON_IMPORT_KEY] = entries

        if not picked:
            messages.info(request, "No recipes were selected.")
            return _import_page(request, entries)

        saved, problems = save_entries(entries, request.user, overwrite=request.POST.get("overwrite") == "1")
        if problems:
            for problem in problems:
                messages.error(request, problem)
            return _import_page(request, entries)

        request.session.pop(JSON_IMPORT_KEY, None)
        messages.success(request, f"Imported {len(saved)} recipe(s): {', '.join(saved)}.")
        return redirect("foods:recipe_list")

    # "cancel", or anything unexpected: start over.
    return redirect("foods:recipe_import_file")

def recipe_export(request):
    recipes = Recipe.objects.prefetch_related("recipeingredient_set__ingredient")
    response = HttpResponse(recipes_to_json(recipes), content_type="application/json; charset=utf-8")
    filename = f"recipes-{timezone.localdate():%Y-%m-%d}.json"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response