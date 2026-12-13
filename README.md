# Web Development Django Project
## CSCE A490 Web Development
Fall 2026

# Final Project Deliverable 
## Simple Recipe Database
### Purpose
  - A Recipe Database that allows flexible Recipe look-up with API integration, Recipe Customisation to allow users to customise their own version that meets their dietary needs or food preferences. 
### Intended Users 
  - Any users who want to explore interesting recipes and users with specific "food-sensitive" health conditions (e.g. diabetic) or food preferences to make desired foods/meals possible and enjoyable.
### Core Actions
  - **Recipe Tab** 
    - List of Recipes available in the current database
    - Helper filters and flexible search bar
    - Quick Recipe filter tags (dairy free, sugar free, etc)
  - **Add Recipes through an API**, import unedited (treated as 'originals') or customise recipe details before adding
  - **Flexible Add ingredients options**: add details such as texture (melted, chopped, ...), unit type (Mass/Volume/Count), Units (both metric and imperial (US)), tbsp/tsp/cup applying to both unit types, and add unit description available to end-users
  - **Recipe Details View**: 
    - Flexible Unit Conversion options (Metric/US) and inline scaling (oz -> cup) 
    - Ingredient Flagging according to User's set flags (allergy/restriction/dislike) that serves as easy hints on what they could customise on recipe 
    - Other related recipe suggestions
  - **Profile page**
    - Provides Recipe counter cards to show how many Recipes the user has created/imported/customised and list them
    - Stores the user's saved lists with custom names (e.g. Cheesy meals, Desserts Catalog, etc)
    - "Manage Food Flags" (owner only): lists the user's enabled category and ingredient flags; untick and Save to remove them
  - **A simple User Dashboard**
    - Activity bar: New recipes added by users across the site
    - Tried Recipes bar: Ranking of Recipes based on the count of users who tried the recipe
    - List Explorer: Search available lists in the databases created by other users
### Stored Data
  - **User**: name, username, recipes created/imported/customised, user set food flags (allergy, restriction, dislikes)
  - **Recipe**: imported from API -> also stores the original, JSON-structured copy for a local-api fetch behaviour and caching; User Entry denotes Recipes written by hand and saved (with available source URL field); and Customised Recipes whenever a user saves a Recipe from "Customise this Recipe" AND when they actually make any changes.
  - **Named Recipe List** creatable by users
  - **"Tried this recipe"** feature -> stored as a counter for Recipe "Popularity" feature


## Dependencies
- A recipeapi.io API key: put in RECIPE_API_KEY in .env 
- db.sqlite3 uncommitted. Fresh copies would require manual adding the entries and reimport of the recipes from API (this will be submitted along with the final submission for ease of test)

### Quick Start
1. **Clone the repository:** `git clone https://github.com/rbtorres9/webdev-django-project.git`
2. **Set up virtual environment:** `python -m venv .venv`
  - On windows: 
    - Powershell (VSCode Default): `.venv\Scripts\Activate.ps1`
    - Cmd: `.venv\Scripts\activate.bat`
  - On Linux (Bash):
    - `source .venv/bin/activate`
3. **Install required packages:** `python -m pip install requirements.txt`
4. **First Initialisation of Migration:** `python manage.py makemigrations`, `python manage.py migrate`
5. **Create superuser:** `python manage.py createsuperuser`
6. **Run the server:** `python manage.py runserver`

## Project Layout - Quick Overview

`accounts/`
- Contains User model and related information
- User-set configs such as Ingredient/Category flags (allergy, restriction, dislikes), SavedLists, and RecipeTried
- Views contains the login/logout/register endpoints, profile settings, recipe counters, saved lists, and dashboard

`foods/`
- Contains Recipe, Ingredient, and its related models (RecipeIngredient, IngredientCategory, IngredientWeight), Unit, and DietLabel
- `models/` and `views/` are packages split by area, re-exported from their `__init__.py` so imports like `from foods.models import Recipe` and `views.recipe_list` in `urls.py` are unchanged
  - `models/`: `ingredients.py` (Ingredient, IngredientCategory, IngredientWeight), `recipes.py` (Recipe, RecipeIngredient), `classifications.py` (Unit, DietLabel, DietLabelException, NameWord, DishWord)
  - `views/`: `ingredients.py`, `recipes.py`, `suggestions.py` (alternatives and swaps on recipe_detail), `imported.py` (stored API originals), `units.py`, `_helpers.py` (pagination, redirects, shared queries)
