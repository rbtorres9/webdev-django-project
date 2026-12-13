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
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.contrib.messages import get_messages
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from copy import deepcopy
from django.forms.models import model_to_dict


from accounts.models import CategoryFlag, IngredientFlag
from api.models import RecipeImported


from .models import DishWord, Ingredient, IngredientCategory, IngredientWeight, NameWord, Recipe, RecipeIngredient, Unit
from .word_lists import import_dish_words, import_name_words
from .utils import name_words
from .views.suggestions import _defining_ids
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

# names are prefixed "zz" so they can't collide with seeded ingredients
class IngredientAutoBaseTests(TestCase):
    def bases(self, name):
        return sorted(b.name for b in Ingredient.objects.create(name=name).base.all())

    def test_new_ingredient_gets_base_from_its_name(self):
        Ingredient.objects.create(name="zzbeef")
        self.assertEqual(self.bases("zzbeef bone"), ["zzbeef"])

    def test_single_word_ingredient_is_its_own_base(self):
        # a self-base marks a lowest-level ingredient
        self.assertEqual(self.bases("zzbeef"), ["zzbeef"])
        self.assertTrue(Ingredient.objects.get(name="zzbeef").is_lowest_level)

    def test_missing_front_ingredient_is_added(self):
        Ingredient.objects.create(name="zzbutter")
        self.assertEqual(self.bases("zzpeanut zzbutter"), ["Zzpeanut", "zzbutter"])
        peanut = Ingredient.objects.get(name="Zzpeanut")
        self.assertEqual([b.name for b in peanut.base.all()], ["Zzpeanut"])

    def test_prep_words_are_never_added(self):
        Ingredient.objects.create(name="zzbeef")
        self.assertEqual(self.bases("ground lean zzbeef"), ["zzbeef"])
        self.assertEqual(self.bases("soft-boiled zzbeef"), ["zzbeef"])
        self.assertFalse(Ingredient.objects.filter(name__iexact="ground lean").exists())
        self.assertFalse(Ingredient.objects.filter(name__iexact="soft-boiled").exists())

    def test_variety_words_are_never_added(self):
        Ingredient.objects.create(name="zzrice")
        before = Ingredient.objects.count()
        self.assertEqual(self.bases("jasmine zzrice"), ["zzrice"])
        self.assertEqual(self.bases("free-range yukon gold zzrice"), ["zzrice"])
        self.assertEqual(Ingredient.objects.count(), before + 2)          # only the two new ones

    def test_variety_word_alone_is_still_lowest_level(self):
        self.assertEqual(self.bases("Wagyu"), ["Wagyu"])

    def test_words_after_the_main_ingredient_are_not_added(self):
        Ingredient.objects.create(name="zzchicken")
        self.assertEqual(self.bases("zzchicken zzbreast"), ["zzchicken"])
        self.assertFalse(Ingredient.objects.filter(name__iexact="zzbreast").exists())

    def test_nothing_is_added_when_no_known_ingredient_is_in_the_name(self):
        before = Ingredient.objects.count()
        self.assertEqual(self.bases("zzvanilla zzice zzcream"), [])
        self.assertEqual(Ingredient.objects.count(), before + 1)       # only the new one

    def test_plural_and_case_still_match(self):
        Ingredient.objects.create(name="Zzbeef")
        self.assertEqual(self.bases("ZZBEEF Bones"), ["Zzbeef"])

    def test_every_matching_ingredient_is_a_base(self):
        Ingredient.objects.create(name="zzchili")
        Ingredient.objects.create(name="zzchili powder")
        self.assertEqual(self.bases("red zzchili powder"), ["zzchili", "zzchili powder"])

    def test_part_of_a_word_or_hyphenated_word_is_not_a_match(self):
        Ingredient.objects.create(name="zzsugar")
        self.assertEqual(self.bases("zzsugar-free zzsyrup zzmix"), [])
        self.assertEqual(self.bases("zzsugarcane"), ["zzsugarcane"])      # its own base, not zzsugar

    def test_existing_ingredients_are_not_changed(self):
        bone = Ingredient.objects.create(name="zzbeef bone")
        Ingredient.objects.create(name="zzbeef")
        self.assertEqual(bone.base.count(), 0)

    def test_ingredient_form_sets_base(self):
        Ingredient.objects.create(name="zzbeef")
        form = IngredientForm(data={"name": "zzbeef broth"})
        self.assertTrue(form.is_valid())
        self.assertEqual([b.name for b in form.save().base.all()], ["zzbeef"])


