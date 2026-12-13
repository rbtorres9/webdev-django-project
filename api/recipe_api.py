import json
import hashlib
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache
from django.utils.text import slugify

from foods.utils import format_instruction_list

from foods.models import Recipe, Unit

BASE_URL = "https://recipeapi.io/api/v1"
TIMEOUT = 10  # seconds
PER_PAGE = 10  # free plan max

SEARCH_TTL = 60 * 60 * 24        # keep search results 1 day
RECIPE_TTL = 60 * 60 * 24 * 7    # keep full recipes 1 week

SOURCE_NAME = "recipeapi.io"

class RecipeAPIError(Exception):
    """Any problem talking to the recipe API, with a message safe to show the user."""


def _get(path, params=None):
    key = getattr(settings, "RECIPE_API_KEY", "")
    if not key:
        raise RecipeAPIError("Recipe import isn't set up: RECIPE_API_KEY is missing.")

    url = BASE_URL + path
    if params:
        url += "?" + urlencode(params)
    req = Request(url, headers={
        "Authorization": f"Bearer {key}",
        "Accept": "application/json",
        "User-Agent": "webdev-django-project/1.0",
    })
    try:
        with urlopen(req, timeout=TIMEOUT) as resp:
            return json.load(resp)
    except HTTPError as e:
        raise RecipeAPIError(_error_message(e)) from e
    except (URLError, TimeoutError) as e:
        raise RecipeAPIError("Couldn't reach the recipe API. Try again later.") from e
    except json.JSONDecodeError as e:
        raise RecipeAPIError("The recipe API sent back something unreadable.") from e


def _error_message(err):
    try:
        return json.load(err)["error"]["message"]
    except Exception:
        return f"Recipe API error (HTTP {err.code})."

# Change: optional ingredients filter; search is optional too
def search_recipes(query, page=1, ingredients=()):
    key = _search_key(query, page, ingredients)
    payload = cache.get(key)
    if payload is None:
        params = {"page": page, "per_page": PER_PAGE}
        if query:
            params["search"] = query
        if ingredients:
            params["ingredients"] = ",".join(ingredients)
        payload = _get("/recipes", params)
        cache.set(key, payload, SEARCH_TTL)
        # search results already include full recipes, so store each one;
        # clicking Import on a result then costs no extra request
        for recipe in payload.get("data", []):
            if "id" in recipe and "ingredients" in recipe and "instructions" in recipe:
                cache.set(_recipe_key(recipe["id"]), recipe, RECIPE_TTL)
    return payload

# key helpers
def _search_key(query, page, ingredients=()):
    q = " ".join(query.lower().split())
    ing = ",".join(ingredients)
    digest = hashlib.sha1(f"{q}|{ing}|{page}|{PER_PAGE}".encode()).hexdigest()
    return f"recipeapiio:search:{digest}"



def _recipe_key(api_id):
    return f"recipeapiio:recipe:{api_id}"


def get_recipe(api_id, fresh=False):
    try:
        api_id = int(api_id)
    except (TypeError, ValueError):
        raise RecipeAPIError("That isn't a valid recipe id.")
    key = _recipe_key(api_id)
    # fresh=True skips the cached copy and fetches from the API
    recipe = None if fresh else cache.get(key)
    if recipe is None:
        recipe = _get(f"/recipes/{api_id}")["data"]
        cache.set(key, recipe, RECIPE_TTL)
    return recipe


# API units keep their own unit; unknown ones become new Count units
# api unit spelling -> (our unit code, multiply quantity by)
UNIT_MAP = {
    "g": ("g", 1), "gram": ("g", 1),
    "kg": ("kg", 1), "kilogram": ("kg", 1),
    "mg": ("g", Decimal("0.001")),
    "oz": ("oz", 1), "ounce": ("oz", 1),
    "lb": ("lb", 1), "pound": ("lb", 1),
    "ml": ("ml", 1), "milliliter": ("ml", 1), "millilitre": ("ml", 1),
    "cl": ("ml", 10), "dl": ("ml", 100),
    "l": ("l", 1), "liter": ("l", 1), "litre": ("l", 1),
    "fl oz": ("fl_oz", 1),
    "cup": ("cup", 1), "pint": ("pint", 1),
    "qt": ("qt", 1), "quart": ("qt", 1),
    "gal": ("gal", 1), "gallon": ("gal", 1),
    "tsp": ("tsp", 1), "teaspoon": ("tsp", 1),
    "tbsp": ("tbsp", 1), "tablespoon": ("tbsp", 1),
    "pinch": ("pinch", 1),
    "piece": ("piece", 1), "whole": ("whole", 1), "clove": ("clove", 1),
    "slice": ("slice", 1), "": ("piece", 1),
}

