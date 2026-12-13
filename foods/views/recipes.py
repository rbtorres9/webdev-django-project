import json
import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Prefetch, Count, Q
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import IngredientFlag, CategoryFlag
from api.views import import_initial
from api.recipe_api import RecipeAPIError, source_info
from api.local_api import get_original, write_original_recipe

from ..forms import RecipeForm, IngredientLineFormSet, save_mass_weights
from ..models import Ingredient, Recipe, RecipeIngredient, Unit, IngredientWeight, DietLabel
from ._helpers import PAGE_SIZES, _page_size, _back_to_list, _unit_data
from .suggestions import (_alternative_recipes, _defining_ids, _ingredient_substitutes,
                          _no_swap_ids, _same_type_recipes)


# --- form helpers ---

# {"flour": ["cup"], ...}: weights that already have grams, so the form doesn't ask for them
def _filled_weights():
    filled = {}
    rows = IngredientWeight.objects.filter(grams__isnull=False).values_list("ingredient__name", "unit_id")
    for name, unit in rows:
        filled.setdefault(name.lower(), []).append(unit)
    return filled

# textures already used, for the form's suggestions
def _textures():
    return (RecipeIngredient.objects.exclude(texture="")
            .order_by("texture").values_list("texture", flat=True).distinct())


# --- RECIPE ---

def recipe_list(request):
    q = request.GET.get('q', '').strip()
    per_page = _page_size(request)
    # ?show=<key>... picks classifications; no ?show = all of them; ?show=none = none
    class_keys = list(Recipe.CLASSIFICATIONS)
    show_param = request.GET.getlist('show')
    shown = [key for key in class_keys if key in show_param] if show_param else class_keys
    show_all = len(shown) == len(class_keys)
    # excluded ingredients, comma-separated ("beef, peanut")
    exclude = request.GET.get('exclude', '').strip()
    excluded = [word.strip() for word in exclude.split(',') if word.strip()]


    # label filters + name-or-ingredient search
    diet_labels = list(DietLabel.objects.prefetch_related("blocked_categories", "exceptions"))
    labels_by_key = {diet_label.key: diet_label for diet_label in diet_labels}
    labels = [key for key in request.GET.getlist('label') if key in labels_by_key]
    recipes = Recipe.objects.all()
    if q:
        # recipes whose name matches, or that use an ingredient whose name matches
        by_ingredient = RecipeIngredient.objects.filter(ingredient__name__icontains=q).values('recipe')
        recipes = recipes.filter(Q(name__icontains=q) | Q(pk__in=by_ingredient))

    # every selected label must hold (dairy free AND sugar free)
    for key in labels:
        recipes = recipes.filter(labels_by_key[key].recipe_filter())


    # drop recipes using any excluded ingredient (by name or base)
    if excluded:
        match = Q()
        for word in excluded:
            match |= (Q(ingredient__name__iregex=r'\b' + re.escape(word))
                      | Q(ingredient__base__name__iregex=r'\b' + re.escape(word)))
        recipes = recipes.exclude(pk__in=RecipeIngredient.objects.filter(match).values('recipe'))


    # chip counts: everything matching the search, before the classification chips filter rows
    counts = recipes.aggregate(**{
        key: Count('pk', filter=Recipe.classification_filter(key))
        for key in Recipe.CLASSIFICATIONS
    })

    if not show_all:
        match = Q(pk__in=[])                 # matches nothing, so an empty pick shows no recipes
        for key in shown:
            match |= Recipe.classification_filter(key)
        recipes = recipes.filter(match)

    page_obj = Paginator(recipes, per_page).get_page(request.GET.get('page'))
    for recipe in page_obj:
        recipe.user_can_edit = recipe.can_edit(request.user)

    # current URL with ?show= set to a new pick (all picked -> no ?show, none -> ?show=none)
    def show_url(pick):
        params = request.GET.copy()
        params.pop('page', None)
        params.pop('show', None)
        params.pop('hide', None)             # old ?hide= links
        if not pick:
            params.setlist('show', ['none'])
        elif len(pick) < len(class_keys):
            params.setlist('show', [key for key in class_keys if key in pick])
        return '?' + params.urlencode()

    # under "Show all", a chip click shows only that class; otherwise it toggles in/out of the pick
    chips = []
    for key, label in Recipe.CLASSIFICATIONS.items():
        if show_all:
            pick = [key]
        elif key in shown:
            pick = [k for k in shown if k != key]
        else:
            pick = shown + [key]
        chips.append({
            'key': key, 'label': label, 'count': counts[key],
            'on': key in shown, 'url': show_url(pick),
        })
    # "Show all" goes last: on -> click turns every chip off; off -> click turns every chip on
    chips.append({
        'key': 'all', 'label': 'Show all', 'count': sum(counts.values()),
        'on': show_all, 'url': show_url([] if show_all else class_keys),
    })

    # label chips toggle ?label= (on = filter active)
    label_chips = []
    for diet_label in diet_labels:
        key = diet_label.key
        params = request.GET.copy()
        params.pop('page', None)
        params.setlist('label', [l for l in labels if l != key] if key in labels else labels + [key])
        label_chips.append({'key': key, 'label': diet_label.name, 'on': key in labels, 'url': '?' + params.urlencode()})



    return render(request, 'foods/recipe_list.html', {
        'page_obj': page_obj,
        'chips': chips,
        'q': q,
        'exclude': exclude,
        'show_filter': [] if show_all else (shown or ['none']),   # carried by the search form
        'labels': labels,
        'label_chips': label_chips,
        'per_page': per_page,
        'page_sizes': PAGE_SIZES,
    })


