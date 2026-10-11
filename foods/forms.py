from django import forms
from django.db import transaction

from .models import Ingredient, Recipe

MAX_NAME = Ingredient._meta.get_field('name').max_length


def normalize_names(raw_names):
    """Trim, collapse spaces, drop blanks and case-insensitive duplicates."""
    names, seen = [], set()
    for raw in raw_names:
        name = " ".join(raw.split())
        key = name.lower()
        if name and key not in seen:
            seen.add(key)
            names.append(name)
    return names


class IngredientForm(forms.ModelForm):
    class Meta:
        model = Ingredient
        fields = ['name']


class RecipeForm(forms.ModelForm):
    class Meta:
        model = Recipe
        fields = ['name', 'description', 'instructions', 'ingredients']
        widgets = {'ingredients': forms.CheckboxSelectMultiple}

    def pending_names(self):
        """New ingredient names submitted with the form (not yet in the DB)."""
        if not self.is_bound:
            return []
        return normalize_names(self.data.getlist('new_ingredients'))

    def clean(self):
        cleaned = super().clean()
        for name in self.pending_names():
            if len(name) > MAX_NAME:
                self.add_error(
                    None,
                    f'Ingredient "{name[:30]}…" is longer than {MAX_NAME} characters.',
                )
        return cleaned

    def save(self, commit=True):
        # Recipe and new ingredients are created together, or not at all.
        with transaction.atomic():
            recipe = super().save(commit=commit)
            for name in self.pending_names():
                ingredient = Ingredient.objects.filter(name__iexact=name).first()
                if ingredient is None:
                    ingredient = Ingredient.objects.create(name=name)
                recipe.ingredients.add(ingredient)
        return recipe


class IngredientForm(forms.ModelForm):
    class Meta:
        model = Ingredient
        fields = ['name']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'New ingredient'}),
        }