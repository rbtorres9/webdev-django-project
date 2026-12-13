import json
import re
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction

from django.http import HttpResponse
from django.utils import timezone


# ======================== JSON utils ========================

# --- JSON input (cleans pasted/imported recipe text) ---

KEY_PREFIX = re.compile(r'^"\w+"\s*:\s*')


def strip_json_wrapping(text):
    """Remove a leading "key": and a trailing comma from a pasted JSON line."""
    raw = text.strip().rstrip(",").strip()
    return KEY_PREFIX.sub("", raw)


def unwrap_json_string(text):
    """If text is a pasted JSON string value, return the plain string; otherwise return it unchanged."""
    raw = strip_json_wrapping(text)
    if not (len(raw) >= 2 and raw.startswith('"') and raw.endswith('"')):
        return text
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return text
    if not isinstance(value, str):
        return text
    return " ".join(value.split())


def format_instruction_list(text):
    """If text is a pasted JSON list of steps, return numbered lines; otherwise return it unchanged."""
    raw = strip_json_wrapping(text)
    if not raw.startswith("["):
        return text
    try:
        steps = json.loads(raw)
    except json.JSONDecodeError:
        return text
    if not isinstance(steps, list) or not all(isinstance(s, str) for s in steps):
        return text
    steps = [" ".join(s.split()) for s in steps if s.strip()]
    return "\n".join(f"{i}. {step}" for i, step in enumerate(steps, start=1))


# --- recipe JSON export ---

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


def recipe_export(request):
    from .models import Recipe  # imported here: models.py imports this module

    recipes = (
        Recipe.objects
        .select_related("original")
        .prefetch_related("recipeingredient_set__ingredient__categories")
    )
    response = HttpResponse(recipes_to_json(recipes), content_type="application/json; charset=utf-8")
    filename = f"recipes-{timezone.localdate():%Y-%m-%d}.json"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


# ======================== Quantity utils ========================

# --- fractions for ingredient quantities ---

# typed fraction characters -> plain text
FRACTION_CHARS = {"½": "1/2", "⅓": "1/3", "⅔": "2/3", "¼": "1/4", "¾": "3/4",
                  "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8"}


def parse_quantity(text):
    """'1 1/2', '1½', '1/2', '1.5' -> Decimal('1.500'). Raises ValueError if it isn't a positive amount."""
    s = str(text if text is not None else "")
    if "-" in s:
        raise ValueError
    for char, plain in FRACTION_CHARS.items():
        s = s.replace(char, f" {plain}")
    parts = s.split()
    if not 1 <= len(parts) <= 2 or (len(parts) == 2 and not parts[0].isdigit()):
        raise ValueError
    try:
        total = sum(Fraction(p) for p in parts)
    except ZeroDivisionError:
        raise ValueError
    amount = (Decimal(total.numerator) / Decimal(total.denominator)).quantize(
        Decimal("0.001"), rounding=ROUND_HALF_UP)
    if amount <= 0:
        raise ValueError
    return amount


def format_fraction(value):
    """Decimal('1.500') -> '1 1/2', Decimal('0.333') -> '1/3'; other amounts as plain decimals."""
    amount = Fraction(value)
    whole = int(amount)
    rest = amount - whole
    for d in (2, 3, 4, 8):
        n = round(rest * d)
        if n == 0 and not whole:
            continue                                   # e.g. 0.004: don't show "0"
        if abs(rest - Fraction(n, d)) <= Fraction(1, 200):
            if n == 0:
                return str(whole)
            if n == d:
                return str(whole + 1)                  # 0.999 -> "1"
            return f"{whole} {n}/{d}" if whole else f"{n}/{d}"
    return format(Decimal(value).normalize(), "f")


# ======================== Name utils ========================

# plural -> singular ("tacos" -> "taco", "sandwiches" -> "sandwich", "bones" -> "bone");
# words ending in -ss or -us aren't plurals ("swiss", "angus", "asparagus")
def singular(word):
    if word.endswith(("ches", "shes", "xes", "sses")):
        return word[:-2]
    if word.endswith("s") and not word.endswith(("ss", "us")) and len(word) > 3:
        return word[:-1]
    return word


# "Beef Bones" -> ["beef", "bone"]; hyphenated words stay whole ("sugar-free" is not "sugar")
def name_words(name):
    return [singular(w) for w in re.findall(r"[a-z]+(?:-[a-z]+)*", name.lower())]


# the prep and variety words themselves are NameWord rows (foods/models/classifications.py);
# both helpers take the set of words to check against, from NameWord.by_kind()

# "soft-boiled" is a prep word because every part is; "sugar-free" always is
def is_prep_word(word, prep_words):
    return word.endswith("-free") or all(part in prep_words for part in word.split("-"))


# "free-range" is listed whole
def is_variety_word(word, variety_words):
    return word in variety_words or all(part in variety_words for part in word.split("-"))

