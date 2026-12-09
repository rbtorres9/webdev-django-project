"""
TestCases for: 

Ingredient (Model and its Views): 
- unique + case insensitive, start-end blankspace strip and compare test
- clean() (from the rules above) test to ensure it does not add duplicate ingredient entry in database

Logged out users cannot delete (both Ingredient and Recipe)
- "...but staff can" added test

API Block
- Logged out users should not be able to interact with API features and its integrations to recipe_create
"""

from django.test import TestCase

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.contrib.messages import get_messages
from unittest.mock import patch
from copy import deepcopy
from django.forms.models import model_to_dict


from .recipe_apis.api_models import RecipeImported


from .models import Ingredient, Recipe
from .forms import IngredientForm, IngredientLineForm, IngredientLineFormSet, RecipeForm

User = get_user_model()

class IngredientModelTests(TestCase):
    ## Ingredient names case-insensitive test
    # model rules, should apply on shell query
    def test_name_is_unique_case_insensitive(self):
        Ingredient.objects.create(name="sugar")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Ingredient.objects.create(name="SUGAR")

class IngredientFormTests(TestCase):
    def test_name_strips_surrounding_spaces(self):
        form = IngredientForm(data={"name": "      sugar     "})
        # in forms, it should be valid
        self.assertTrue(form.is_valid(), form.errors)
        # when save() is called, "     sugar     " should be equal to "sugar"
        self.assertEqual(form.save().name, "sugar")

    # html + javascript already blocks this, but this is here in case of manual HTTP POST request
    def test_name_is_required(self):
        form = IngredientForm(data={"name": ""})
        self.assertFalse(form.is_valid())
        self.assertIn("name", form.errors)

    # space only entry should be rejected
    def test_spaces_only_name_is_rejected(self):
        form = IngredientForm(data={"name": "     "})
        self.assertFalse(form.is_valid())
        self.assertIn("name", form.errors)

    def test_name_max_length_is_100(self):
        self.assertTrue(IngredientForm(data={"name": "a" * 100}).is_valid())
        self.assertFalse(IngredientForm(data={"name": "a" * 101}).is_valid())

    # mixes both trailing spaces strips and case insensitivity
    def test_duplicate_name_any_case_is_rejected(self):
        Ingredient.objects.create(name="sugar")
        form = IngredientForm(data={"name": "  SUGAR  "})
        self.assertFalse(form.is_valid())
        self.assertIn("An ingredient with this name already exists.", str(form.errors))
        self.assertEqual(Ingredient.objects.count(), 1)

# in recipe_create form
class IngredientLineFormTests(TestCase):
    def test_name_strips_and_collapses_spaces(self):
        form = IngredientLineForm(data={"name": "   brown    sugar   "})
        form.is_valid()
        self.assertEqual(form.cleaned_data["name"], "brown sugar")

    # this should be valid because current recipe_create allows entries of multiple ingredients of the same name
    # both just normalises into the cleaned name
    def test_existing_ingredient_is_reused_case_insensitive(self):
        sugar = Ingredient.objects.create(name="sugar")

        recipe_form = RecipeForm(data={"name": "Pancakes", "servings": 2})
        # fills the ingredient line
        lines = IngredientLineFormSet(prefix="lines", data={
            "lines-TOTAL_FORMS": "1",
            "lines-INITIAL_FORMS": "0",
            "lines-0-name": "  SUGAR  ",
            "lines-0-quantity": "1",
            "lines-0-unit": "g",
        })
        self.assertTrue(recipe_form.is_valid(), recipe_form.errors)
        self.assertTrue(lines.is_valid(), lines.errors)

        # after saving the recipe
        recipe = recipe_form.save_with_lines(lines)

        # there should only be one 'sugar'
        # "  SUGAR  " =/> add SUGAR entry
        # "  SUGAR  " => "sugar" => already one count in Ingredients
        self.assertEqual(Ingredient.objects.count(), 1)
        # in recipe_ingredients, "  SUGAR  " should have linked to existing "sugar"
        self.assertEqual(list(recipe.ingredients.all()), [sugar])

        # checks the db, then ensure "sugar" was not overwritten by "  SUGAR  "
        sugar.refresh_from_db()
        self.assertEqual(sugar.name, "sugar")