class NameWordTests(TestCase):
    # /admin/ has its own session (config/middleware.py), so log in through the admin's login page
    def admin_login(self):
        User.objects.create_superuser(username="admin", password="pw12345!")
        self.client.post(reverse("admin:login"), {"username": "admin", "password": "pw12345!"})

    def test_migrate_loads_both_kinds_from_the_csv(self):
        words = NameWord.by_kind()
        self.assertIn("ground", words["prep"])
        self.assertIn("jasmine", words["variety"])

    def test_seeded_words_match_how_names_are_split(self):
        # a word that singular() would change ("angus" -> "angu") could never match
        for word in NameWord.objects.values_list("word", flat=True):
            with self.subTest(word=word):
                self.assertEqual(name_words(word), [word])

    # import the given CSV text instead of the real file
    def import_csv(self, text):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "words.csv"
            path.write_text(text, encoding="utf-8-sig")
            return import_name_words(path)

    def test_import_adds_only_missing_words(self):
        self.assertEqual(self.import_csv("word,kind\nZzwedges,prep\n\nground,prep\n"), 1)
        self.assertTrue(NameWord.objects.filter(word="zzwedge", kind="prep").exists())
        self.assertEqual(import_name_words(), 0)        # real CSV is already loaded

    def test_import_keeps_changes_made_in_the_admin(self):
        NameWord.objects.filter(word="ground").update(kind="variety")
        NameWord.objects.create(word="zzmine", kind="prep")
        import_name_words()
        self.assertEqual(NameWord.objects.get(word="ground").kind, "variety")
        self.assertTrue(NameWord.objects.filter(word="zzmine").exists())

    def test_import_rejects_bad_rows_and_adds_nothing(self):
        before = NameWord.objects.count()
        for row in ("yukon gold,variety", "zzb,colour", "zza,variety", ",prep"):
            with self.subTest(row=row), self.assertRaisesMessage(ValueError, "line 3"):
                self.import_csv(f"word,kind\nzza,prep\n{row}\n")
        self.assertEqual(NameWord.objects.count(), before)

    def test_word_is_saved_lowercase_and_singular(self):
        self.assertEqual(NameWord.objects.create(word=" Zzwedges ", kind="prep").word, "zzwedge")

    def test_duplicate_and_multi_word_entries_are_rejected(self):
        for word in ("Grounds", "yukon gold"):
            with self.subTest(word=word), self.assertRaises(ValidationError):
                NameWord(word=word, kind="variety").full_clean()

    def test_added_word_is_used_for_new_ingredients(self):
        Ingredient.objects.create(name="zzrice")
        NameWord.objects.create(word="zzfluffy", kind="variety")
        Ingredient.objects.create(name="zzfluffy zzrice")
        self.assertFalse(Ingredient.objects.filter(name__iexact="zzfluffy").exists())

    def test_admin_adds_words_and_shows_an_error_for_duplicates(self):
        self.admin_login()
        self.assertEqual(self.client.get(reverse("admin:foods_nameword_changelist")).status_code, 200)
        url = reverse("admin:foods_nameword_add")
        self.client.post(url, {"word": "Zzwedges", "kind": "prep"})
        self.assertTrue(NameWord.objects.filter(word="zzwedge").exists())
        response = self.client.post(url, {"word": "ZZWEDGE", "kind": "variety"})
        self.assertContains(response, "already exists")

    def test_admin_ingredient_form_sets_bases(self):
        self.admin_login()
        Ingredient.objects.create(name="zzmilk")
        self.client.post(reverse("admin:foods_ingredient_add"), {"name": "zzcoconut zzmilk"})
        ingredient = Ingredient.objects.get(name="zzcoconut zzmilk")
        self.assertEqual(sorted(b.name for b in ingredient.base.all()), ["Zzcoconut", "zzmilk"])


