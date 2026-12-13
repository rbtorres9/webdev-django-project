# shared by the ingredient, recipe and imported views
from django.db.models.functions import Lower
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme

from accounts.models import CategoryFlag

from ..models import IngredientCategory, Unit


# categories left out of the category flag table (lowercase)
EXCLUDED_CATEGORIES = {"other", "misc", "condiment", "beverage"}
# page sizes offered on the Ingredients list 
PAGE_SIZES = (10, 20, 50, 100)
DEFAULT_PAGE_SIZE = 20


def _unit_data():
    return [u.as_dict() for u in Unit.objects.all()]


def _category_flags(user):
    flags = {}
    if user.is_authenticated:
        for flag in CategoryFlag.objects.filter(user=user):
            flags.setdefault(flag.category_id, []).append(flag)
    return flags

def _shown_categories():
    return (IngredientCategory.objects
            .annotate(lower_name=Lower("name"))
            .exclude(lower_name__in=EXCLUDED_CATEGORIES))

# helpers for pagination and returning to the same list page
def _page_size(request):
    try:
        size = int(request.GET.get('per_page', DEFAULT_PAGE_SIZE))
    except ValueError:
        return DEFAULT_PAGE_SIZE
    return size if size in PAGE_SIZES else DEFAULT_PAGE_SIZE


# fallback page is a parameter (ingredients by default, so existing calls don't change)
def _back_to_list(request, fallback='foods:ingredient_list'):
    next_url = request.POST.get('next', '')
    if url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()},
                                       require_https=request.is_secure()):
        return redirect(next_url)
    return redirect(fallback)