# --- Logged-out users cannot delete ---

class RecipeDeleteViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="owner", password="pw12345!")
        cls.other = User.objects.create_user(username="other", password="pw12345!")
        cls.staff = User.objects.create_user(username="staff", password="pw12345!", is_staff=True)

    def setUp(self):
        # sets recipe to "Pancakes", created by username "owner"
        self.recipe = Recipe.objects.create(name="Pancakes", created_by=self.owner)
        # sets recipe_delete to catch "Pancakes"
        self.url = reverse("foods:recipe_delete", args=[self.recipe.pk])

    # verify that the recipe was successfuly created and exists in database
    def recipe_exists(self):
        return Recipe.objects.filter(pk=self.recipe.pk).exists()

    # logged out 
    def test_logged_out_post_redirects_to_login(self):
        # no session cookie response (self.url (currently) = recipe_delete)
        response = self.client.post(self.url)
        login_url = reverse("accounts:login")
        # matches expected redirect ( logged out sending a POST recipe_delet should redirect to login )
        self.assertRedirects(response, f"{login_url}?next={self.url}", fetch_redirect_response=False)
        # check if recipe is still there
        self.assertTrue(self.recipe_exists())

    def test_logged_out_get_not_allowed(self):
        # still logged out, gettign the recipe_delete view
        response = self.client.get(self.url)
        # is not allowed (405)
        self.assertEqual(response.status_code, 405)
        # check if recipe still there
        self.assertTrue(self.recipe_exists())

    # logged in
    def test_other_user_cannot_delete(self):
        # force_login sets the session cookie directly
        # this logs in username:"other"
        self.client.force_login(self.other)
        # "other" sends a POST request on recipe_delete
        response = self.client.post(self.url)

        # check if recipe still there
        self.assertTrue(self.recipe_exists())

        # this should trigger the error message
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertIn("You can only delete recipes you added.", messages)

    # sanity check
    def test_owner_can_delete(self):
        # username="owner"
        self.client.force_login(self.owner)
        # "owner" POST recipe_delete
        response = self.client.post(self.url)

        # check if recipe is NOT there
        self.assertFalse(self.recipe_exists())

        # message is confirmed delete recipe
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertIn('Deleted recipe "Pancakes".', messages)


    def test_staff_can_delete_other_users_recipe(self):
        # username:"staff" role: is_staff
        self.client.force_login(self.staff)
        # "staff" POST recipe_delete
        response = self.client.post(self.url)

        # check if recipe is NOT there
        self.assertFalse(self.recipe_exists())

        # message is confirmed delete recipe
        messages = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertIn('Deleted recipe "Pancakes".', messages)

class IngredientDeleteViewTests(TestCase):

    # creates an ingredient ("sugar")
    # url = recipe_delete
    def setUp(self):
        self.ingredient = Ingredient.objects.create(name="sugar")
        self.url = reverse("foods:ingredient_delete", args=[self.ingredient.pk])

    # logged out redirects to login on 
    def test_logged_out_post_redirects_to_login(self):
        response = self.client.post(self.url)
        login_url = reverse("accounts:login")
        self.assertRedirects(response, f"{login_url}?next={self.url}", fetch_redirect_response=False)
        self.assertTrue(Ingredient.objects.filter(pk=self.ingredient.pk).exists())

    def test_logged_out_get_not_allowed(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 405)
        self.assertTrue(Ingredient.objects.filter(pk=self.ingredient.pk).exists())

# --- API BLOCK ---