class DishWordTests(TestCase):
    def import_csv(self, text):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "words.csv"
            path.write_text(text, encoding="utf-8-sig")
            return import_dish_words(path)

    # ingredient names that define the recipe, when all of its ingredients are flagged
    def defining(self, recipe_name, *ingredient_names):
        recipe = Recipe.objects.create(name=recipe_name)
        unit = Unit.objects.first() or Unit.objects.create(code="g", label="g", dim=Unit.MASS, base=1)
        for name in ingredient_names:
            ingredient = Ingredient.objects.filter(name=name).first() or Ingredient.objects.create(name=name)
            RecipeIngredient.objects.create(recipe=recipe, ingredient=ingredient, quantity=1, unit=unit)
        ids = _defining_ids(recipe, list(recipe.recipeingredient_set.select_related("ingredient")))
        return set(Ingredient.objects.filter(pk__in=ids).values_list("name", flat=True))

    def test_migrate_loads_the_csv(self):
        self.assertEqual(set(DishWord.objects.filter(dish="pie").values_list("word", flat=True)),
                         {"pie", "pastry", "crust"})
        self.assertEqual(import_dish_words(), 0)

    def test_import_adds_only_missing_pairs(self):
        self.assertEqual(self.import_csv("dish,word\nPies,Crusts\nzzburgers,buns\nzzburger,bun\n"), 1)
        self.assertTrue(DishWord.objects.filter(dish="zzburger", word="bun").exists())

    def test_import_rejects_bad_rows_and_adds_nothing(self):
        before = DishWord.objects.count()
        for row in ("pot pie,crust", "pie,", "pie,deep-dish"):
            with self.subTest(row=row), self.assertRaisesMessage(ValueError, "line 3"):
                self.import_csv(f"dish,word\nzzburger,bun\n{row}\n")
        self.assertEqual(DishWord.objects.count(), before)

    def test_duplicate_and_multi_word_entries_are_rejected(self):
        for dish, word in (("Pies", "crust"), ("pot pie", "crust")):
            with self.subTest(dish=dish), self.assertRaises(ValidationError):
                DishWord(dish=dish, word=word).full_clean()

    def test_dish_in_the_title_picks_its_defining_ingredients(self):
        self.assertEqual(self.defining("Zz Apple Pies", "pie dough", "zzapple"), {"pie dough"})
        self.assertEqual(self.defining("Zz Beef Tacos", "corn tortilla", "zzbeef"), {"corn tortilla"})
        self.assertEqual(self.defining("Zz Apple Salad", "pie dough", "zzapple"), set())

    def test_word_added_to_the_table_is_used(self):
        self.assertEqual(self.defining("Zzburger", "zzbun"), set())
        DishWord.objects.create(dish="zzburgers", word="zzbuns")
        self.assertEqual(self.defining("Zzburger two", "zzbun"), {"zzbun"})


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