- Views contain several helpers to implement page navigation behaviours (e.g. pagination), data handling logics (e.g. `_copy_initial` for pre-filling forms) and HTTP request guards (e.g. `@Require_POST unit_add` with `is_authenticated` checks)
- New ingredients get their base ingredients automatically from their name (`Ingredient.set_auto_bases`, run by a `post_save` signal); existing ingredients aren't changed
  - every existing ingredient whose whole name appears word-for-word becomes a base ("Beef bone" -> Beef, "Coconut milk" -> Coconut, Milk). Plurals and case are ignored; hyphenated words stay whole
  - words in front of the main ingredient that aren't ingredients yet are added as new ones ("Peanut butter" with Butter known adds Peanut). Words after it ("Chicken **breast**") and preparation/colour/size/origin words (`NameWord` rows of kind "Preparation": ground, red, thai, sugar-free, ...) are never added
  - variety/breed/style words (`NameWord` rows of kind "Variety": jasmine, kidney, wagyu, cheddar, yukon gold, cherry, ...) are never added either ("Jasmine rice" -> Rice only), but a variety word on its own still names an ingredient ("Wagyu" is lowest-level)
  - **checking them:** the admin's "New ingredients to review" page lists every ingredient not yet marked `reviewed`, newest first, with its bases, categories and a saved note of what was set automatically (`Ingredient.auto_set`). Correct the name or bases there, then tick Reviewed (or use the "Mark selected ingredients as reviewed" action)
  - the starting words are in `foods/data/name_words.csv` (`word,kind`, kind is `prep` or `variety`). `import_name_words` (`foods/word_lists.py`) runs after every `python manage.py migrate` and adds the words the database doesn't have yet
  - words can also be added or changed in the admin ("Name words"). The import never overwrites those changes, but a word deleted there comes back on the next `migrate` unless it's removed from the CSV too. Words added in the admin aren't written to the CSV
  - an ingredient that is its own base (Beef -> Beef) is a lowest-level ingredient (`Ingredient.is_lowest_level`); single-word ingredients and the ones added above start out this way
- `DishWord` rows say which ingredient words make a dish ("pie" -> pie, pastry, crust). On recipe pages, a flagged ingredient that makes the dish in the title ("Pie dough" in "Apple Pie") gets same-type recipes instead of swaps. The starting pairs are in `foods/data/dish_words.csv` (`dish,word`), loaded on `migrate` and editable in the admin the same way as the name words
- Models implement inner classes for classification/labels (e.g. `class MealType` in `Recipe`) and defined lists (e.g. `CLASSIFICATIONS` in `Recipe`)
- `utils.py` contains the functions to parse API/JSON data to our local forms, parsing helpers for special characters such as fractions, and the recipe JSON export (`recipes_to_json`, `recipe_export`).

`api/`
- Separate app for external recipe API components (moved out of `foods/recipe_apis`)
- `models.py` holds `RecipeImported`, the local store of original API recipes (`Recipe.original` points here)
- `local_api.py` checks the local store first, then falls back to the remote API; `recipe_api.py` is the recipeapi.io client and `views.py` holds its views
- Its URL (`recipes/import/`) is still routed in `foods/urls.py`, so the `foods:recipe_import` name is unchanged

`templates/`, `static/css`, `static/js`
- Each Django app gets its own template subfolder (`templates/accounts`, `templates/foods`)
- `templates/includes`, `templates/errors` treated as base template components. `templates/registration` also treated as base components despite being part of `accounts` url endpoints.
- static subfolders share the global and page-specific CSS and JS elements. JS scripts are properly named to emphasise their purposes easier and where they are used.

### User-facing Web App Views and Routes

#### Global
- Navigation bar
  - in Right side: Logged in as: `<username>`. It is a hover button. When clicked, show a dropdown menu:
    - Profile -> `/user/<username>`
    - Settings -> `/accounts/settings`
    - Logout
  - only shows "Log in" when not `is_authenticated`
- Response message/notification box that appears when a CRUD action is performed in the site, always appears on top of the page body

#### Recipe views
-  `/foods/recipes`: **recipe_list**
    - Filters:
        - ['Imported from API', 'Customised', 'User Entry']: Recipe Classifications, plus a "Show all" chip at the end. puts URL query `?show=<classification>` (repeatable)
          - "Show all" is on by default (no `?show`) with every chip lit; turning it off turns every chip off (`?show=none`, empty list)
          - With "Show all" on, clicking a chip shows only that classification; further clicks add/remove classifications, and picking all of them turns "Show all" back on
        - ['Dairy free', 'sugar free', ...]: DietLabel. puts URL query `?label=<diet_label>`
    - Two query boxes: 
        - Left: Search recipes or ingredients
        - Right: exclude ingredient(s)
        - Press 'Search' button -> puts URL query `/?q=<search>&exclude=<ing_exclude>`
    - Pagination (10, 20=default, 50, 100)
    - In-line '▼' button that shows a dropdown menu: 
        - "+ Add Recipe": sends to `foods/recipes/new`
        - "Export JSON": downloads the json file for the current recipe_list
        - "Imported Recipes": sends to `foods/recipes/imported` -- list of saved original recipes from the "Import from API" feature (directly saves import data when 'Import' is pressed)
