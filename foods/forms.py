from django import forms
from django.db import transaction

from .models import Ingredient, Recipe, RecipeIngredient

from decimal import Decimal, InvalidOperation

MAX_NAME = Ingredient._meta.get_field('name').max_length


# HELPER: normalised snapshot for comparing/storing recipes

# browsers send textarea line breaks as \r\n, but the API data uses \n. 
# This converts them and trims trailing spaces, so an untouched instructions box still counts as equal.
def _clean_text(value):
    text = str(value or "").replace("\r\n", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()

#  Turn recipe fields + ingredient lines into a plain, JSON-safe dict
def build_snapshot(recipe_data, line_data):
    ingredients = []

    for line in line_data or []:
        if not line or line.get("DELETE"):
            continue
        try:
            qty = format(Decimal(str(line.get("quantity"))).normalize(), "f")
        except InvalidOperation:
            qty = ""
    
        ingredients.append({
            "name": " ".join(str(line.get("name") or "").split()),
            "quantity": qty,
            "unit": line.get("unit") or "",
    })

    return {
        "name": " ".join(str(recipe_data.get("name") or "").split()),
        "description": _clean_text(recipe_data.get("description")),
        "instructions": _clean_text(recipe_data.get("instructions")),
        "servings": int(recipe_data.get("servings") or 1),
        "ingredients": ingredients,
    }


# Ingredient form section
class IngredientLineForm(forms.Form):
    name = forms.CharField(
        max_length=MAX_NAME,
        widget=forms.TextInput(attrs={"list": "ingredient-names", "autocomplete": "off"}),
    )
    quantity = forms.DecimalField(max_digits=8, decimal_places=3, min_value=Decimal("0.001"))
    unit = forms.ChoiceField(choices=[("", "---")] + RecipeIngredient.UNIT_CHOICES)

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())


class BaseIngredientLineFormSet(forms.BaseFormSet):
    # if the recipe has already fielded ingredient list, do not generate any empty textfields
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.initial:
            self.extra = 0
    def clean(self):
        if any(self.errors):
            return
        seen = set()
        for form in self.forms:
            data = form.cleaned_data
            if not data or data.get("DELETE"):
                continue
            key = data["name"].lower()
            if key in seen:
                raise forms.ValidationError(f'"{data["name"]}" is listed more than once.')
            seen.add(key)



# for empty recipes (new), generate 5 empty ingredients text field
IngredientLineFormSet = forms.formset_factory(
    IngredientLineForm,
    formset=BaseIngredientLineFormSet,
    extra=5,
    can_delete=True,
)

class RecipeForm(forms.ModelForm):
    class Meta:
        model = Recipe
        fields = ['name', 'description', 'instructions', 'servings']

    def save_with_lines(self, lines, user=None, source=None, keep_original=False, track_changes=False):
        # original/initial import data
        before = build_snapshot(self.initial, lines.initial)
        # how the data looks like when user press submit
        after = build_snapshot(self.cleaned_data, lines.cleaned_data)
        with transaction.atomic():
            recipe = self.save(commit=False)
            if recipe.pk is None:            # brand-new recipe
                recipe.created_by = user
            if source:                       # {"source": ..., "source_name": ..., "source_ref": ...}
                for field, value in source.items():
                    setattr(recipe, field, value)
            if keep_original:                # API import: always store the untouched copy
                recipe.original_data = before
            if (keep_original or track_changes) and before != after:
                recipe.modified_by = user
            recipe.save()

            recipe.recipeingredient_set.all().delete()

            for data in lines.cleaned_data:
                if not data or data.get("DELETE"):
                    continue
                ingredient = (
                    Ingredient.objects.filter(name__iexact=data["name"]).first()
                    or Ingredient.objects.create(name=data["name"])
                )
                RecipeIngredient.objects.create(
                    recipe=recipe,
                    ingredient=ingredient,
                    quantity=data["quantity"],
                    unit=data["unit"],
                )
        return recipe

class IngredientForm(forms.ModelForm):
    class Meta:
        model = Ingredient
        fields = ['name']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'New ingredient'}),
        }

