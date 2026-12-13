from django import forms
from django.db import transaction
from django.core.exceptions import ValidationError
from django.utils.text import slugify

from .models import Ingredient, Recipe, RecipeIngredient, Unit, IngredientCategory, IngredientWeight, MASS_VOLUME_UNITS
from .utils import parse_quantity

from decimal import Decimal, InvalidOperation

MAX_NAME = Ingredient._meta.get_field('name').max_length


# HELPER: normalised snapshot for comparing/storing recipes

# browsers send textarea line breaks as \r\n, but the API data uses \n. 
# This converts them and trims trailing spaces, so an untouched instructions box still counts as equal.
def _clean_text(value):
    text = str(value or "").replace("\r\n", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()

# True when a line was entered as Mass with tsp/tbsp/cup
def is_mass_line(unit_type, unit):
    return unit_type == Unit.MASS and unit in MASS_VOLUME_UNITS

#  Turn recipe fields + ingredient lines into a plain, JSON-safe dict
def build_snapshot(recipe_data, line_data):
    ingredients = []

    for line in line_data or []:
        if not line or line.get("DELETE"):
            continue
        try:
            qty = format(parse_quantity(line.get("quantity")).normalize(), "f")
        except ValueError:
            qty = ""
        # unit pulled out so it's used twice; as_mass added
        unit = getattr(line.get("unit"), "pk", line.get("unit")) or ""
        ingredients.append({
            "name": " ".join(str(line.get("name") or "").split()),
            "texture": " ".join(str(line.get("texture") or "").split()).lower(),
            "quantity": qty,
            "unit": unit,
            "optional": bool(line.get("optional")),
            "as_mass": is_mass_line(line.get("unit_type"), unit),
        })


    return {
        "name": " ".join(str(recipe_data.get("name") or "").split()),
        "description": _clean_text(recipe_data.get("description")),
        "instructions": _clean_text(recipe_data.get("instructions")),
        "servings": int(recipe_data.get("servings") or 1),
        "source_url": str(recipe_data.get("source_url") or "").strip(),
        "meal_type": str(recipe_data.get("meal_type") or ""),
        "ingredients": ingredients,
    }


# Ingredient form section
class IngredientLineForm(forms.Form):
    name = forms.CharField(
        max_length=MAX_NAME,
        widget=forms.TextInput(attrs={"list": "ingredient-names", "autocomplete": "off"}),
    )
    texture = forms.CharField(
        required=False, max_length=50,
        widget=forms.TextInput(attrs={"list": "texture-names", "autocomplete": "off",
                                      "placeholder": "e.g. melted, chopped, ..."}),
    )
    # text, so "1/2" and "1½" can be typed; clean_quantity turns it into a Decimal
    quantity = forms.CharField(
        max_length=20,
        widget=forms.TextInput(attrs={"placeholder": "e.g. 1 1/2", "size": 8}),
    )
    unit = forms.ChoiceField()
    optional = forms.BooleanField(required=False)
    category = forms.CharField(required=False, max_length=50, widget=forms.HiddenInput()) # widget forms.HiddenInput make this field as an HTML <input type="hidden"> element


    unit_type = forms.ChoiceField(
        required=False,
        choices=[("", "---")] + Unit.DIM_CHOICES,
        widget=forms.Select(attrs={"class": "unit-type", "aria-label": "Unit type"}),
    )

    # grams in 1 tsp/tbsp/cup, filled in by the pop-up on save 
    grams = forms.FloatField(required=False, min_value=0.01, widget=forms.HiddenInput())

    def __init__(self, *args, unit_choices=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["unit"].choices = unit_choices
        
    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())

    def clean_texture(self):
        return " ".join(self.cleaned_data["texture"].split()).lower()

    # "1 1/2" -> Decimal("1.500")
    def clean_quantity(self):
        try:
            amount = parse_quantity(self.cleaned_data["quantity"])
        except ValueError:
            raise ValidationError("Enter an amount like 2, 1.5, 1/2 or 1 1/2.")
        if amount >= Decimal("100000"):
            raise ValidationError("That amount is too large.")
        return amount




class BaseIngredientLineFormSet(forms.BaseFormSet):
    # if the recipe has already fielded ingredient list, do not generate any empty textfields
    def __init__(self, *args, **kwargs):
        choices = [("", "---")] + [(u.code, u.label) for u in Unit.objects.all()]
        kwargs.setdefault("form_kwargs", {})["unit_choices"] = choices
        super().__init__(*args, **kwargs)
        if self.initial:
            self.extra = 0




# for empty recipes (new), generate 5 empty ingredients text field
IngredientLineFormSet = forms.formset_factory(
    IngredientLineForm,
    formset=BaseIngredientLineFormSet,
    extra=5,
    can_delete=True,
)

# Mass + tsp/tbsp/cup lines -> an IngredientWeight row with empty grams
def save_mass_weights(lines):
    for data in lines.cleaned_data:
        if not data or data.get("DELETE"):
            continue
        if is_mass_line(data.get("unit_type"), data.get("unit")):
            ingredient = Ingredient.objects.filter(name__iexact=data["name"]).first()
            if ingredient:
                # fill in grams from the pop-up, but never overwrite a set value 
                weight, _ = IngredientWeight.objects.get_or_create(ingredient=ingredient, unit_id=data["unit"])
                if data.get("grams") and weight.grams is None:
                    weight.grams = data["grams"]
                    weight.save(update_fields=["grams"])


class RecipeForm(forms.ModelForm):
    class Meta:
        model = Recipe
        fields = ['name', 'source_url', 'description', 'instructions', 'servings', 'meal_type']

        # model accepts plain url format (recipes.com), but browser do not. This allows the browser to accept that format
        widgets = {
            'source_url': forms.TextInput(attrs={
                'inputmode': 'url',
                'placeholder': 'Example: recipes.com/pasta , https://recipes.com/recipes?id=12345678 , ...',
            }),
        }

    def save_with_lines(self, lines, user=None, source=None, original=None, track_changes=False):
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
            if original is not None:         # API import: point at the shared original
                recipe.original = original
            if (original is not None or track_changes) and before != after:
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
                if data.get("category"):
                    IngredientCategory.from_label(data["category"]).ingredients.add(ingredient)


                RecipeIngredient.objects.create(
                    recipe=recipe,
                    ingredient=ingredient,
                    texture=data.get("texture", ""),
                    quantity=data["quantity"],
                    unit_id=data["unit"],
                    optional=data["optional"],
                    as_mass=is_mass_line(data.get("unit_type"), data["unit"]),
                )
        return recipe

    def __init__(self, *args, import_lines=None, manual=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.import_lines = import_lines      # the ingredient formset, only passed for API imports
        self.is_unchanged = False             # flag for changed data ran through functions below

        # source link only for user-input recipes
        if not manual or self.instance.source != Recipe.Source.MANUAL:
            del self.fields["source_url"]


    def clean(self):
        cleaned = super().clean()
        if self.import_lines is not None and self.import_lines.is_valid():
            before = build_snapshot(self.initial, self.import_lines.initial)
            after = build_snapshot(cleaned, self.import_lines.cleaned_data)
            self.is_unchanged = before == after

            if not self.is_unchanged and self.instance.type == Recipe.Type.ORIGINAL:
                self.instance.type = Recipe.Type.CUSTOM

        return cleaned

    def validate_constraints(self):
        # an unchanged import is saved as an "original" Recipe, where names may repeat
        if self.is_unchanged:
            return
        # "type" isn't a form field, so Django would exclude it and skip every
        # constraint whose condition uses it (the custom-name rule)
        exclude = self._get_validation_exclusions() - {"type"}
        try:
            self.instance.validate_constraints(exclude=exclude)
        except ValidationError as e:
            self._update_errors(e)
    

# category and bases are optional: without bases, they're set from the name (Ingredient.set_auto_bases)
class IngredientForm(forms.ModelForm):
    category = forms.ModelChoiceField(IngredientCategory.objects.all(), required=False,
                                      empty_label="Not sure (skip)",
                                      widget=forms.Select(attrs={'class': 'dialog-input'}))
    # ingredient names, one "bases" value each (the chips in ingredient_add.js);
    # names that aren't ingredients yet are added when the form is saved
    bases = forms.Field(required=False, widget=forms.MultipleHiddenInput)

    class Meta:
        model = Ingredient
        fields = ['name']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'New ingredient'}),
        }

    # typed base names, without blanks (also used to show them again after an error)
    def typed_bases(self):
        names = self['bases'].value() or []
        if isinstance(names, str):
            names = [names]
        return [name for name in (" ".join(n.split()) for n in names) if name]

    def clean_bases(self):
        names = {}                      # lowercase -> as typed, so repeats are dropped
        for name in self.typed_bases():
            if len(name) > MAX_NAME:
                raise forms.ValidationError(f"A base ingredient's name can have up to {MAX_NAME} characters.")
            names.setdefault(name.lower(), name)
        return list(names.values())

    @transaction.atomic
    def save(self, commit=True):
        self.instance.known_bases = self.cleaned_data['bases']
        ingredient = super().save(commit)
        category = self.cleaned_data['category']
        if commit and category:
            category.ingredients.add(ingredient)     # also applies users' flags for that category
        return ingredient


class UnitForm(forms.ModelForm):
    class Meta:
        model = Unit
        fields = ["label", "dim", "base", "in_metric", "in_us"]

    def clean_label(self):
        label = " ".join(self.cleaned_data["label"].split())
        code = slugify(label).replace("-", "_")
        if not code:
            raise forms.ValidationError("Use at least one letter or number.")
        if Unit.objects.filter(pk=code).exists() or Unit.objects.filter(label__iexact=label).exists():
            raise forms.ValidationError(f'"{label}" already exists.')
        self.instance.code = code
        return label

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("dim") != Unit.COUNT and not (cleaned.get("in_metric") or cleaned.get("in_us")):
            raise forms.ValidationError("Pick Metric or US.")
        if cleaned.get("in_metric") and cleaned.get("in_us"):
            raise forms.ValidationError("Pick only one: Metric or US.")
        return cleaned