NEW_UNIT_NOTE = ('"{}" unrecognised by the system, but is automatically added in the entry below. '
                 'Unit type is set to "Count". Changing it will save the Recipe as "custom"')



def _normalize_unit(raw):
    unit = " ".join((raw or "").lower().split()).rstrip(".")
    if unit not in UNIT_MAP and unit.endswith("es") and unit[:-2] in UNIT_MAP:
        unit = unit[:-2]
    elif unit not in UNIT_MAP and unit.endswith("s") and unit[:-1] in UNIT_MAP:
        unit = unit[:-1]
    return unit


def _known_units():
    """Unit table lookup: lowercase code or label -> code."""
    known = {}
    for code, label in Unit.objects.values_list("code", "label"):
        known[code.lower()] = code
        known[label.lower()] = code
    return known


def resolve_unit(raw_unit, known):
    """Return (our_unit_code, factor, new_unit_label_or_None, warning_or_None)."""
    unit = _normalize_unit(raw_unit)
    if unit in UNIT_MAP:
        #  mapped code that isn't stored yet becomes a new Count unit
        code, factor = UNIT_MAP[unit]
        if code in known.values():
            return code, factor, None, None
        return code, factor, code, NEW_UNIT_NOTE.format(code)
    for candidate in (unit, unit[:-1], unit[:-2]):        # "packets" -> "packet"
        if candidate and candidate in known:
            return known[candidate], 1, None, None
    label = unit[:16]
    code = slugify(label).replace("-", "_")
    if code:
        return code, 1, label, NEW_UNIT_NOTE.format(label)
    # nothing usable to name a unit with (e.g. only symbols)
    return "piece", 1, None, f'unknown unit "{raw_unit}", set to piece. Please check it.'


def convert_unit(quantity, raw_unit, known):
    """Return (quantity_str, our_unit, warnings, new_unit_label_or_None)."""
    our_unit, factor, new_unit, warning = resolve_unit(raw_unit, known)
    warnings = [warning] if warning else []

    try:
        qty = Decimal(str(quantity))
    except (InvalidOperation, TypeError, ValueError):
        qty = None
    if qty is None or qty <= 0:
        warnings.append("no amount given. Please fill one in.")
        return "", our_unit, warnings, new_unit

    qty = (qty * Decimal(factor)).quantize(Decimal("0.001"))
    if qty <= 0:
        qty = Decimal("0.001")
    return format(qty.normalize(), "f"), our_unit, warnings, new_unit


def _instructions_text(raw):
    if isinstance(raw, list):
        return format_instruction_list(json.dumps(raw))
    return raw or ""


# meal type from the API ("Main " -> "main"; unknown -> blank) 
def _meal_type(value):
    value = str(value or "").strip().lower()
    return value if value in Recipe.MealType.values else ""


def to_form_initial(data):
    """Turn one API recipe into (recipe_initial, line_initial, warnings) for the Add form."""
    recipe_initial = {
        "name": " ".join((data.get("name") or "").split()),
        "description": data.get("description") or "",
        "instructions": _instructions_text(data.get("instructions")),
        "servings": data.get("servings") or 1,
        "meal_type": _meal_type(data.get("meal_type")),
    }

    lines, warnings = [], []
    known = _known_units()
    for item in data.get("ingredients") or []:
        name = " ".join((item.get("name") or "").split())
        if not name:
            continue


        quantity, unit, unit_warnings, new_unit = convert_unit(item.get("quantity"), item.get("unit"), known)
        warnings += [f"{name}: {w}" for w in unit_warnings]
        line = {"name": name, "quantity": quantity, "unit": unit, "optional": bool(item.get("optional")),
                "category": (item.get("category") or "").strip()}
        if new_unit:
            line["new_unit"] = new_unit      # label for a unit that isn't stored yet
        lines.append(line)


    return recipe_initial, lines, warnings

def source_info(api_id):
    return {"source": Recipe.Source.FROM_API, "source_name": SOURCE_NAME}