- `/foods/recipes/<recipe_id>`: **recipe_detail**
  - Recipe Name · MealType (dessert, breakfast, main, ...)
  - "+ Save": pops up "Save to list" form, new list can be created, but nothing is saved until "Save button" is pressed.
  - "★ I tried this" toggle button (POST/DELETE requests), adds to user's "Tried" counter
  - Recipe Classification like (Imported from API ? View imported copy; Source; Added by: \<username\>)
  - "Customise" line: goes to `/foods/recipe/new/?import=<recipe_id>`
  - Description Section: Serves [\<i\>] uses default serving as was original import, or manual input on create. Changing this value scales below ingredient amounts
  - Ingredients Section: 
    - Alert Bars:
      - "This recipe contains flagged ingredients: `<ing>` `<flag_type>`"
      - "Try instead: \<li\> recipe in RELATED_CATEGORIES (beef, chicken, ...) && curr_recipe.MealType
      - "Swap an ingredient: \<li\> `<ing>` -> `<ing_list.filter(ing.category)>` -- Show other ingredients under the same category (e.g. Sweetener: honey, splenda, ...)
      - "\<ingredient\> is what makes this recipe, so it can't be swapped. Other \<MealType\> recipes: \<li\> Recipes ...
    - [ Units ● Original ○ Metric ○ US ] [ Reset to Original] : Original radio button set by default
      - Original follows what are set in original copy, blocks the dropdown buttons for units
      - Metric/US unblocks them, and scales/converts the ingredient amounts values according to set Unit
      - flag "chips" in line to see what ingredients are flagged, and via what ingredient base or category if the flags are set from there (e.g. Ground beef (Dislike) (via Beef)) 
      - Optional hint inline in ingredients

- `/foods/recipes/new`: **recipe_create**
  - prefilled if route contains `/?import=<recipe_id>`
  - Ingredient input fields:
    - Ingredient (name), Texture (melted, chopped...), Quantity, Unit Type (Mass/Volume/Count), Unit (metric/US according to Unit Type field), Optional checkbox, remove checkbox
    - [+ Add ingredient] button: clicking this adds an empty ingredient line in the form above.
    - "▶ Unit Missing? Add one": Shows a field for add_unit, with user defined 1 unit = \<amount\> (g or mL, based on 'Type' selection); Metric/US Radio button; [Add Unit]
    - Nothing is saved until the Save button at the bottom of the form page.