# "New ingredient" popup: optional category and bases
class IngredientAddTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="cook", password="pw12345!")
        self.client.force_login(self.user)
        self.url = reverse("foods:ingredient_list")
        self.beef = Ingredient.objects.create(name="Zzbeef")
        self.milk = Ingredient.objects.create(name="Zzmilk")
        self.category = IngredientCategory.objects.create(name="zz category")

    def add(self, **data):
        return self.client.post(self.url, data, follow=True)

    def bases(self, name):
        return set(Ingredient.objects.get(name=name).base.values_list("name", flat=True))

    def test_both_can_be_skipped(self):
        self.add(name="zzbeef bone", category="", bases=[""])
        self.assertEqual(self.bases("zzbeef bone"), {"Zzbeef"})         # still set from the name
        self.assertFalse(Ingredient.objects.get(name="zzbeef bone").categories.exists())

    def test_category_is_saved_and_its_flags_apply(self):
        CategoryFlag.set_flag(self.user, self.category, "allergy", True)
        self.add(name="zzcheddar", category=self.category.pk)
        added = Ingredient.objects.get(name="zzcheddar")
        self.assertEqual(list(added.categories.all()), [self.category])
        self.assertTrue(IngredientFlag.objects.filter(user=self.user, ingredient=added, flag_type="allergy").exists())

    def test_picked_bases_replace_the_automatic_ones(self):
        self.add(name="zzcoconut zzmilk", bases=["zzBEEF", "Zzbeef"])
        self.assertEqual(self.bases("zzcoconut zzmilk"), {"Zzbeef"})
        self.assertFalse(Ingredient.objects.filter(name="Zzcoconut").exists())      # nothing added for it
        self.assertIn("picked when it was added: Zzbeef", Ingredient.objects.get(name="zzcoconut zzmilk").auto_set)

    def test_several_bases_can_be_picked(self):
        self.add(name="zzstew", bases=["Zzbeef", "Zzmilk"])
        self.assertEqual(self.bases("zzstew"), {"Zzbeef", "Zzmilk"})

    def test_new_base_is_added_and_undone_with_the_ingredient(self):
        before = set(Ingredient.objects.values_list("name", flat=True))
        response = self.add(name="zznutella", bases=["zzmilk", "zzhazelnut", "ZZHAZELNUT"])
        self.assertContains(response, "Added ingredient &quot;zznutella&quot; and its new base &quot;zzhazelnut&quot;.")
        self.assertEqual(self.bases("zznutella"), {"Zzmilk", "zzhazelnut"})
        self.assertEqual(self.bases("zzhazelnut"), {"zzhazelnut"})          # lowest level
        self.assertEqual(Ingredient.objects.get(name="zzhazelnut").auto_set,
                         'Added as a base of "zznutella". Its own base (lowest level).')
        self.client.post(reverse("foods:ingredient_undo", args=[Ingredient.objects.get(name="zznutella").pk]))
        self.assertEqual(set(Ingredient.objects.values_list("name", flat=True)), before)

    def test_new_base_gets_its_own_bases_and_undo_removes_them_all(self):
        before = set(Ingredient.objects.values_list("name", flat=True))
        self.add(name="zzcurry", bases=["zzcoconut zzmilk"])                 # adds Zzcoconut for it too
        self.assertEqual(self.bases("zzcurry"), {"zzcoconut zzmilk"})
        self.assertEqual(self.bases("zzcoconut zzmilk"), {"Zzcoconut", "Zzmilk"})
        self.client.post(reverse("foods:ingredient_undo", args=[Ingredient.objects.get(name="zzcurry").pk]))
        self.assertEqual(set(Ingredient.objects.values_list("name", flat=True)), before)

    def test_its_own_name_as_base_marks_it_lowest_level(self):
        self.add(name="zzbeef stock cube", bases=["ZZBEEF stock cube"])
        self.assertEqual(self.bases("zzbeef stock cube"), {"zzbeef stock cube"})

    def test_error_adds_nothing_and_reopens_the_popup(self):
        count = Ingredient.objects.count()
        response = self.add(name="ZZBEEF", category=self.category.pk, bases=["Zzmilk", "zzhazelnut"])
        self.assertEqual(Ingredient.objects.count(), count)                 # no zzhazelnut either
        self.assertContains(response, "data-reopen")
        self.assertContains(response, "An ingredient with this name already exists.")
        self.assertContains(response, 'value="ZZBEEF"')
        self.assertContains(response, f'<option value="{self.category.pk}" selected>')
        self.assertContains(response, '<input type="hidden" name="bases" value="zzhazelnut">')
        self.assertNotContains(self.client.get(self.url), "data-reopen")
        self.assertContains(self.add(name="zzstew", bases=["z" * 101]), "up to 100 characters")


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

