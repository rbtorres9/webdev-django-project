from django.http import JsonResponse
from django.views.decorators.http import require_POST

from ..forms import UnitForm


@require_POST
def unit_add(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Login required.'}, status=401)
    form = UnitForm(request.POST)
    if not form.is_valid():
        return JsonResponse({'errors': form.errors.get_json_data()}, status=400)
    unit = form.save(commit=False)
    unit.created_by = request.user
    unit.save()
    return JsonResponse({'unit': unit.as_dict()}, status=201)
