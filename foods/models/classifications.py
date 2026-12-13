import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from ..utils import singular

# volume units that can be picked under "Mass" on the recipe form (keep in sync with units.js)
MASS_VOLUME_UNITS = ("tsp", "tbsp", "cup")
# units shown as decimals, not fractions (keep in sync with units.js)
DECIMAL_UNITS = ("g", "kg", "ml", "l")


class Unit(models.Model):
    MASS, VOLUME, COUNT = "mass", "volume", "count"
    DIM_CHOICES = [(MASS, "Mass"), (VOLUME, "Volume"), (COUNT, "Count")]

    code = models.CharField(max_length=16, primary_key=True)    # stored on RecipeIngredient: "g", "fl_oz"
    label = models.CharField(max_length=16)                     # shown to users: "g", "fl oz"
    dim = models.CharField(max_length=6, choices=DIM_CHOICES)
    base = models.FloatField(null=True, blank=True,
                             help_text="Grams (mass) or mL (volume) in one of this unit. Empty for count.")
    in_metric = models.BooleanField(default=False)              # listed in the Metric dropdown
    in_us = models.BooleanField(default=False)                  # listed in the US dropdown
    auto_metric = models.BooleanField(default=False)            # may be auto-picked in Metric
    auto_us = models.BooleanField(default=False)                # may be auto-picked in US
    order = models.PositiveSmallIntegerField(default=100)       # dropdown order within its type
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["dim", "order", "code"]
        constraints = [
            models.UniqueConstraint(Lower("label"), name="unique_unit_label"),
        ]

    def __str__(self):
        return self.label

    def clean(self):
        super().clean()
        if self.dim == self.COUNT:
            # count units can't convert, so they never sit in a system
            self.base = None
            self.in_metric = self.in_us = self.auto_metric = self.auto_us = False
        elif not self.base or self.base <= 0:
            raise ValidationError({"base": "Mass and volume units need an amount above 0."})

    def as_dict(self):
        return {
            "code": self.code, "label": self.label, "dim": self.dim, "base": self.base,
            "in_metric": self.in_metric, "in_us": self.in_us,
            "auto_metric": self.auto_metric, "auto_us": self.auto_us,
        }


# a recipe gets the label when none of its ingredients (or their bases)
# are in a blocked category, except ingredients named in the label's exceptions
class DietLabel(models.Model):
    key = models.SlugField(max_length=30, unique=True)          # ?label=<key> in recipe list URLs
    name = models.CharField(max_length=50)                      # chip text: "Sugar free"
    blocked_categories = models.ManyToManyField("IngredientCategory", blank=True,
                                                related_name="blocks_labels")
    order = models.PositiveSmallIntegerField(default=100)       # chip order

    class Meta:
        ordering = ["order", "name"]

    def __str__(self):
        return self.name

    # Q for Recipe.objects.filter(): recipes that keep this label
    def recipe_filter(self):
        from .recipes import RecipeIngredient  # imported here: recipes.py imports this module

        blocked = self.blocked_categories.all()
        lines = RecipeIngredient.objects.filter(
            Q(ingredient__categories__in=blocked) | Q(ingredient__base__categories__in=blocked))
        allowed = Q()
        for exception in self.exceptions.all():
            allowed |= Q(ingredient__name__iregex=r"\b" + re.escape(exception.word) + r"\b")
        if allowed:
            lines = lines.exclude(allowed)
        return ~Q(pk__in=lines.values("recipe"))


# an ingredient word that doesn't break the label ("splenda" for Sugar free)
class DietLabelException(models.Model):
    label = models.ForeignKey(DietLabel, on_delete=models.CASCADE, related_name="exceptions")
    word = models.CharField(max_length=50)

    class Meta:
        ordering = ["word"]
        constraints = [
            models.UniqueConstraint("label", Lower("word"), name="unique_dietlabel_exception_word"),
        ]

    def __str__(self):
        return f"{self.label}: {self.word}"

    def save(self, *args, **kwargs):
        self.word = " ".join(self.word.split()).lower()
        super().save(*args, **kwargs)


# a describing word in ingredient names. When a new ingredient adds its missing base
# ingredients (Ingredient.set_auto_bases), these words are never added as ingredients
class NameWord(models.Model):
    class Kind(models.TextChoices):
        PREP = "prep", "Preparation"        # how it's prepared, sized, coloured, where it's from: "ground", "red"
        VARIETY = "variety", "Variety"      # variety, breed or style: "jasmine"; alone it still names an ingredient

    word = models.CharField(max_length=50, unique=True,
                            help_text='One word; hyphens are fine ("free-range"). Saved lowercase and singular.')
    kind = models.CharField(max_length=8, choices=Kind.choices)

    class Meta:
        ordering = ["word"]

    def __str__(self):
        return f"{self.word} ({self.get_kind_display()})"

    # {"prep": {"ground", ...}, "variety": {"jasmine", ...}} in one query
    @classmethod
    def by_kind(cls):
        words = {kind: set() for kind in cls.Kind.values}
        for word, kind in cls.objects.values_list("word", "kind"):
            words[kind].add(word)
        return words

    # same form as utils.name_words(), so " Wedges" matches "wedge"
    def _normalise(self):
        self.word = singular((self.word or "").strip().lower())

    def clean(self):
        super().clean()
        self._normalise()
        if self.word and not re.fullmatch(r"[a-z]+(-[a-z]+)*", self.word):
            raise ValidationError({"word": "Use a single word: letters and hyphens only."})

    def save(self, *args, **kwargs):
        self._normalise()
        super().save(*args, **kwargs)


# an ingredient word that makes a dish: dish "pie" + word "crust". When a recipe's name has the
# dish word, its ingredients with the matching words define it and get no swap suggestions
# (_defining_ids in views/suggestions.py)
class DishWord(models.Model):
    dish = models.CharField(max_length=50, help_text='Word in the recipe name: "pie". Saved lowercase and singular.')
    word = models.CharField(max_length=50, help_text='Ingredient word that makes the dish: "crust". Saved the same way.')

    class Meta:
        ordering = ["dish", "word"]
        constraints = [
            models.UniqueConstraint(fields=["dish", "word"], name="unique_dish_word",
                                    violation_error_message="This dish already has this word."),
        ]

    def __str__(self):
        return f"{self.dish}: {self.word}"

    # same form as the words in recipe and ingredient names, so "Pies" matches "pie"
    def _normalise(self):
        self.dish = singular((self.dish or "").strip().lower())
        self.word = singular((self.word or "").strip().lower())

    def clean(self):
        super().clean()
        self._normalise()
        # names are split on anything but letters, and words under 3 letters are ignored
        errors = {field: "Use a single word: 3 or more letters, no hyphens."
                  for field in ("dish", "word")
                  if getattr(self, field) and not re.fullmatch(r"[a-z]{3,}", getattr(self, field))}
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self._normalise()
        super().save(*args, **kwargs)
