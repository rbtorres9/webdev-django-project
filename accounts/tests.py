"""
Test Cases for:
Logged out (is_authenticated = false) Global Rules in the site
Simply: they cannot add/edit/delete any Recipe, Ingredient, and User Lists
JS behaviours are tested for 401 instead of redirect, since they're not supposed
to do any redirections upon errors
"""


import re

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
    ("foods:ingredient_delete_undo", []),
    ("accounts:settings", []),
    ("accounts:saved_list_create", []),
    ("accounts:saved_list_rename", [1]),
    ("accounts:saved_lists_delete", []),
    ("accounts:saved_list_remove_recipes", [1]),
    ("accounts:user_recipes_delete", []),
    ("accounts:user_flags_undo", []),
    ("dashboard", []),
    ("user_flags", ["someone"]),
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


class ManageFoodFlagsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model
        from foods.models import IngredientCategory
        from .models import IngredientFlag, CategoryFlag

        User = get_user_model()
        cls.owner = User.objects.create_user(username="owner", password="pw12345!")
        cls.other = User.objects.create_user(username="other", password="pw12345!")
        dairy = IngredientCategory.objects.create(name="test dairy")    # unique: migrations seed real categories
        cls.milk = Ingredient.objects.create(name="test milk")
        cls.peanut = Ingredient.objects.create(name="test peanut")
        dairy.ingredients.add(cls.milk)
        CategoryFlag.set_flag(cls.owner, dairy, "allergy", True)        # syncs milk
        IngredientFlag.objects.create(user=cls.owner, ingredient=cls.peanut, flag_type="dislike")
        cls.url = reverse("user_flags", args=["owner"])

    def test_owner_sees_only_enabled_flags(self):
        self.client.force_login(self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([c["obj"].name for c in response.context["categories"]], ["test dairy"])
        ingredients = {i["obj"].name: i["flags"] for i in response.context["ingredients"]}
        self.assertEqual([f["value"] for f in ingredients["test peanut"]], ["dislike"])
        self.assertEqual(ingredients["test milk"][0]["via"], "test dairy")
        self.assertContains(response, reverse("foods:ingredient_list"))

    def test_other_users_cannot_see_flags(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_profile_link_only_for_owner(self):
        profile = reverse("user_profile", args=["owner"])
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(profile), "Manage Food Flags")
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(profile), "Manage Food Flags")

    def flags(self):
        from .models import IngredientFlag, CategoryFlag
        return (set(CategoryFlag.objects.filter(user=self.owner).values_list("category__name", "flag_type")),
                set(IngredientFlag.objects.filter(user=self.owner).values_list("ingredient__name", "flag_type")))

    # open the page and return the form as the browser would send it with only `ticked` left ticked
    # (None = every box), taking the hidden shown_* values from the page itself
    def form(self, ticked=None):
        html = self.client.get(self.url).content.decode()
        post = {}
        for kind in ("category_flag", "ingredient_flag"):
            shown = re.findall(rf'name="shown_{kind}" value="([^"]+)"', html)
            post[f"shown_{kind}"] = shown
            post[kind] = [v for v in shown if ticked is None or (kind == "ingredient_flag" and v in ticked)]
        return post

    def test_save_keeps_ticked_flags(self):
        self.client.force_login(self.owner)
        before = self.flags()
        self.client.post(self.url, self.form())
        self.assertEqual(self.flags(), before)

    def test_save_removes_unticked_category_and_its_synced_ingredients(self):
        self.client.force_login(self.owner)
        # only the peanut box stays ticked
        response = self.client.post(self.url, self.form([f"{self.peanut.pk}:dislike"]))
        self.assertRedirects(response, self.url)
        self.assertEqual(self.flags(), (set(), {("test peanut", "dislike")}))

    def test_ticked_synced_ingredient_stays_when_its_category_is_unticked(self):
        self.client.force_login(self.owner)
        self.client.post(self.url, self.form([f"{self.milk.pk}:allergy", f"{self.peanut.pk}:dislike"]))
        self.assertEqual(self.flags(), (set(), {("test milk", "allergy"), ("test peanut", "dislike")}))

    # the page was opened, then flags changed in another tab, then Save was pressed
    def test_save_from_an_old_page_keeps_flags_added_since(self):
        from foods.models import IngredientCategory
        from .models import IngredientFlag, CategoryFlag
        self.client.force_login(self.owner)
        post = self.form([])
        egg = Ingredient.objects.create(name="test egg")
        IngredientFlag.objects.create(user=self.owner, ingredient=egg, flag_type="allergy")
        IngredientFlag.objects.create(user=self.owner, ingredient=self.peanut, flag_type="allergy")
        CategoryFlag.set_flag(self.owner, IngredientCategory.objects.create(name="test nuts"), "allergy", True)
        response = self.client.post(self.url, post, follow=True)
        self.assertEqual(self.flags(), ({("test nuts", "allergy")},
                                        {("test egg", "allergy"), ("test peanut", "allergy")}))
        self.assertContains(response, "Removed 3 flags.")

    def test_save_from_an_old_page_does_not_bring_back_removed_flags(self):
        from .models import IngredientFlag
        self.client.force_login(self.owner)
        post = self.form()
        IngredientFlag.objects.filter(user=self.owner, ingredient=self.peanut).delete()
        self.client.post(self.url, post)
        self.assertNotIn(("test peanut", "dislike"), self.flags()[1])

    def test_undo_restores_removed_flags_and_their_source(self):
        self.client.force_login(self.owner)
        before = self.flags()
        response = self.client.post(self.url, self.form([]), follow=True)      # untick everything
        self.assertEqual(self.flags(), (set(), set()))
        self.assertContains(response, "Removed 3 flags.")    # dairy, milk (synced), peanut
        self.assertContains(response, reverse("accounts:user_flags_undo"))
        self.client.post(reverse("accounts:user_flags_undo"))
        self.assertEqual(self.flags(), before)
        from .models import IngredientFlag
        self.assertEqual(IngredientFlag.objects.get(user=self.owner, ingredient=self.milk).source,
                         IngredientFlag.Source.CATEGORY)

    def test_undo_only_works_once(self):
        self.client.force_login(self.owner)
        self.client.post(self.url, self.form([]))
        undo = reverse("accounts:user_flags_undo")
        self.client.post(undo)
        response = self.client.post(undo, follow=True)
        self.assertContains(response, "can no longer be undone")
