from django.db import models, transaction
from django.db.models.functions import Lower
from django.conf import settings
from django.contrib.auth.models import AbstractUser

class User(AbstractUser):

    pass


class IngredientFlag(models.Model):
    class Type(models.TextChoices):
        ALLERGY = "allergy", "Allergy"
        RESTRICTION = "restriction", "Restriction"
        DISLIKE = "dislike", "Dislike"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ingredient_flags")
    ingredient = models.ForeignKey("foods.Ingredient", on_delete=models.CASCADE, related_name="flags")
    flag_type = models.CharField(max_length=12, choices=Type.choices)

    class Source(models.TextChoices):
        USER = "user", "Set by user"
        CATEGORY = "category", "From category"

    source = models.CharField(max_length=8, choices=Source.choices, default=Source.USER)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "foods_ingredientflag"
        ordering = ["flag_type"]
        constraints = [
            models.UniqueConstraint(fields=["user", "ingredient", "flag_type"], name="unique_user_ingredient_flag"),
        ]

    def __str__(self):
        return f"{self.user}: {self.ingredient.name} ({self.get_flag_type_display()})"


class CategoryFlag(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="category_flags")
    category = models.ForeignKey("foods.IngredientCategory", on_delete=models.CASCADE, related_name="flags")
    flag_type = models.CharField(max_length=12, choices=IngredientFlag.Type.choices)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "foods_categoryflag"
        ordering = ["flag_type"]
        constraints = [
            models.UniqueConstraint(fields=["user", "category", "flag_type"], name="unique_user_category_flag"),
        ]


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

    def __str__(self):
        return f"{self.user}: {self.category.name} ({self.get_flag_type_display()})"


class SavedList(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_lists")
    name = models.CharField(max_length=100)
    recipes = models.ManyToManyField("foods.Recipe", blank=True, related_name="saved_in")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(Lower("name"), "user", name="unique_user_savedlist_name"),
        ]

    def __str__(self):
        return f"{self.user}: {self.name}"


class RecipeTried(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tried_recipes")
    recipe = models.ForeignKey("foods.Recipe", on_delete=models.CASCADE, related_name="tried_by")
    tried_on = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-tried_on"]
        constraints = [
            models.UniqueConstraint(fields=["user", "recipe"], name="unique_user_recipe_tried"),
        ]

    def __str__(self):
        return f"{self.user} tried {self.recipe}"
