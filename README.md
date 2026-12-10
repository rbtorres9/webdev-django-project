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
- Views contain several helpers to implement page navigation behaviours (e.g. pagination), data handling logics (e.g. `_copy_initial` for pre-filling forms) and HTTP request guards (e.g. `@Require_POST unit_add` with `is_authenticated` checks)
- Models implement inner classes for classification/labels (e.g. `class MealType` in `Recipe`) and defined lists (e.g. `CLASSIFICATIONS` in `Recipe`)
- API components and methods are separated through a subfolder `recipe_apis`. API related models and views are then placed here.
- File-handing and JSON data processing related functions are placed inside `special_utils` subfolder
- `utils.py` still contains the functions to parse API/JSON data to our local forms. It also contains parsing helpers for special characters such as fractions.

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
        - ['Imported from API', 'Customised', 'User Entry']: Recipe Classifications. puts URL query `?hide=<classification>`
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
        - Delete Option at the right side of each entries
        - Undo Option inline in response notification box
    - Search box for search ingredients
    - In-line '▼' button that shows a dropdown menu: 
        - "Show Ingredient Categories": directs to `foods/ingredits/categories` -- categories_list view, same user flag features but for categories.
        - "+ New Ingredient": Pop-up dialog box

#### Accounts and User views: 
- `/accounts/login/`, `/accounts/register`, 
- `/accounts/settings`: User can change first_name, last_name, email, password
- `/user/<username>`: five stat cards, routes to their corresponding views
  - Recipes Imported, Recipe Customised, Recipes Created, Saved Lists, Tried Recipes
- `/user/<username>/saved`: user's saved_lists "Saved lists by \<username\>"
  - List lines: list name, list's recipe count inside
- `/dashboard`
  - Activity: New Recipe added by users across the site
  - Tried Recipes: Recipe Top, Ranking based on "tried" counter
  - List Explorer: Search list by name, box below shows Newest lists added by default

## Key Production Desings and Decisions
- **Special Utils (`foods/special_utils`)** that handles API data, for things such as processing and local portability (`json_views.py`, `recipe_to_json.py`). Used to have an Export JSON function to easily test API import functionality (dropped as it is not a functional requirement for a user-story standpoint), but such function could be utilised for an idea like sharing list/recipes data easily between users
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