- `foods/recipes/import`: **recipe_import**
  - [Search recipes by name][Ingredients]
    - both are include in query
  - List matching recipes from recipeapi.io, inline hints (saved locally, in your list) these appears on top first
  - Applies pagination: 10 from API (unchangeable, since increasing this counts on API's monthly usage limit), locally saved just adds on top of them in the current list page view.
  - 'Customise' -> `foods/recipes/new/?import=<id>`. Changing anything in this form and pressing Save labels the recipe as 'Customised' else 'Original, Imported from API'


#### Ingredient views 
- `/foods/ingredients`: **ingredient_list**
    - Lists the `Ingredient` entries from the database
    - User flags (allergy, restriction, dislike) for ingredients are interactable here, through a toggle that sends POST request via JS async handlers
    - For accidental Adds: 
        - Delete Option at the right side of each entries (disabled with "Used in N recipes" while a recipe uses the ingredient)
        - Undo Option inline in response notification box. It also removes a base ingredient that was added along with it ("Coconut" for "Coconut milk"), unless something else uses that base by then
        - Deleting an ingredient also offers Undo, which restores it with its bases, categories, weights and flags (the last delete only)
    - Search box for search ingredients
    - In-line '▼' button that shows a dropdown menu: 
        - "Show Ingredient Categories": directs to `foods/ingredits/categories` -- categories_list view, same user flag features but for categories.
        - "+ New Ingredient": Pop-up dialog box. Category (dropdown) and base ingredients (type and pick from suggestions, several allowed; names that aren't ingredients yet are added as new ones) are optional; without a base it's set automatically from the name, as described under `foods/`

#### Accounts and User views: 
- `/accounts/login/`, `/accounts/register`, 
- `/accounts/settings`: User can change first_name, last_name, email, password
- `/user/<username>`: five stat cards, routes to their corresponding views
  - Recipes Imported, Recipe Customised, Recipes Created, Saved Lists, Tried Recipes
  - "Manage Food Flags" link under the username, shown only on the user's own profile
- `/user/<username>/flags`: **user_flags**, Manage Food Flags (owner only, others get 404)
  - Two tables (Categories, Ingredients) listing only enabled flags; unticked flags are struck through and turned off when "Save" is pressed
  - Save only turns off flags that were on the page: flags added in another tab since it was opened are kept
  - After Save the message bar says "Removed N flags." with an **Undo** button (`accounts:user_flags_undo`) that restores exactly what was removed, including category-synced ingredient flags
  - Saving an unticked category flag also removes the ingredient flags it synced, unless those ingredient boxes were left ticked; synced ingredient flags show "(via \<category\>)"
  - Hint links to the Ingredients page for adding more flags
- `/user/<username>/saved`: user's saved_lists "Saved lists by \<username\>"
  - List lines: list name, list's recipe count inside
- `/dashboard`
  - Activity: New Recipe added by users across the site
  - Tried Recipes: Recipe Top, Ranking based on "tried" counter
  - List Explorer: Search list by name, box below shows Newest lists added by default

## Key Production Desings and Decisions
- **Utils (`foods/utils.py`)** that handles API data, for things such as processing and local portability (`recipes_to_json`, `recipe_export`). Used to have an Export JSON function to easily test API import functionality (dropped as it is not a functional requirement for a user-story standpoint), but such function could be utilised for an idea like sharing list/recipes data easily between users
- **API Components**: Separated from the `foods/` app as a subfolder with its own and relevant methods, views, and models. The main idea was to separate the whole API feature and allow for flexible implementation such as adding more API sources, ingredient/product databases APIs (this was actually planned with an API key from USDA already, but unimplemented in the current project state)
- **Templates in the base folder**: initial idea and implementation was base files (`base.html`, static css and js files that are shared across the web app) might be cleaner laid out if they are in the base directory (outside 'apps'), and templates for each features are on their appropriate apps folder (e.g. `recipe_list` itself should be in `foods`, etc). This introduced navigation problems (through the codes and templates) in development. Everything is moved into the base directory's templates folder now, which made it easier to track templates for modifications.
- **Web interactions**: balances the use of JS (for handling requests while remaining on the page e.g. flag toggles, pop-up boxes), and the use of inner classes and lists in models and views fields (e.g for handling search queries and popup submissions)
- **Adding "Categorical"/"Selection" data**: *((e.g. Units, IngredientCategory (dairy, meat, sweetener, etc), DietLabels, etc)* the realised design decision is that if a table field is expandable (and if it's used for more than ordering/filtering), **make it a class Model** instead of creating an inner class inside models (e.g. `class Type: [ALLERGY, RESTRICTION, DISLIKE]` inside `IngredientFlag` model) or a defined list choices (e.g. `CLASSIFICATIONS = ['imported', 'customised', 'user']` in `Recipe` model), since these are hardcoded.


### Some Known Limitation/Test Cases
- Ingredient Base needs to be manually set (e.g. "beef bone" should have a base "beef")
  - Django ORM to test:
```
python manage.py shell
>>>
from foods.models import Ingredient
Ingredient.objects.filter(base__isnull=True).count()
# check which ingredients don't have "beef" set as their base ingredient
Ingredient.objects.filter(base__isnull=True, name__icontains="beef") 
# show name and base_name pair of each Ingredient that has "beef" in their name
Ingredient.objects.filter(base__name__icontains="beef").values_list("name", "base__name")

# to add them:
b = Ingredient.objects.get(name__iexact="beef")
targets = Ingredient.objects.filter(base__isnull=True, name__icontains="beef")
for i in targets:
  i.base.add(b)

Ingredient.objects.filter(base__isnull=True, name__icontains="beef")  # should be empty now
Ingredient.objects.filter(base__name__icontains="beef").values_list("name", "base__name") # should have
                                                                                          # beef on base now
```
Potential Solution: implement an algorithm to automatically assign ingredients with ingredient base when the base ingredient appears on their name (future fix)
- Better decision logic/algorithm for assigning categories in ingredients (e.g. handling 'tomato' as 'fruit' or 'vegetable' logic)
- Test Cases in each app's `test.py` are available, mainly for form validation and simple data cleaning such as 'case-insensitivity' and 'clean excessive blank spaces'

### AI Use Disclosure
AI (LLM prompts, Claude) used for consultation on project structure, implementation, and error debugging. AI-generated code snippets are used for the last few features implemented. However, design, functionality, and component ideas and implementation remain my ownership.