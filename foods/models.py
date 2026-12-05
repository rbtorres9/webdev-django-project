import re
from django.db import models, transaction
from django.db.models.functions import Lower
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.conf import settings
from django.db.models import Q
from django.db.models.signals import m2m_changed
from django.dispatch import receiver

from accounts.models import CategoryFlag

from .utils import format_instruction_list, unwrap_json_string, format_fraction
from .recipe_apis.api_models import RecipeImported

# volume units that can be picked under "Mass" on the recipe form (keep in sync with units.js)
MASS_VOLUME_UNITS = ("tsp", "tbsp", "cup")
# units shown as decimals, not fractions (keep in sync with units.js)
DECIMAL_UNITS = ("g", "kg", "ml", "l")



class IngredientCategory(models.Model):
    name = models.CharField(max_length=50)
    ingredients = models.ManyToManyField("Ingredient", blank=True, related_name="categories")


    class Meta:
        ordering = ["name"]
        verbose_name_plural = "ingredient categories"
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="unique_ingredient_category_ci",
                violation_error_message="This category already exists.",
            )
        ]

    def __str__(self):
        return self.name

    # categories that can stand in for each other when swapping an ingredient
    RELATED_CATEGORIES = (
        {"meat", "poultry", "seafood", "fish"},
    )

    # {"meat"} -> {"meat", "poultry", "seafood", "fish"}; names not in a group stay as they are
    @classmethod
    def related_names(cls, names):
        names = {name.lower() for name in names}
        related = set(names)
        for group in cls.RELATED_CATEGORIES:
            if names & group:
                related |= group
        return related

    # a helper that tidies the API string (removes extra spaces, lowercases it), 
    # then returns the matching category or creates one. It returns None when the label is empty.
    @classmethod
    def from_label(cls, label):
        label = " ".join((label or "").split()).lower()
        if not label:
            return None
        return cls.objects.filter(name__iexact=label).first() or cls.objects.create(name=label)


class Ingredient(models.Model):
    name = models.CharField(max_length=100)

    # base = the ingredient a larger ingredient contains
    # e.g. coconut ice cream contains coconut, milk, etc
    base = models.ManyToManyField("self", symmetrical=False, blank=True, related_name="used_in")


    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                Lower('name'),
                name='unique_ingredient_name_ci',
                violation_error_message="An ingredient with this name already exists.",
            )
        ]

    def __str__(self):
        return self.name


class Recipe(models.Model):
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    instructions = models.TextField(blank=True)
    ingredients = models.ManyToManyField("Ingredient", through="RecipeIngredient")
    servings = models.PositiveBigIntegerField(default=1)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, 
                                on_delete=models.SET_NULL, related_name="recipes_created")
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True, db_index=True)


    class Source(models.TextChoices):
        FROM_API = "API", "api"
        MANUAL = "manual", "user input"

    source = models.CharField(max_length=20, choices=Source.choices, default=Source.MANUAL)
    source_name = models.CharField(max_length=100, blank=True, default="") # only used by api imported recipes
    source_url = models.URLField(max_length=500, blank=True, default="") # only used by manual input recipes
    modified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="recipes_modified")
                                    
    # my_app Recipe then reference originals stored data
    original = models.ForeignKey(RecipeImported, null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="recipes")


    class Type(models.TextChoices):
        ORIGINAL = "original", "Original"
        CUSTOM = "custom", "Custom"
    type = models.CharField(max_length=8, choices=Type.choices, default=Type.CUSTOM)

    class MealType(models.TextChoices):
        BREAKFAST = "breakfast", "Breakfast"
        APPETIZER = "appetizer", "Appetizer"
        SOUP = "soup", "Soup"
        SALAD = "salad", "Salad"
        MAIN = "main", "Main entree"
        SIDE = "side", "Side dish"
        DESSERT = "dessert", "Dessert"
        SNACK = "snack", "Snack"
        DRINK = "drink", "Drink"
    meal_type = models.CharField(max_length=12, choices=MealType.choices, blank=True, default="")

    DISH_WORDS = {
        "pie": ("pie", "pastry", "crust"),
        "tart": ("tart", "pastry", "crust"),
        "taco": ("taco", "tortilla"),
        "burrito": ("burrito", "tortilla"),
        "enchilada": ("enchilada", "tortilla"),
        "pizza": ("pizza",),
        "lasagna": ("lasagna",),
        "ramen": ("ramen",),
        "spaghetti": ("spaghetti",),
        "noodle": ("noodle",),
        "rice": ("rice",),
        "croissant": ("croissant",),
        "sandwich": ("bread",),
        "omelette": ("egg",),
        "pudding": ("pudding",),
    }



    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                Lower('name'),
                condition=Q(type="custom"),
                name='unique_custom_recipe_name_ci',
                violation_error_message="A recipe with this name already exists.",
            ),
            models.UniqueConstraint(
                fields=['original'],
                condition=Q(type="original"),
                name='one_original_recipe_per_source',
            ),
        ]

    def __str__(self):
        return self.name

    # only user who created the entry and an admin can modify
    def can_edit(self, user):
        return user.is_authenticated and (self.created_by_id == user.id or user.is_staff)


    @property
    def source_label(self):
        if self.source == self.Source.MANUAL:
            return self.get_source_display()
        return self.source_name or self.get_source_display()

    CLASSIFICATIONS = {
        "imported": "Imported from API",
        "customised": "Customised",
        "user": "User Entry",
    }


    @property
    def classification(self):
        if self.type == self.Type.ORIGINAL:
            return "imported"
        if self.source == self.Source.FROM_API:
            return "customised"
        return "user"

    @property
    def classification_label(self):
        return self.CLASSIFICATIONS[self.classification]

    # the same three classes as database filters (keep in sync with classification)
    @classmethod
    def classification_filter(cls, key):
        return {
            "imported": Q(type=cls.Type.ORIGINAL),
            "customised": Q(type=cls.Type.CUSTOM, source=cls.Source.FROM_API),
            "user": Q(type=cls.Type.CUSTOM) & ~Q(source=cls.Source.FROM_API),
        }[key]


    def apply_json_paste(self):
        self.name = unwrap_json_string(self.name)
        self.description = unwrap_json_string(self.description)
        self.instructions = format_instruction_list(self.instructions)

    def clean(self):
        super().clean()
        self.apply_json_paste()
        if not self.name.strip():
            raise ValidationError({"name": "Name can't be empty."})

    def save(self, *args, **kwargs):
        self.apply_json_paste()
        super().save(*args, **kwargs)


