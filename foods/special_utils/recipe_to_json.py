
import json
import re

from django.db import transaction
 
from ..forms import RecipeForm, IngredientLineFormSet
from ..models import Recipe
from ..recipe_apis.recipeapi_io.recipe_api import to_form_initial
 
MAX_BYTES = 2 * 1024 * 1024  # 2 MB
STEP_NUMBER = re.compile(r"^\s*\d+[.)]\s*")
 
 
class RecipeFileError(Exception):
    """A problem with an uploaded recipe file, with a message safe to show the user."""
 
 
# ---------- import ----------

def _file_source(item, filename):
    """Keep an API origin carried in an exported file; otherwise the file itself is the source."""
    src = item.get("source")
    if isinstance(src, dict) and src.get("type") == Recipe.Source.API and src.get("name"):
        return {
            "source": Recipe.Source.API,
            "source_name": str(src["name"])[:100],
            "source_ref": str(src.get("ref") or "")[:50],
        }
    return {"source": Recipe.Source.FILE, "source_name": filename[:100], "source_ref": ""}



def parse_recipe_file(upload):
    """Read an uploaded JSON file into a list of entries that can be stored in the session."""
    if upload.size > MAX_BYTES:
        raise RecipeFileError("That file is too large (max 2 MB).")
 
    raw = upload.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw.decode("utf-16")
        except UnicodeDecodeError:
            raise RecipeFileError("Couldn't read that file. Save it as UTF-8 JSON.")
 
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as e:
        raise RecipeFileError(f"That isn't valid JSON (line {e.lineno}, column {e.colno}).")
 
    if isinstance(payload, dict) and "data" in payload:
        payload = payload["data"]
    items = payload if isinstance(payload, list) else [payload]
 
    entries, skipped = [], 0
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            skipped += 1
            continue
        try:
            recipe, lines, warnings = to_form_initial(item)
        except (AttributeError, TypeError):
            skipped += 1
            continue
        entries.append({
            "recipe": recipe, "lines": lines, "warnings": warnings,
            "source": _file_source(item, upload.name),
            "original_name": recipe["name"],
        }) 
    if not entries:
        raise RecipeFileError("No recipes found in that file.")
    return entries, skipped
 
 
 
def _formset_data(lines, prefix="lines"):
    data = {f"{prefix}-TOTAL_FORMS": str(len(lines)), f"{prefix}-INITIAL_FORMS": "0"}
    for i, line in enumerate(lines):
        for field, value in line.items():
            data[f"{prefix}-{i}-{field}"] = value
    return data
 
 
def _error_list(form, lines, line_data):
    errors = []
    for field, messages in form.errors.items():
        label = "" if field == "__all__" else f"{field}: "
        errors += [f"{label}{m}" for m in messages]
    for line, line_errors in zip(line_data, lines.errors):
        for field, messages in line_errors.items():
            errors += [f'{line["name"] or "ingredient"} {field}: {m}' for m in messages]
    errors += list(lines.non_form_errors())
    return errors
 
 
def prepare_entries(entries):
    """Validate each entry with the real forms; mark the ones whose name already exists."""
    previews = []
    for index, entry in enumerate(entries):
        recipe = dict(entry["recipe"])
        name = recipe["name"].strip()
        existing = Recipe.objects.filter(name__iexact=name).first() if name else None
        existing_name = existing.name if existing else ""

        form = RecipeForm(data=recipe, instance=existing)
        lines = IngredientLineFormSet(data=_formset_data(entry["lines"]), prefix="lines")
        form_ok = form.is_valid()
        lines_ok = lines.is_valid()
        valid = form_ok and lines_ok

        previews.append({
            "index": index,
            "name": recipe["name"],
            "existing_name": existing_name,
            "existing": existing,
            "picked": entry.get("picked", valid),
            "servings": recipe["servings"],
            "ingredient_names": [line["name"] for line in entry["lines"]],
            "warnings": entry["warnings"],
            "errors": [] if valid else _error_list(form, lines, entry["lines"]),
            "valid": valid,
            "form": form,
            "lines": lines,
        })
    return previews


def save_entries(entries, user, overwrite=False):
    """Save the picked entries. Returns (saved_names, problems); nothing is saved if there are problems."""
    picked = [p for p in prepare_entries(entries) if p["picked"]]
    problems = []

    seen = set()
    for p in picked:
        key = p["name"].strip().lower()
        if key in seen:
            problems.append(f'"{p["name"]}" is in this import more than once. Rename one of them.')
        seen.add(key)
        for error in p["errors"]:
            problems.append(f'{p["name"] or "(no name)"}: {error}')

    locked = [p["existing_name"] for p in picked if p["existing"] and not p["existing"].can_edit(user)]
    if locked:
        problems.append(
            f"Added by another user, so they can't be overwritten: {', '.join(locked)}. Rename them to import as new."
        )
    conflicts = [p["existing_name"] for p in picked if p["existing"] and p["existing"].can_edit(user)]
    if conflicts and not overwrite:
        problems.append(
            f"Already in your recipes: {', '.join(conflicts)}. Rename them, or confirm the overwrite."
        )

    if problems:
        return [], problems

    saved = []
    with transaction.atomic():
        for p in picked:
            entry = entries[p["index"]]
            # --- CHANGE: `renamed` check and `modified=` removed ---
            recipe = p["form"].save_with_lines(
                p["lines"],
                user=user,
                source=entry.get("source"),
            )
            # --- END CHANGE ---
            saved.append(recipe.name)
    return saved, []
 
 
# ---------- export ----------
 
def _steps(text):
    return [STEP_NUMBER.sub("", line).strip() for line in text.splitlines() if line.strip()]
 
 
def _number(value):
    value = value.normalize()
    return int(value) if value == value.to_integral_value() else float(value)
 
 
def recipes_to_json(recipes):
    data = []
    for recipe in recipes:
        data.append({
            "name": recipe.name,
            "description": recipe.description,
            "servings": recipe.servings,
            "source": {"type": recipe.source, "name": recipe.source_name, "ref": recipe.source_ref},
            "instructions": _steps(recipe.instructions),
            "ingredients": [
                {
                    "name": line.ingredient.name,
                    "quantity": _number(line.quantity),
                    "unit": line.unit,
                }
                for line in recipe.recipeingredient_set.all()
            ],
        })
    return json.dumps({"data": data}, indent=2, ensure_ascii=False)