def recipe_detail(request, pk):
    recipe = get_object_or_404(Recipe.objects.select_related("created_by", "modified_by", "original"), pk=pk)
    # categories is many-to-many; "via" names only the categories the user flagged 
    lines_qs = (recipe.recipeingredient_set.select_related('ingredient', 'unit')
                .prefetch_related('ingredient__categories', 'ingredient__weights',
                                  'ingredient__base__categories'))


    if request.user.is_authenticated:
        lines_qs = lines_qs.prefetch_related(Prefetch(
            'ingredient__flags',
            queryset=IngredientFlag.objects.filter(user=request.user),
            to_attr='my_flags',
        ),
        Prefetch(
            'ingredient__base__flags',
            queryset=IngredientFlag.objects.filter(user=request.user),
            to_attr='my_flags',
        ),  # inherit flags from base ingredients
        )
    lines = list(lines_qs)
    flagged_categories = (set(CategoryFlag.objects.filter(user=request.user)
                              .values_list("category_id", "flag_type"))
                          if request.user.is_authenticated else set())
    # only this user's flags; logged-out users get none
    for line in lines:
        line.ingredient_flags = list(getattr(line.ingredient, 'my_flags', []))
        line.weights = json.dumps({w.unit_id: w.grams for w in line.ingredient.weights.all()})

        for flag in line.ingredient_flags:
            flag.via = (", ".join(c.name for c in line.ingredient.categories.all()
                                  if (c.pk, flag.flag_type) in flagged_categories)
                        if flag.source == IngredientFlag.Source.CATEGORY else "")

        # inherit flags from base ingredients
        # ground beef (base: beef) + beef flagged -> ground beef shows "Dislike via Beef"
        own_types = {flag.flag_type for flag in line.ingredient_flags}
        for base in line.ingredient.base.all():
            for flag in getattr(base, 'my_flags', []):
                if flag.flag_type not in own_types:
                    flag.via = base.name
                    line.ingredient_flags.append(flag)
                    own_types.add(flag.flag_type)
    flagged = list({line.ingredient_id: line for line in lines if line.ingredient_flags}.values())
    alternatives = _alternative_recipes(recipe, lines, request.user)
    # defining ingredients -> same-type recipes instead of swaps
    defining_ids = _defining_ids(recipe, flagged)
    defining = [line for line in flagged if line.ingredient_id in defining_ids]
    substitutes = _ingredient_substitutes(flagged, lines, request.user,
                                          skip=defining_ids | _no_swap_ids(recipe, flagged))
    same_type = (_same_type_recipes(recipe, lines, request.user,
                                    skip_ids=[r.pk for r in alternatives])
                 if defining else [])

    # current user's saved lists, marking the ones that already hold this recipe
    my_lists, saved_ids = [], set()
    if request.user.is_authenticated:
        my_lists = list(request.user.saved_lists.all())
        saved_ids = set(recipe.saved_in.filter(user=request.user).values_list("pk", flat=True))
        for saved_list in my_lists:
            saved_list.has_recipe = saved_list.pk in saved_ids

    # "I tried this" state + count
    tried = (request.user.is_authenticated
             and recipe.tried_by.filter(user=request.user).exists())
    tried_count = recipe.tried_by.count()


    return render(request, 'foods/recipe_detail.html', {
        'recipe': recipe,
        'lines': lines,
        'flagged': flagged,
        'can_edit': recipe.can_edit(request.user),
        'show_original': bool(
            recipe.original_id
            and (recipe.type == Recipe.Type.ORIGINAL or recipe.modified_by_id)
        ),
        'unit_data': _unit_data(),
        'my_lists': my_lists,
        'saved_in': [saved_list for saved_list in my_lists if saved_list.has_recipe],
        'in_any_list': bool(saved_ids),
        'alternatives': alternatives,
        'substitutes': substitutes,
        'defining': defining,
        'same_type': same_type,
        'tried': tried,
        'tried_count': tried_count,
    })


