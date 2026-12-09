"""
Test Cases for:
Logged out (is_authenticated = false) Global Rules in the site
Simply: they cannot add/edit/delete any Recipe, Ingredient, and User Lists
JS behaviours are tested for 401 instead of redirect, since they're not supposed
to do any redirections upon errors
"""


from django.test import TestCase
from django.urls import reverse

from foods.models import Ingredient, Recipe

LOGIN_REQUIRED = [
    ("foods:recipe_create", []),
    ("foods:recipe_edit", [1]),
    ("foods:recipe_delete", [1]),
    ("foods:recipe_import", []),
    ("foods:imported_add", [1]),
    ("foods:imported_refresh", [1]),
    ("foods:ingredient_list", []),          # POST = "New ingredient"
    ("foods:ingredient_delete", [1]),
    ("foods:ingredient_undo", [1]),
    ("accounts:settings", []),
    ("accounts:saved_list_create", []),
    ("accounts:saved_list_rename", [1]),
    ("accounts:saved_lists_delete", []),
    ("accounts:saved_list_remove_recipes", [1]),
    ("accounts:user_recipes_delete", []),
    ("dashboard", []),
]



# fetch() endpoints that must answer logged-out users with 401
# JS components
JS_LOGIN_REQUIRED = [
    ("foods:unit_add", []),
    ("foods:ingredient_flag_toggle", [1]),
    ("foods:category_flag_toggle", [1]),
    ("accounts:recipe_saved_lists", [1]),
    ("accounts:recipe_tried_toggle", [1]),
]


class LoggedOutAccessTests(TestCase):
    # all recipe and ingredients data
    def test_protected_pages_redirect_to_login(self):
        login_url = reverse("accounts:login")
        for name, args in LOGIN_REQUIRED:
            url = reverse(name, args=args)
            with self.subTest(url=name):
                # no username, no session tokens
                # should not be able to POST
                response = self.client.post(url)
                # redirects to login
                self.assertRedirects(response, f"{login_url}?next={url}",
                                     fetch_redirect_response=False)

    # toggles return 401 instead of redirect
    def test_js_endpoints_return_401(self):
        for name, args in JS_LOGIN_REQUIRED:
            url = reverse(name, args=args)
            with self.subTest(url=name):
                response = self.client.post(url)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json(), {"error": "Login required."})

    def test_logged_out_posts_change_nothing(self):
        # create "Pancakes" recipe
        recipe = Recipe.objects.create(name="Pancakes")
        # create "sugar" ingredient
        ingredient = Ingredient.objects.create(name="sugar")
        # both now in database

        # logged out user tries to delete "Pancake"
        self.client.post(reverse("foods:recipe_delete", args=[recipe.pk]))
        # logged out user tries to delete "Sugar"
        self.client.post(reverse("foods:ingredient_delete", args=[ingredient.pk]))
        # POST ingredient_list == Add an ingredient through that view
        # logged out user tries to add "salt"
        self.client.post(reverse("foods:ingredient_list"), {"name": "salt"})

        # check database if the deletes went through
        self.assertTrue(Recipe.objects.filter(pk=recipe.pk).exists())
        self.assertTrue(Ingredient.objects.filter(pk=ingredient.pk).exists())
        # check database if "salt" add went through
        self.assertFalse(Ingredient.objects.filter(name="salt").exists())
