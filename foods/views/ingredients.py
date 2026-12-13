from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, ProtectedError, Prefetch
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST

from accounts.models import IngredientFlag, CategoryFlag

from ..forms import IngredientForm
from ..models import Ingredient, IngredientCategory, IngredientWeight, Recipe, Unit
from ._helpers import PAGE_SIZES, _page_size, _back_to_list, _category_flags, _shown_categories


def ingredient_list(request):
    if request.method == 'POST':
        # check for user auth first, throw them to login page if not
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())

        form = IngredientForm(request.POST)
        if form.is_valid():
            ingredient = form.save()
            # offer Undo on the notice bar
            request.session['undo_ingredient'] = ingredient.pk
            # base ingredients added along with it ("Coconut" for "Coconut milk")
            request.session['undo_ingredient_bases'] = [base.pk for base in ingredient.auto_added]
            also = _quoted([base.name for base in ingredient.auto_added])
            messages.success(request, f'Added ingredient "{ingredient.name}"'
                                      + (f' and its new base {also}.' if also else '.'),
                             extra_tags='undo-ingredient')
            return redirect(request.get_full_path())
        # errors are shown in the popup, which opens again with what was entered
    else:
        form = IngredientForm()

    q = request.GET.get('q', '').strip()
    per_page = _page_size(request)

    # only non-excluded categories, stored on ingredient.shown_categories
    ingredients = Ingredient.objects.prefetch_related(
        Prefetch('categories', queryset=_shown_categories(), to_attr='shown_categories'))
    # recipes using each ingredient; above 0 disables its Delete button.
    # order_by is needed: a Count annotation drops the model's default ordering
    ingredients = (ingredients.annotate(recipe_count=Count('recipeingredient__recipe', distinct=True))
                   .order_by('name'))
    if q:
        ingredients = ingredients.filter(name__icontains=q)

    if request.user.is_authenticated:
        ingredients = ingredients.prefetch_related(Prefetch(
            'flags',
            queryset=IngredientFlag.objects.filter(user=request.user),
            to_attr='my_flags',
        ))

    page_obj = Paginator(ingredients, per_page).get_page(request.GET.get('page'))

    for ingredient in page_obj:
        # only this user's flags; logged-out users get none
        ingredient.active_flags = {flag.flag_type for flag in getattr(ingredient, 'my_flags', [])}
        # only flags the category sync made
        ingredient.synced_flags = {flag.flag_type for flag in getattr(ingredient, 'my_flags', [])
                                   if flag.source == IngredientFlag.Source.CATEGORY}

    return render(request, 'foods/ingredient_list.html', {
        'page_obj': page_obj,
        'form': form,
        # suggestions for the popup's base box
        'all_ingredients': Ingredient.objects.values_list('name', flat=True) if request.user.is_authenticated else [],
        'flag_types': IngredientFlag.Type.choices,
        'q': q,
        'per_page': per_page,
        'page_sizes': PAGE_SIZES,
    })


def category_list(request):
    # categories with this user's flags (empty dict when logged out)
    category_flags = _category_flags(request.user)
    categories = list(_shown_categories())
    for category in categories:
        category.active_flags = {f.flag_type for f in category_flags.get(category.pk, [])}

    return render(request, 'foods/category_list.html', {
        'categories': categories,
        'flag_types': IngredientFlag.Type.choices,
    })

# everything that is lost when an ingredient is deleted, as plain values for the session.
# recipes aren't in here: an ingredient used in one can't be deleted
def _ingredient_snapshot(ingredient):
    return {
        'pk': ingredient.pk, 'name': ingredient.name, 'auto_set': ingredient.auto_set,
        'reviewed': ingredient.reviewed,
        'created_at': ingredient.created_at.isoformat() if ingredient.created_at else None,
        'base': list(ingredient.base.values_list('pk', flat=True)),
        'used_in': list(ingredient.used_in.values_list('pk', flat=True)),
        'categories': list(ingredient.categories.values_list('pk', flat=True)),
        'weights': list(ingredient.weights.values_list('unit_id', 'grams')),
        'flags': list(ingredient.flags.values_list('user_id', 'flag_type', 'source')),      # every user's
    }


# put a deleted ingredient back as it was; links to anything deleted since are left out.
# bulk_create skips the signals, which would guess new bases and flags
@transaction.atomic
def _restore_ingredient(saved):
    pk = saved['pk']
    Ingredient.objects.bulk_create([Ingredient(pk=pk, name=saved['name'])])
    Ingredient.objects.filter(pk=pk).update(      # created_at would otherwise be now
        auto_set=saved['auto_set'], reviewed=saved['reviewed'],
        created_at=parse_datetime(saved['created_at']) if saved['created_at'] else None)
    ingredient = Ingredient.objects.get(pk=pk)
    ingredient.base.add(*Ingredient.objects.filter(pk__in=saved['base']))
    ingredient.used_in.add(*Ingredient.objects.filter(pk__in=saved['used_in']))

    link = IngredientCategory.ingredients.through
    categories = IngredientCategory.objects.filter(pk__in=saved['categories'])
    link.objects.bulk_create([link(ingredientcategory=c, ingredient=ingredient) for c in categories])
    units = Unit.objects.in_bulk([unit for unit, _ in saved['weights']])
    IngredientWeight.objects.bulk_create([
        IngredientWeight(ingredient=ingredient, unit_id=unit, grams=grams)
        for unit, grams in saved['weights'] if unit in units])
    users = get_user_model().objects.in_bulk([user for user, _, _ in saved['flags']])
    IngredientFlag.objects.bulk_create([
        IngredientFlag(ingredient=ingredient, user_id=user, flag_type=flag_type, source=source)
        for user, flag_type, source in saved['flags'] if user in users])


