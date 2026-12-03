from django.test import TestCase

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.urls import reverse

from accounts.models import CategoryFlag, IngredientFlag
from .models import Ingredient, IngredientCategory, Recipe

User = get_user_model()


class IngredientModelTests(TestCase):
    def test_name_is_unique_case_insensitive(self):
        Ingredient.objects.create(name="sugar")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Ingredient.objects.create(name="SUGAR")


class RecipeModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner", password="pw12345!")
        cls.other = User.objects.create_user(username="other", password="pw12345!")
        cls.recipe = Recipe.objects.create(name="Pancakes", created_by=cls.owner)

    def test_classification_user_entry(self):
        self.assertEqual(self.recipe.classification, "user")
        self.assertEqual(self.recipe.classification_label, "User Entry")

    def test_classification_customised(self):
        r = Recipe(name="API copy", source=Recipe.Source.FROM_API, type=Recipe.Type.CUSTOM)
        self.assertEqual(r.classification, "customised")

    def test_owner_can_edit_other_cannot(self):
        self.assertTrue(self.recipe.can_edit(self.owner))
        self.assertFalse(self.recipe.can_edit(self.other))

    def test_staff_can_edit(self):
        staff = User.objects.create_user(username="staff", password="pw12345!", is_staff=True)
        self.assertTrue(self.recipe.can_edit(staff))


class CategoryFlagTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="u1", password="pw12345!")
        self.dairy = IngredientCategory.objects.create(name="dairy")
        self.milk = Ingredient.objects.create(name="milk")
        self.dairy.ingredients.add(self.milk)

    def test_flagging_category_flags_its_ingredients(self):
        CategoryFlag.set_flag(self.user, self.dairy, "allergy", True)
        flag = IngredientFlag.objects.get(user=self.user, ingredient=self.milk)
        self.assertEqual(flag.source, IngredientFlag.Source.CATEGORY)

    def test_unflagging_keeps_user_set_flags(self):
        IngredientFlag.objects.create(user=self.user, ingredient=self.milk, flag_type="allergy")
        CategoryFlag.set_flag(self.user, self.dairy, "allergy", True)
        CategoryFlag.set_flag(self.user, self.dairy, "allergy", False)
        self.assertTrue(IngredientFlag.objects.filter(user=self.user, ingredient=self.milk).exists())


class RecipeListViewTests(TestCase):
    def test_recipe_list_shows_recipe(self):
        user = User.objects.create_user(username="viewer", password="pw12345!")
        Recipe.objects.create(name="Pancakes", created_by=user)
        self.client.force_login(user)
        response = self.client.get(reverse("foods:recipe_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Pancakes")
