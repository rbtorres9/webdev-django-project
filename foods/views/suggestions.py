# alternative recipes and ingredient swaps shown on recipe_detail
import re

from django.db.models import Count, Q

from accounts.models import IngredientFlag

from ..models import DishWord, Ingredient, Recipe, RecipeIngredient, IngredientCategory
from ..utils import singular
from ._helpers import EXCLUDED_CATEGORIES

SWEET_MEAL_TYPES = {"dessert", "snack", "drink", "appetizer"}   # sweetener swaps only make sense in sweet-type dishes
SWEETENER_CATEGORIES = {"sweetener"}


# words that never count as a name match
# + classic/traditional/... ("Apple Pie Classic" no longer matches "Eggs Benedict Classic")
SUGGEST_STOP_WORDS = {"and", "with", "the", "of", "in", "on", "style", "easy", "homemade",
                      "classic", "traditional", "simple", "quick", "best", "basic"}

def _name_words(name, drop=()):
    words = set(re.findall(r"[a-z]+", name.lower()))
    return {w for w in words if len(w) >= 3} - SUGGEST_STOP_WORDS - set(drop)


def _singular_words(name):
    return {singular(w) for w in _name_words(name)}

# flagged lines that make the dish ("Pie dough" in "Apple Pie"); these can't be swapped
def _defining_ids(recipe, flagged):
    if not flagged:
        return set()
    parts = set(DishWord.objects.filter(dish__in=_singular_words(recipe.name)).values_list("word", flat=True))
    return {line.ingredient_id for line in flagged if _singular_words(line.ingredient.name) & parts}

# flagged sweeteners get no swap suggestion outside sweet meal types
def _no_swap_ids(recipe, flagged):
    if recipe.meal_type in SWEET_MEAL_TYPES:
        return set()
    return {line.ingredient_id for line in flagged
            if any(c.name.lower() in SWEETENER_CATEGORIES for c in line.ingredient.categories.all())}


# recipes with none of the user's flagged ingredients (directly or through a base)
def _without_flagged(recipes, user):
    my_flagged = IngredientFlag.objects.filter(user=user).values("ingredient")
    return recipes.exclude(pk__in=RecipeIngredient.objects.filter(
        Q(ingredient__in=my_flagged) | Q(ingredient__base__in=my_flagged)
    ).values("recipe"))

# most ingredients in common with this recipe (flagged ones don't count) first
def _rank_by_shared(recipes, lines):
    keep_ids = [line.ingredient_id for line in lines if not line.ingredient_flags]
    return (recipes.annotate(shared=Count("recipeingredient",
                                          filter=Q(recipeingredient__ingredient_id__in=keep_ids),
                                          distinct=True))
                   .order_by("-shared", "name"))


# recipes like this one that contain none of the user's flagged ingredients
def _alternative_recipes(recipe, lines, user, limit=5):
    flagged_lines = [line for line in lines if line.ingredient_flags]
    if not user.is_authenticated or not flagged_lines:
        return []

    # "beef taco" with beef flagged -> match on "taco" only
    flagged_words = set()
    for line in flagged_lines:
        flagged_words |= _name_words(line.ingredient.name)
        # base names don't count as a match either
        for base in line.ingredient.base.all():
            flagged_words |= _name_words(base.name)
    key_words = _name_words(recipe.name, flagged_words)
    if not key_words:
        return []

    name_match = Q()
    for word in key_words:
        name_match |= Q(name__icontains=word)

    # same meal type only; shared helpers 
    candidates = Recipe.objects.exclude(pk=recipe.pk).filter(name_match)
    if recipe.meal_type:                     # recipes with no meal type aren't restricted
        candidates = candidates.filter(meal_type=recipe.meal_type)
    return list(_rank_by_shared(_without_flagged(candidates, user), lines)[:limit])


# same meal type, for when a defining ingredient is flagged
def _same_type_recipes(recipe, lines, user, skip_ids=(), limit=5):
    if not recipe.meal_type:
        return []
    candidates = (Recipe.objects.filter(meal_type=recipe.meal_type)
                  .exclude(pk=recipe.pk).exclude(pk__in=skip_ids))
    return list(_rank_by_shared(_without_flagged(candidates, user), lines)[:limit])


# Ingredient substitution Helpers

# "Ground beef" (base Beef) -> subject {"beef"}, form {"ground"}
def _subject_and_form(ingredient):
    words = _name_words(ingredient.name)
    base_words = set().union(*(_name_words(b.name) for b in ingredient.base.all()))
    subject = (words & base_words) or words
    return subject, words - subject

# for each flagged ingredient, unflagged ingredients that could replace it
# skip = ingredient ids that define the recipe (no swaps for those)
def _ingredient_substitutes(flagged, lines, user, limit=4, skip=()):
    if not user.is_authenticated or not flagged:
        return []

    my_flagged = IngredientFlag.objects.filter(user=user).values("ingredient")
    pool = list(
        Ingredient.objects.exclude(pk__in=[line.ingredient_id for line in lines])
        .exclude(pk__in=my_flagged)
        .exclude(base__in=my_flagged)
        .annotate(uses=Count("recipeingredient", distinct=True))
        .prefetch_related("categories")
    )

    results = []
    for line in flagged:

        if line.ingredient_id in skip:
            continue

        ingredient = line.ingredient
        subject, form = _subject_and_form(ingredient)

        own = {c.name.lower() for c in ingredient.categories.all()}
        for base in ingredient.base.all():
            own |= {c.name.lower() for c in base.categories.all()}
        related = IngredientCategory.related_names(own)
        specific = related - EXCLUDED_CATEGORIES

        scored = []
        for cand in pool:
            words = _name_words(cand.name)
            if words & subject:              # "Wagyu beef slice" is still beef
                continue
            cats = {c.name.lower() for c in cand.categories.all()}
            shared_form = len(words & form)
            if cats & specific:
                cat = min(cats & specific)
            elif cats & related and shared_form:   # generic ("other"): needs a form word
                cat = min(cats & related)
            else:
                continue
            scored.append((-shared_form, -len(cats & own), -cand.uses, cand.name.lower(), cat, cand))
        scored.sort(key=lambda s: s[:5])

        # best one per category first (meat, poultry, fish...), then the rest
        best_per_cat = {}
        for s in scored:
            best_per_cat.setdefault(s[4], s)
        firsts = sorted(best_per_cat.values(), key=lambda s: s[:5])
        rest = [s for s in scored if best_per_cat[s[4]] is not s]

        subs = [s[-1] for s in (firsts + rest)[:limit]]
        if subs:
            results.append({"line": line, "subs": subs})
    return results