# a recipe gets the label when none of its ingredients (or their bases)
# are in a blocked category, except ingredients named in the label's exceptions
class DietLabel(models.Model):
    key = models.SlugField(max_length=30, unique=True)          # ?label=<key> in recipe list URLs
    name = models.CharField(max_length=50)                      # chip text: "Sugar free"
    blocked_categories = models.ManyToManyField(IngredientCategory, blank=True,
                                                related_name="blocks_labels")
    order = models.PositiveSmallIntegerField(default=100)       # chip order

    class Meta:
        ordering = ["order", "name"]

    def __str__(self):
        return self.name

    # Q for Recipe.objects.filter(): recipes that keep this label
    def recipe_filter(self):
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


#  weight of 1 unit of an ingredient (e.g. 1 cup flour = 120 g) 
class IngredientWeight(models.Model):
    ingredient = models.ForeignKey("Ingredient", on_delete=models.CASCADE, related_name="weights")
    unit = models.ForeignKey("Unit", on_delete=models.CASCADE, related_name="ingredient_weights")
    grams = models.FloatField(null=True, blank=True, validators=[MinValueValidator(0.01)])

    class Meta:
        ordering = ["unit__order"]
        constraints = [
            models.UniqueConstraint(fields=["ingredient", "unit"], name="unique_ingredient_unit_weight"),
        ]

    def __str__(self):
        grams = f"{self.grams:g} g" if self.grams is not None else "not set"
        return f"1 {self.unit.label} {self.ingredient.name} = {grams}"

    def clean(self):
        super().clean()
        if self.unit_id and self.unit.dim != Unit.VOLUME:
            raise ValidationError({"unit": "Pick a volume unit (tsp, tbsp, cup, mL…)."})


class RecipeIngredient(models.Model):
    recipe = models.ForeignKey("Recipe", on_delete=models.CASCADE)
    ingredient = models.ForeignKey("Ingredient", on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=8, decimal_places=3)

    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, db_column="unit")
    texture = models.CharField(max_length=50, blank=True)

    optional = models.BooleanField(default=False)
    as_mass = models.BooleanField(default=False)

    @property
    def display_quantity(self):
        return format(self.quantity.normalize(), "f")

    # "1 1/2" for the edit form; metric weights/volumes stay decimal ---
    @property
    def form_quantity(self):
        if self.unit_id in DECIMAL_UNITS:
            return self.display_quantity
        return format_fraction(self.quantity)


    class Meta:
        ordering = ["id"]




# when an ingredient joins a category, apply users' flags for that category 
@receiver(m2m_changed, sender=IngredientCategory.ingredients.through)
def apply_category_flags(sender, instance, action, pk_set, **kwargs):
    if action != "post_add" or not pk_set:
        return
    if isinstance(instance, IngredientCategory):     # dairy.ingredients.add(milk, butter)
        CategoryFlag.apply_to(pk_set, [instance.pk])
    else:                                            # butter.categories.add(dairy, fat)
        CategoryFlag.apply_to([instance.pk], pk_set)


