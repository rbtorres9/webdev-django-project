from django.db import models
from django.db.models.functions import Lower
from django.core.exceptions import ValidationError
from django.conf import settings
from .utils import format_instruction_list, unwrap_json_string
from .recipe_apis.models import RecipeOriginal



class Ingredient(models.Model):
    name = models.CharField(max_length=100)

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

class IngredientFlag(models.Model):
    class Type(models.TextChoices):
        ALLERGY = "allergy", "Allergy"
        RESTRICTION = "restriction", "Restriction"
        DISLIKE = "dislike", "Dislike"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ingredient_flags")
    ingredient = models.ForeignKey("Ingredient", on_delete=models.CASCADE, related_name="flags")
    flag_type = models.CharField(max_length=12, choices=Type.choices)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["flag_type"]
        constraints = [
            models.UniqueConstraint(fields=["user", "ingredient", "flag_type"], name="unique_user_ingredient_flag"),
        ]

    def __str__(self):
        return f"{self.user}: {self.ingredient.name} ({self.get_flag_type_display()})"



class Recipe(models.Model):
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    instructions = models.TextField(blank=True)
    ingredients = models.ManyToManyField("Ingredient", through="RecipeIngredient")
    servings = models.PositiveBigIntegerField(default=1)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, 
                                on_delete=models.SET_NULL, related_name="recipes_created")


    class Source(models.TextChoices):
        FROM_API = "API", "api"
        MANUAL = "manual", "user input"

    source = models.CharField(max_length=20, choices=Source.choices, default=Source.MANUAL)
    source_name = models.CharField(max_length=100, blank=True, default="")
    source_ref = models.CharField(max_length=50, blank=True, default="")
    modified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="recipes_modified")
                                    
    # my_app Recipe then reference originals stored data
    original = models.ForeignKey(RecipeOriginal, null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="recipes")

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                Lower('name'),
                name='unique_recipe_name_ci',
                violation_error_message="A recipe with this name already exists.",
            )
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

    UNIT_CHOICES = [
        ("g", "g"),("ml", "ml"), ("tsp", "tsp"), ("tbsp", "tbsp"),
    ("piece", "piece"), ("pinch", "pinch"),
    ]
    unit = models.CharField(max_length=8, choices=UNIT_CHOICES)
    preparation = models.CharField(max_length=50, blank=True)

    @property
    def display_quantity(self):
        return format(self.quantity.normalize(), "f")

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["recipe", "ingredient"], name="unique_recipe_ingredient"),
        ]


