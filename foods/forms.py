from decimal import Decimal
from django import forms
from django.db import transaction

from .models import Ingredient, Recipe, RecipeIngredient

MAX_NAME = Ingredient._meta.get_field('name').max_length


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

    def save_with_lines(self, lines, user=None, source=None):
        with transaction.atomic():
            recipe = self.save(commit=False)
            if recipe.pk is None:            # brand-new recipe
                recipe.created_by = user
            if source:                       # {"source": ..., "source_name": ..., "source_ref": ...}
                for field, value in source.items():
                    setattr(recipe, field, value)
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