class RecipeListShowChipsTests(TestCase):
    # one recipe per classification: imported, customised, user
    @classmethod
    def setUpTestData(cls):
        Recipe.objects.create(name="Imported one", type=Recipe.Type.ORIGINAL, source=Recipe.Source.FROM_API)
        Recipe.objects.create(name="Customised one", source=Recipe.Source.FROM_API)
        Recipe.objects.create(name="User one")

    def get(self, query=""):
        response = self.client.get(reverse("foods:recipe_list") + query)
        names = {recipe.name for recipe in response.context["page_obj"]}
        chips = {chip["key"]: chip for chip in response.context["chips"]}
        return names, chips

    def test_default_shows_all_with_every_chip_on(self):
        names, chips = self.get()
        self.assertEqual(len(names), 3)
        self.assertTrue(all(chip["on"] for chip in chips.values()))
        self.assertEqual(list(chips)[-1], "all")       # "Show all" sits at the end

    def test_chip_click_under_show_all_shows_only_that_class(self):
        _, chips = self.get()
        names, chips = self.get(chips["user"]["url"])
        self.assertEqual(names, {"User one"})
        self.assertFalse(chips["all"]["on"])

    def test_multiple_picks_and_all_picked_turns_show_all_on(self):
        names, chips = self.get("?show=user")
        names, chips = self.get(chips["imported"]["url"])
        self.assertEqual(names, {"User one", "Imported one"})
        self.assertFalse(chips["all"]["on"])
        names, chips = self.get(chips["customised"]["url"])
        self.assertEqual(len(names), 3)
        self.assertTrue(chips["all"]["on"])

    def test_untoggling_show_all_turns_every_chip_off(self):
        _, chips = self.get()
        names, chips = self.get(chips["all"]["url"])
        self.assertEqual(names, set())
        self.assertFalse(any(chip["on"] for chip in chips.values()))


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

    # the list disables Delete for used ingredients and says how many recipes use them
    def test_delete_button_is_disabled_when_a_recipe_uses_the_ingredient(self):
        self.client.force_login(User.objects.create_user(username="cook", password="pw12345!"))
        page = reverse("foods:ingredient_list")
        self.assertContains(self.client.get(page), f'action="{self.url}"')

        unit = Unit.objects.first() or Unit.objects.create(code="g", label="g", dim=Unit.MASS, base=1)
        recipe = Recipe.objects.create(name="Pancakes")
        for _ in range(2):          # two lines in one recipe count once
            RecipeIngredient.objects.create(recipe=recipe, ingredient=self.ingredient, quantity=1, unit=unit)
        response = self.client.get(page)
        self.assertNotContains(response, f'action="{self.url}"')
        self.assertContains(response, "Used in 1 recipe<")

    def test_ingredient_list_is_in_name_order(self):
        Ingredient.objects.create(name="zest")
        Ingredient.objects.create(name="anise")
        response = self.client.get(reverse("foods:ingredient_list"))
        self.assertEqual([i.name for i in response.context["page_obj"]], ["anise", "sugar", "zest"])

    # logged in, but a recipe uses the ingredient: kept, and the message names the recipe
    def test_ingredient_used_in_a_recipe_is_not_deleted(self):
        unit = Unit.objects.first() or Unit.objects.create(code="g", label="g", dim=Unit.MASS, base=1)
        recipe = Recipe.objects.create(name="Pancakes")
        line = RecipeIngredient.objects.create(recipe=recipe, ingredient=self.ingredient, quantity=1, unit=unit)
        self.client.force_login(User.objects.create_user(username="cook", password="pw12345!"))

        response = self.client.post(self.url)
        self.assertTrue(Ingredient.objects.filter(pk=self.ingredient.pk).exists())
        self.assertTrue(RecipeIngredient.objects.filter(pk=line.pk).exists())
        self.assertIn("Pancakes", str(list(get_messages(response.wsgi_request))[0]))

        # once no recipe uses it, it can be deleted
        recipe.delete()
        self.client.post(self.url)
        self.assertFalse(Ingredient.objects.filter(pk=self.ingredient.pk).exists())