# logged out users should not be able to use recipe API
# @patch replaces each API function with a 'mock' (unittest.mock)
# labeled test are to test the requests -> was the function called/does it go out?

class ApiRefreshLoggedOutTests(TestCase):
    # Test RecipeImported object: name="Tacos", with source_ref etc to copy actual api data
    def setUp(self):
        self.imported = RecipeImported.objects.create(
            source_name="recipeapi.io", source_ref="123", name="Tacos", data={"name": "Tacos"},
        )
        self.url = reverse("foods:imported_refresh", args=[self.imported.pk])

    # compare object instance fields instead of just the similary of data
    # to tell if RecipeImported object actually changed
    def snapshot(self):
        fields = model_to_dict(self.imported)
        fields["fetched_at"] = self.imported.fetched_at   # skipped by model_to_dict (auto_now_add)
        return deepcopy(fields)

    # current url = imported_refresh
    @patch("foods.views.refresh_original")
    def test_logged_out_cannot_refresh_from_api(self, mock_refresh):
        before = self.snapshot()

        # no login session -> get imported_refresh
        response = self.client.get(self.url)

        # the view refused rather than crashing
        self.assertNotEqual(response.status_code, 500)

        # no login session should redirect to login
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("accounts:login")))

        # reloads our RecipeImport object for its current values
        self.imported.refresh_from_db()

        mock_refresh.assert_not_called()    # mock_refresh <- refresh_original should not have been called
        # checks if the object data actually unchanged from the import_refresh call
        after = self.snapshot()
        self.assertEqual(before, after)


class ApiSearchLoggedOutTests(TestCase):
    @patch("foods.recipe_apis.recipeapi_io.api_views.search_recipes")
    def test_logged_out_cannot_search_api(self, mock_search):
        # GET request from a no login session
        # tries to search recipe_name="tacos", ingredient="beef"
        response = self.client.get(reverse("foods:recipe_import"),
                                   {"q": "tacos", "ingredients": "beef"})

        # should redirect to login
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("accounts:login")))

        mock_search.assert_not_called() # search_recipe (from local_api) should not have been called

    # _get function tries to go to the actual recipeapi.io api endpoint
    # logged out users should not be able to do such call
    @patch("foods.recipe_apis.recipeapi_io.recipe_api._get")
    def test_logged_out_search_sends_no_api_request(self, mock_http):
        response = self.client.get(reverse("foods:recipe_import"),
                                   {"q": "tacos", "ingredients": "beef"})

        # should redirect to login
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("accounts:login")))

        mock_http.assert_not_called() # _get (from recipeapi_io/recipe_api) should not be called



class ApiImportLoggedOutTests(TestCase):

    # url: recipe_create with import=123 reference meaning this view came from the recipe_import view
    def setUp(self):
        self.url = reverse("foods:recipe_create") + "?import=123"


    @patch("foods.recipe_apis.recipeapi_io.api_views.get_recipe")
    def test_logged_out_cannot_open_import_form(self, mock_get):
        # GET request as if they are typing it in the URL manually
        response = self.client.get(self.url)

        # redirect no login session to login
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("accounts:login")))

        mock_get.assert_not_called()    # get_recipe (from api_views) not called
        self.assertFalse(RecipeImported.objects.exists())   # clean database, there should not be any data


    @patch("foods.recipe_apis.recipeapi_io.api_views.get_recipe")
    def test_logged_out_cannot_save_import(self, mock_get):
        # POST request save to Recipe, but check RecipeImported as well anyway
        response = self.client.post(self.url, {
            "name": "Tacos",
            "servings": 2,
            "lines-TOTAL_FORMS": "0",
            "lines-INITIAL_FORMS": "0",
        })

        # redirect to login without login session
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("accounts:login")))

        mock_get.assert_not_called()    # get_recipe (from api_views) not called
        self.assertFalse(RecipeImported.objects.exists())   # clean database, nothing should be there
        self.assertFalse(Recipe.objects.exists())   # same for Recipe entries
