from django.db import models
from django.db.models.functions import Lower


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


class Recipe(models.Model):
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    instructions = models.TextField(blank=True)
    ingredients = models.ManyToManyField("Ingredient", through="RecipeIngredient")
    servings = models.PositiveBigIntegerField(default=1)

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

class RecipeIngredient(models.Model):
    recipe = models.ForeignKey("Recipe", on_delete=models.CASCADE)
    ingredient = models.ForeignKey("Ingredient", on_delete=models.CASCADE)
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