# customise with an ingredient swap
# "12:34" -> (12, 34); anything else -> None
def _parse_swap(value):
    try:
        old_id, new_id = (int(x) for x in (value or "").split(":"))
    except ValueError:
        return None
    return old_id, new_id

# Add form initial data copied from an existing recipe; only the swapped line changes
def _copy_initial(src, swap):
    old_id, new = swap or (None, None)
    recipe_initial = {
        "name": src.name,
        "description": src.description,
        "instructions": src.instructions,
        "servings": src.servings,
        "source_url": src.source_url,
        "meal_type": src.meal_type,
    }
    line_initial = []
    for line in src.recipeingredient_set.select_related("ingredient"):
        line_initial.append({
            "name": new.name if line.ingredient_id == old_id else line.ingredient.name,
            "texture": line.texture,
            "quantity": line.form_quantity,
            "unit": line.unit_id,
            "optional": line.optional,
            "unit_type": Unit.MASS if line.as_mass else "",
        })
    return recipe_initial, line_initial


# recipe_form.html
@login_required
def recipe_create(request):
    # ?from=<recipe pk>&swap=<old>:<new> -> customised copy
    src = None      # holds the recipe from recipe_detail -> swap ingredient
    from_id = request.GET.get("from", "")
    if from_id.isdigit():
        src = get_object_or_404(Recipe.objects.select_related("original"), pk=from_id)
        swap = None
        parsed = _parse_swap(request.GET.get("swap"))
        if parsed:
            old_id, new_id = parsed
            new = Ingredient.objects.filter(pk=new_id).first()
            if new and src.recipeingredient_set.filter(ingredient_id=old_id).exists():
                swap = (old_id, new)
        recipe_initial, line_initial = _copy_initial(src, swap)
        if request.method == "GET":
            messages.info(request, f'Customising "{src.name}". Review it, then press Save.')
    else:
        try:
            recipe_initial, line_initial = import_initial(request)
        except RecipeAPIError as e:
            messages.error(request, str(e))
            return redirect("foods:recipe_import")


    # build lines first, pass it in, handle unchanged imports
    lines = IngredientLineFormSet(request.POST or None, prefix="lines",
                                  initial=line_initial)
    form = RecipeForm(request.POST or None, initial=recipe_initial,
                      import_lines=lines if recipe_initial else None,
                      manual=not recipe_initial)

    if request.method == "POST" and all([form.is_valid(), lines.is_valid()]):
        api_id = request.GET.get("import")
        # unchanged import -> one "original" Recipe per API recipe
        if api_id and form.is_unchanged:
            original = get_original(api_id)  # stored by import_initial() -> get_recipe() above
            if original.recipes.filter(type=Recipe.Type.ORIGINAL).exists():
                messages.info(request, f'"{original.name}" is already in the recipe list.')
            else:
                write_original_recipe(original, user=request.user)
                messages.success(request, f'Added original "{original.name}".')
            save_mass_weights(lines)
            return redirect("foods:recipe_list")
        else:
            source = source_info(api_id) if api_id else None  # None -> model default: manual
            original = get_original(api_id) if api_id else None
            # a copy keeps where the source recipe came from >>>
            if src:
                source = {"source": src.source, "source_name": src.source_name}
                original = src.original
            recipe = form.save_with_lines(lines, user=request.user, source=source, original=original)
            save_mass_weights(lines)
            messages.success(request, f'Added recipe "{recipe.name}".')     

            # go to the new copy
            if src:
                return redirect("foods:recipe_detail", pk=recipe.pk)
     
            # if the recipe add came from importing from API, pull them back to the import from API page
            if request.GET.get("import"):
                return redirect("foods:recipe_import")
            # else, pull them back to the recipe list
            return redirect("foods:recipe_list")
    return render(request, "foods/recipe_form.html", {
        "form": form,
        "lines": lines,
        "all_ingredients": Ingredient.objects.order_by("name"),
        "all_textures": _textures(),
        "unit_data": _unit_data(),
        "weight_data": _filled_weights(),
    })