@require_POST
@login_required
def ingredient_delete(request, pk):
    ingredient = get_object_or_404(Ingredient, pk=pk)
    name = ingredient.name
    saved = _ingredient_snapshot(ingredient)

    # Ingredient has Protected
    try:
        ingredient.delete()
    except ProtectedError as e:
        # Get recipe entries with said ingredients, list their name values (<Recipe:recipe__name> => recipe__name),
        # convert the queryset to list, then convert the list to string in ',' separator format
        in_use = ', '.join(
            list(Recipe.objects.filter(ingredients__name=name).values_list('name', flat=True).distinct())
            )
        messages.error(request, f"\'{name}\' is used in Recipes: \'{in_use}\'. Cannot delete.")
        return _back_to_list(request)

    # offer Undo on the notice bar
    request.session['undo_delete'] = saved
    messages.success(request, f'Deleted ingredient "{name}".', extra_tags='undo-delete')
    return _back_to_list(request)


# Undo for "Deleted ingredient": only the last one deleted in this session
@login_required
@require_POST
def ingredient_delete_undo(request):
    saved = request.session.pop('undo_delete', None)
    if not saved:
        messages.error(request, "That delete can no longer be undone.")
    elif Ingredient.objects.filter(name__iexact=saved['name']).exists():
        messages.error(request, f'"{saved["name"]}" is already back in the ingredient list.')
    else:
        _restore_ingredient(saved)
        messages.success(request, f'Restored ingredient "{saved["name"]}".')
    return _back_to_list(request)


# ["Coconut", "Peanut"] -> '"Coconut", "Peanut"'
def _quoted(names):
    return ', '.join(f'"{name}"' for name in names)


# delete the base ingredients that were added along with an undone one and return their names;
# any that something else has used since then are kept
def _delete_unused_bases(pks):
    deleted, left = [], list(Ingredient.objects.filter(pk__in=pks))
    found = True
    while found:            # again after each round: deleting "Coconut milk" can free its base "Coconut"
        found = [base for base in left if not (
            base.recipeingredient_set.exists() or base.used_in.exclude(pk=base.pk).exists()
            or base.flags.exists() or base.categories.exists() or base.weights.exists())]
        left = [base for base in left if base not in found]
        for base in found:
            deleted.append(base.name)
            base.delete()
    return deleted


# Undo for "New ingredient"
@login_required
@require_POST
def ingredient_undo(request, pk):
    # only the session that just added it can undo
    if request.session.get('undo_ingredient') != pk:
        messages.error(request, "That add can no longer be undone.")
        return _back_to_list(request)
    del request.session['undo_ingredient']
    base_pks = request.session.pop('undo_ingredient_bases', [])

    ingredient = get_object_or_404(Ingredient, pk=pk)
    name = ingredient.name
    try:
        ingredient.delete()
    except ProtectedError:
        messages.error(request, f'"{name}" is already used in a recipe, so it was kept.')
    else:
        also = _quoted(_delete_unused_bases(base_pks))
        messages.success(request, f'Undid adding "{name}"' + (f' and {also}.' if also else '.'))
    return _back_to_list(request)


# --- Flags ---

@require_POST
def ingredient_flag_toggle(request, pk):

    # require login
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Login required.'}, status=401)

    ingredient = get_object_or_404(Ingredient, pk=pk)
    flag_type = request.POST.get('flag_type')
    if flag_type not in IngredientFlag.Type.values:
        return JsonResponse({'error': 'Unknown flag type.'}, status=400)

    active = request.POST.get('active') == '1'
    if active:
        IngredientFlag.objects.get_or_create(user=request.user, ingredient=ingredient, flag_type=flag_type)
    else:
        IngredientFlag.objects.filter(user=request.user, ingredient=ingredient, flag_type=flag_type).delete()

    return JsonResponse({'ingredient': ingredient.pk, 'flag_type': flag_type, 'active': active})

@require_POST
def category_flag_toggle(request, pk):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Login required.'}, status=401)

    # excluded categories can't be flagged (404)
    category = get_object_or_404(_shown_categories(), pk=pk)
    flag_type = request.POST.get('flag_type')
    if flag_type not in IngredientFlag.Type.values:
        return JsonResponse({'error': 'Unknown flag type.'}, status=400)

    active = request.POST.get('active') == '1'
    changed = CategoryFlag.set_flag(request.user, category, flag_type, active)

    return JsonResponse({'category': category.pk, 'flag_type': flag_type, 'active': active,
                         'ingredients': changed})