class NewIngredientAdminTests(TestCase):
    # /admin/ has its own session (config/middleware.py), so log in through the admin's login page
    def setUp(self):
        User.objects.create_superuser(username="admin", password="pw12345!")
        self.client.post(reverse("admin:login"), {"username": "admin", "password": "pw12345!"})
        self.list_url = reverse("admin:foods_newingredient_changelist")
        Ingredient.objects.create(name="zzmilk", reviewed=True)
        self.ingredient = Ingredient.objects.create(name="zzcoconut zzmilk")
        self.edit_url = reverse("admin:foods_newingredient_change", args=[self.ingredient.pk])

    def listed(self):
        return {i.name for i in self.client.get(self.list_url).context["cl"].queryset}

    def test_what_was_set_automatically_is_saved(self):
        self.ingredient.refresh_from_db()
        self.assertEqual(self.ingredient.auto_set, "Bases: zzmilk, Zzcoconut. New ingredients added for it: Zzcoconut.")
        self.assertEqual(Ingredient.objects.get(name="Zzcoconut").auto_set,
                         'Added as a base of "zzcoconut zzmilk". Its own base (lowest level).')
        self.assertEqual(Ingredient.objects.create(name="zza zzb").auto_set, "No base found in the name.")

    def test_list_shows_only_unreviewed_ingredients(self):
        self.assertEqual(self.listed(), {"zzcoconut zzmilk", "Zzcoconut"})
        self.assertContains(self.client.get(self.list_url), "New ingredients added for it: Zzcoconut.")

    def test_action_marks_as_reviewed(self):
        self.client.post(self.list_url, {"action": "mark_reviewed", "_selected_action": [self.ingredient.pk]})
        self.assertEqual(self.listed(), {"Zzcoconut"})

    def test_bases_can_be_corrected_while_reviewing(self):
        milk = Ingredient.objects.get(name="zzmilk")
        self.assertContains(self.client.get(self.edit_url), "Bases: zzmilk, Zzcoconut.")
        response = self.client.post(self.edit_url, {"name": "zzcoconut zzmilk", "base": [milk.pk],
                                                    "reviewed": "on", "_continue": "1"}, follow=True)
        self.assertEqual(response.redirect_chain[-1][0], self.edit_url)
        self.assertEqual(list(self.ingredient.base.all()), [milk])
        self.assertEqual(self.listed(), {"Zzcoconut"})
        # clearing every base is kept too
        self.client.post(self.edit_url, {"name": "zzcoconut zzmilk", "reviewed": "on"})
        self.assertEqual(self.ingredient.base.count(), 0)

    def test_note_is_complete_for_an_ingredient_added_in_the_admin(self):
        self.client.post(reverse("admin:foods_ingredient_add"), {"name": "zzalmond zzmilk"})
        added = Ingredient.objects.get(name="zzalmond zzmilk")
        self.assertEqual(added.auto_set, "Bases: zzmilk, Zzalmond. New ingredients added for it: Zzalmond.")
        self.assertEqual(added.base.count(), 2)


class IngredientUndoTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="cook", password="pw12345!")
        self.client.force_login(self.user)
        Ingredient.objects.create(name="zzmilk")

    # add "zzcoconut zzmilk" through the page (which also adds "Zzcoconut"), return it
    def add(self):
        self.response = self.client.post(reverse("foods:ingredient_list"), {"name": "zzcoconut zzmilk"}, follow=True)
        return Ingredient.objects.get(name="zzcoconut zzmilk")

    def undo(self, ingredient):
        return self.client.post(reverse("foods:ingredient_undo", args=[ingredient.pk]), follow=True)

    def names(self):
        return set(Ingredient.objects.values_list("name", flat=True))

    def test_undo_removes_the_base_added_with_it(self):
        ingredient = self.add()
        self.assertContains(self.response, "and its new base &quot;Zzcoconut&quot;.")
        self.assertEqual(self.names(), {"zzmilk", "zzcoconut zzmilk", "Zzcoconut"})
        response = self.undo(ingredient)
        self.assertEqual(self.names(), {"zzmilk"})      # zzmilk was there before, so it stays
        self.assertContains(response, "Undid adding &quot;zzcoconut zzmilk&quot; and &quot;Zzcoconut&quot;.")

    def test_undo_keeps_a_base_used_by_something_else(self):
        ingredient = self.add()
        Ingredient.objects.create(name="zzcoconut flakes")      # gets Zzcoconut as its base
        self.undo(ingredient)
        self.assertEqual(self.names(), {"zzmilk", "Zzcoconut", "zzcoconut flakes"})

    def test_undo_keeps_a_base_someone_flagged(self):
        ingredient = self.add()
        IngredientFlag.objects.create(user=self.user, ingredient=Ingredient.objects.get(name="Zzcoconut"),
                                      flag_type="allergy")
        self.undo(ingredient)
        self.assertEqual(self.names(), {"zzmilk", "Zzcoconut"})

    def test_undo_only_removes_bases_from_the_last_add(self):
        self.add()
        self.client.post(reverse("foods:ingredient_list"), {"name": "zzsalt"})
        self.undo(Ingredient.objects.get(name="zzsalt"))
        self.assertEqual(self.names(), {"zzmilk", "zzcoconut zzmilk", "Zzcoconut"})


class IngredientDeleteUndoTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="cook", password="pw12345!")
        self.client.force_login(self.user)
        self.undo_url = reverse("foods:ingredient_delete_undo")
        self.list_url = reverse("foods:ingredient_list") + "?q=zz"

    def delete(self, ingredient):
        return self.client.post(reverse("foods:ingredient_delete", args=[ingredient.pk]),
                                {"next": self.list_url}, follow=True)

    def test_undo_button_is_shown_after_deleting_from_a_search(self):
        response = self.delete(Ingredient.objects.create(name="zznutella"))
        self.assertContains(response, "Deleted ingredient &quot;zznutella&quot;.")
        self.assertContains(response, f'action="{self.undo_url}"')
        response = self.client.post(self.undo_url, {"next": self.list_url}, follow=True)
        self.assertEqual([i.name for i in response.context["page_obj"]], ["zznutella"])

    def test_undo_restores_everything_linked_to_the_ingredient(self):
        other = User.objects.create_user(username="other", password="pw12345!")
        category = IngredientCategory.objects.create(name="zz category")
        unit = Unit.objects.filter(dim=Unit.VOLUME).first() or Unit.objects.create(
            code="cup", label="cup", dim=Unit.VOLUME, base=240)
        milk = Ingredient.objects.create(name="zzmilk")
        cheese = Ingredient.objects.create(name="zzmilk cheese")        # has zzmilk as its base
        category.ingredients.add(milk)
        IngredientWeight.objects.create(ingredient=milk, unit=unit, grams=245)
        IngredientFlag.objects.create(user=self.user, ingredient=milk, flag_type="allergy")
        IngredientFlag.objects.create(user=other, ingredient=milk, flag_type="dislike", source="category")
        # flagged by category, then unticked by hand: the restore must not flag it again
        CategoryFlag.objects.create(user=other, category=category, flag_type="restriction")

        def state():
            i = Ingredient.objects.get(name="zzmilk")
            return (i.pk, i.auto_set, i.created_at, i.reviewed, set(i.base.all()), set(i.used_in.all()),
                    set(i.categories.all()), set(i.weights.values_list("unit", "grams")),
                    set(i.flags.values_list("user", "flag_type", "source")))
        before = state()
        self.delete(milk)
        self.assertFalse(Ingredient.objects.filter(name="zzmilk").exists())
        self.assertEqual(cheese.base.count(), 0)
        self.client.post(self.undo_url)
        self.assertEqual(state(), before)

    def test_undo_works_once_and_not_when_the_name_is_taken(self):
        self.delete(Ingredient.objects.create(name="zznutella"))
        Ingredient.objects.create(name="Zznutella")
        self.assertContains(self.client.post(self.undo_url, follow=True), "already back in the ingredient list")
        self.assertEqual(Ingredient.objects.filter(name__iexact="zznutella").count(), 1)
        self.assertContains(self.client.post(self.undo_url, follow=True), "can no longer be undone")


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
    @patch("foods.views.imported.refresh_original")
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
    @patch("api.views.search_recipes")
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
    @patch("api.recipe_api._get")
    def test_logged_out_search_sends_no_api_request(self, mock_http):
        response = self.client.get(reverse("foods:recipe_import"),
                                   {"q": "tacos", "ingredients": "beef"})

        # should redirect to login
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("accounts:login")))

        mock_http.assert_not_called() # _get (from api/recipe_api) should not be called



class ApiImportLoggedOutTests(TestCase):

    # url: recipe_create with import=123 reference meaning this view came from the recipe_import view
    def setUp(self):
        self.url = reverse("foods:recipe_create") + "?import=123"


    @patch("api.views.get_recipe")
    def test_logged_out_cannot_open_import_form(self, mock_get):
        # GET request as if they are typing it in the URL manually
        response = self.client.get(self.url)

        # redirect no login session to login
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("accounts:login")))

        mock_get.assert_not_called()    # get_recipe (from api/views) not called
        self.assertFalse(RecipeImported.objects.exists())   # clean database, there should not be any data


    @patch("api.views.get_recipe")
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

        mock_get.assert_not_called()    # get_recipe (from api/views) not called
        self.assertFalse(RecipeImported.objects.exists())   # clean database, nothing should be there
        self.assertFalse(Recipe.objects.exists())   # same for Recipe entries
