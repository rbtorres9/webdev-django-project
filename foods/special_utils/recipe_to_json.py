import json
import re

STEP_NUMBER = re.compile(r"^\s*\d+[.)]\s*")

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
            "type": recipe.type,
            "description": recipe.description,
            "servings": recipe.servings,
            "meal_type": recipe.meal_type,
            "source": {
                "type": recipe.source,
                "name": recipe.source_name,
                "ref": recipe.original.source_ref if recipe.original_id else "",
            },
            "instructions": _steps(recipe.instructions),
            "ingredients": [
                {
                    "name": line.ingredient.name,
                    "texture": line.texture,
                    "categories": [c.name for c in line.ingredient.categories.all()],
                    "quantity": _number(line.quantity),
                    "unit": line.unit_id,
                    "optional": line.optional,
                }
                for line in recipe.recipeingredient_set.all()
            ],
        })
    return json.dumps({"data": data}, indent=2, ensure_ascii=False)