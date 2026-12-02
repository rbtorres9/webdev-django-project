from django.db import models, transaction
from django.db.models.functions import Lower
from django.core.exceptions import ValidationError
from django.conf import settings
from django.db.models import Q
from django.db.models.signals import m2m_changed
from django.dispatch import receiver


from .utils import format_instruction_list, unwrap_json_string
from .recipe_apis.api_models import RecipeOriginal

# categories left out of the category flag table (lowercase)
EXCLUDED_CATEGORIES = {"other", "misc", "condiments"}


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


class IngredientFlag(models.Model):
    class Type(models.TextChoices):
        ALLERGY = "allergy", "Allergy"
        RESTRICTION = "restriction", "Restriction"
        DISLIKE = "dislike", "Dislike"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ingredient_flags")
    ingredient = models.ForeignKey("Ingredient", on_delete=models.CASCADE, related_name="flags")
    flag_type = models.CharField(max_length=12, choices=Type.choices)

    class Source(models.TextChoices):
        USER = "user", "Set by user"
        CATEGORY = "category", "From category"

    source = models.CharField(max_length=8, choices=Source.choices, default=Source.USER)
    created = models.DateTimeField(auto_now_add=True)


    class Meta:
        ordering = ["flag_type"]
        constraints = [
            models.UniqueConstraint(fields=["user", "ingredient", "flag_type"], name="unique_user_ingredient_flag"),
        ]

    def __str__(self):
        return f"{self.user}: {self.ingredient.name} ({self.get_flag_type_display()})"


class CategoryFlag(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="category_flags")
    category = models.ForeignKey("IngredientCategory", on_delete=models.CASCADE, related_name="flags")
    flag_type = models.CharField(max_length=12, choices=IngredientFlag.Type.choices)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["flag_type"]
        constraints = [
            models.UniqueConstraint(fields=["user", "category", "flag_type"], name="unique_user_category_flag"),
        ]

    def __str__(self):
        return f"{self.user}: {self.category.name} ({self.get_flag_type_display()})"

    # categories is many-to-many; don't unflag ingredients another flagged category still covers
    @classmethod
    def set_flag(cls, user, category, flag_type, active):
        flags = IngredientFlag.objects.filter(user=user, flag_type=flag_type, ingredient__categories=category)
        with transaction.atomic():
            if active:
                cls.objects.get_or_create(user=user, category=category, flag_type=flag_type)
                already = flags.values_list("ingredient_id", flat=True)
                new = list(category.ingredients.exclude(pk__in=already))
                IngredientFlag.objects.bulk_create(
                    [IngredientFlag(user=user, ingredient=i, flag_type=flag_type,
                                    source=IngredientFlag.Source.CATEGORY) for i in new],
                    ignore_conflicts=True,
                )
                return [i.pk for i in new]

            cls.objects.filter(user=user, category=category, flag_type=flag_type).delete()
            # other categories this user still flags with the same type
            still_flagged = cls.objects.filter(user=user, flag_type=flag_type).values("category")
            synced = (flags.filter(source=IngredientFlag.Source.CATEGORY)
                           .exclude(ingredient__categories__in=still_flagged))
            ids = list(synced.values_list("ingredient_id", flat=True))
            synced.delete()
            return ids

    # give users' category flags to newly categorised ingredients.
    # one of the two lists always has a single id (see the receiver below), so every pair is a real link
    @classmethod
    def apply_to(cls, ingredient_ids, category_ids):
        IngredientFlag.objects.bulk_create(
            [IngredientFlag(user_id=f.user_id, ingredient_id=i, flag_type=f.flag_type,
                            source=IngredientFlag.Source.CATEGORY)
             for f in cls.objects.filter(category_id__in=category_ids)
             for i in ingredient_ids],
            ignore_conflicts=True,
        )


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
    source_name = models.CharField(max_length=100, blank=True, default="") # only used by api imported recipes
    source_url = models.URLField(max_length=500, blank=True, default="") # only used by manual input recipes
    modified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="recipes_modified")
                                    
    # my_app Recipe then reference originals stored data
    original = models.ForeignKey(RecipeOriginal, null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="recipes")


    class Type(models.TextChoices):
        ORIGINAL = "original", "Original"
        CUSTOM = "custom", "Custom"
    type = models.CharField(max_length=8, choices=Type.choices, default=Type.CUSTOM)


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


class RecipeIngredient(models.Model):
    recipe = models.ForeignKey("Recipe", on_delete=models.CASCADE)
    ingredient = models.ForeignKey("Ingredient", on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=8, decimal_places=3)

    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, db_column="unit")
    preparation = models.CharField(max_length=50, blank=True)

    optional = models.BooleanField(default=False)

    @property
    def display_quantity(self):
        return format(self.quantity.normalize(), "f")

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["recipe", "ingredient"], name="unique_recipe_ingredient"),
        ]



# when an ingredient joins a category, apply users' flags for that category 
@receiver(m2m_changed, sender=IngredientCategory.ingredients.through)
def apply_category_flags(sender, instance, action, pk_set, **kwargs):
    if action != "post_add" or not pk_set:
        return
    if isinstance(instance, IngredientCategory):     # dairy.ingredients.add(milk, butter)
        CategoryFlag.apply_to(pk_set, [instance.pk])
    else:                                            # butter.categories.add(dairy, fat)
        CategoryFlag.apply_to([instance.pk], pk_set)