@login_required
def recipe_edit(request, pk):
    recipe = get_object_or_404(Recipe.objects.select_related("original"), pk=pk)

    # imported entries go to Customise instead
    if recipe.classification == "imported" and recipe.original_id:
        messages.info(request, "Imported recipes aren't edited directly. Customise it to make your own copy.")
        return redirect(f"{reverse('foods:recipe_create')}?import={recipe.original.source_ref}")

    if not recipe.can_edit(request.user):
        messages.error(request, "You can only edit recipes you added.")
        return redirect("foods:recipe_detail", pk=pk)
    
    initial = [
        {
            "name": line.ingredient.name,
            "texture": line.texture,
            "quantity": line.form_quantity,
            "unit": line.unit_id,
            "optional": line.optional,
            "unit_type": Unit.MASS if line.as_mass else "",
        }
        for line in recipe.recipeingredient_set.select_related("ingredient")
    ]
    lines = IngredientLineFormSet(request.POST or None, prefix="lines", initial=initial)
    form = RecipeForm(request.POST or None, instance=recipe, import_lines=lines)

    if request.method == "POST" and all([form.is_valid(), lines.is_valid()]):
        if form.is_unchanged:
            save_mass_weights(lines)
            messages.info(request, "No changes made.")
            return redirect("foods:recipe_detail", pk=recipe.pk)
        recipe = form.save_with_lines(lines, user=request.user, track_changes=True)
        save_mass_weights(lines)
        messages.success(request, f'Updated recipe "{recipe.name}".')
        return redirect("foods:recipe_detail", pk=recipe.pk)
    
    return render(request, "foods/recipe_form.html", {
        "form": form,
        "lines": lines,
        "all_ingredients": Ingredient.objects.order_by("name"),
        "recipe": recipe,
        "unit_data": _unit_data(),
        "weight_data": _filled_weights(),
    })


@require_POST
@login_required
def recipe_delete(request, pk):
    recipe = get_object_or_404(Recipe, pk=pk)

    if not recipe.can_edit(request.user):
        messages.error(request, "You can only delete recipes you added.")
        return redirect("foods:recipe_detail", pk=pk)
    name = recipe.name
    recipe.delete()
    messages.success(request, f'Deleted recipe "{name}".')
    return _back_to_list(request, 'foods:recipe_list')
