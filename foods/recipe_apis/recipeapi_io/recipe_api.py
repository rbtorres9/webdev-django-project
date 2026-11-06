import json
import hashlib
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache

from ...utils import format_instruction_list

from ...models import Recipe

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


def search_recipes(query, page=1):
    key = _search_key(query, page)
    payload = cache.get(key)
    if payload is None:
        payload = _get("/recipes", {"search": query, "page": page, "per_page": PER_PAGE})
        cache.set(key, payload, SEARCH_TTL)
        # search results already include full recipes, so store each one;
        # clicking Import on a result then costs no extra request
        for recipe in payload.get("data", []):
            if "id" in recipe and "ingredients" in recipe and "instructions" in recipe:
                cache.set(_recipe_key(recipe["id"]), recipe, RECIPE_TTL)
    return payload

# key helpers
def _search_key(query, page):
    q = " ".join(query.lower().split())
    digest = hashlib.sha1(f"{q}|{page}|{PER_PAGE}".encode()).hexdigest()
    return f"recipeapiio:search:{digest}"


def _recipe_key(api_id):
    return f"recipeapiio:recipe:{api_id}"


def get_recipe(api_id):
    try:
        api_id = int(api_id)
    except (TypeError, ValueError):
        raise RecipeAPIError("That isn't a valid recipe id.")
    key = _recipe_key(api_id)
    recipe = cache.get(key)
    if recipe is None:
        recipe = _get(f"/recipes/{api_id}")["data"]
        cache.set(key, recipe, RECIPE_TTL)
    return recipe


# api unit -> (our unit, multiply quantity by)
UNIT_MAP = {
    "g": ("g", 1), "gram": ("g", 1),
    "kg": ("g", 1000), "kilogram": ("g", 1000),
    "mg": ("g", Decimal("0.001")),
    "oz": ("g", Decimal("28.35")), "ounce": ("g", Decimal("28.35")),
    "lb": ("g", Decimal("453.592")), "pound": ("g", Decimal("453.592")),
    "ml": ("ml", 1), "milliliter": ("ml", 1),
    "cl": ("ml", 10), "dl": ("ml", 100),
    "l": ("ml", 1000), "liter": ("ml", 1000), "litre": ("ml", 1000),
    "cup": ("ml", 240),
    "fl oz": ("ml", Decimal("29.574")),
    "tsp": ("tsp", 1), "teaspoon": ("tsp", 1),
    "tbsp": ("tbsp", 1), "tablespoon": ("tbsp", 1),
    "pinch": ("pinch", 1),
    "piece": ("piece", 1), "whole": ("piece", 1), "clove": ("piece", 1),
    "slice": ("piece", 1), "": ("piece", 1),
}


def _normalize_unit(raw):
    unit = (raw or "").strip().lower().rstrip(".")
    if unit not in UNIT_MAP and unit.endswith("es") and unit[:-2] in UNIT_MAP:
        unit = unit[:-2]
    elif unit not in UNIT_MAP and unit.endswith("s") and unit[:-1] in UNIT_MAP:
        unit = unit[:-1]
    return unit


def convert_unit(quantity, raw_unit):
    """Return (quantity_str, our_unit, warning_or_None)."""
    unit = _normalize_unit(raw_unit)
    warning = None
    if unit in UNIT_MAP:
        our_unit, factor = UNIT_MAP[unit]
    else:
        our_unit, factor = "piece", 1
        warning = f'unknown unit "{raw_unit}", set to piece. Please check it.'

    try:
        qty = Decimal(str(quantity))
    except (InvalidOperation, TypeError, ValueError):
        qty = None
    if qty is None or qty <= 0:
        return "", our_unit, "no amount given. Please fill one in."

    qty = (qty * Decimal(factor)).quantize(Decimal("0.001"))
    if qty <= 0:
        qty = Decimal("0.001")
    return format(qty.normalize(), "f"), our_unit, warning


def _instructions_text(raw):
    if isinstance(raw, list):
        return format_instruction_list(json.dumps(raw))
    return raw or ""


def to_form_initial(data):
    """Turn one API recipe into (recipe_initial, line_initial, warnings) for the Add form."""
    recipe_initial = {
        "name": " ".join((data.get("name") or "").split()),
        "description": data.get("description") or "",
        "instructions": _instructions_text(data.get("instructions")),
        "servings": data.get("servings") or 1,
    }

    lines, warnings, seen = [], [], set()
    for item in data.get("ingredients") or []:
        name = " ".join((item.get("name") or "").split())
        if not name:
            continue
        if name.lower() in seen:
            warnings.append(f'"{name}" was listed twice; kept the first one.')
            continue
        seen.add(name.lower())

        quantity, unit, warning = convert_unit(item.get("quantity"), item.get("unit"))
        if warning:
            warnings.append(f"{name}: {warning}")
        lines.append({"name": name, "quantity": quantity, "unit": unit})

    return recipe_initial, lines, warnings

def source_info(api_id):
    return {"source": Recipe.Source.FROM_API, "source_name": SOURCE_NAME, "source_ref": str(api_id)}