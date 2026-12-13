from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from ..utils import format_instruction_list, unwrap_json_string, format_fraction
from .classifications import Unit, DECIMAL_UNITS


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
    original = models.ForeignKey("api.RecipeImported", null=True, blank=True,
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
