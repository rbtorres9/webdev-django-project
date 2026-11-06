# Web Development Django Project
## CSCE A490 Web Development
Fall 2026

### Project Idea 2
#### Dietary/Nutrition Management App
##### Purpose
  - Generate meal alternative options for specific diet goals or management, and promote health-conscious meal prep and overall wellness
##### Intended Users 
  - Any users who want to work on specific wellness goals and users with specific "food-sensitive" health conditions (e.g. diabetic) to make desired foods/meals possible and enjoyable.
##### Core Actions
  - User Input Field that would contain meal name, draw its recipe ingredients from the backend, then output results for potential ingredient alternatives if possible, or a scaled-down portion suggestion if not.
  - Simple weekly meal planner
  - Potentially a daily calorie logger
##### Stored Data
  - User profile that may include food-sensitive health conditions (e.g. diabetic), and dietary goal (e.g. target weight loss)
  - Stores approved/working meal ingredient alternatives for easy fetching
  - Log food/meal history
  - Food recipe APIs potentially could be utilized


### Project Check In 01

#### Changelog
   - Initialised django project: 'config' folder containing global project configurations (mostly on settings.py and urls.py)
   - Initialised 'foods' app: containing models Recipes and Ingredients for now
   - Recipe Model contains a many-to-many relation field for Ingredients
   - Ingredients Model contains only name for now
   - Implemented basic HTML/CSS/JS: organised some files from the base files/layout into separate ones for each page and/or function
   - Base HTML view contains tabs for Recipe and Ingredients, each listing corresponding categories. Confirmed pulling data from database thru /admin dashboard
   - Implemented some navigation rules: redirect page to /foods/recipes/
   - Implemented form functions with JS and some backend checks: ingredients can be added thru Recipe Add Form, but does not apply the changes to database until Save is pressed.
   - Layouted Ingredient List Search form to properly manage the display at "/foods/ingredients/q=<item>" in the URL. Empty query does nothing, and both no results and matched results have the 'back to all ingredients' link

#### To Be Added/Fixed
  - Modify button for Recipe
  - Amounts/Quantity field for each Ingredients (e.g. Ingredient: Salt - 5 grams)
  - Toggle for measurement conversion (grams <-> tsp, oz <-> cups, etc)

##### Notes
  - .env file ignored from commit (no .env file at the moment anyway)
  - db.sqlite3 ignored. New data needed for testing


### Project Check In 02

#### Changelog
  - Unit Conversion: US/Metric toggle, Unit Conversion drop-down selection, Servings Scaling number input field
  - Implemented helper function that converts json format inputs to a clean view for HTML parsing, under utils.py. This is to set up future API source inputs for recipes.
  - Implemented flags for allergies, restrictions, dislikes, etc (potentially could add more later). Toggles apply to recipe views as warnings.
  - Implemented login behaviour. Wrapped add/edit/delete components to require login. Wrapped flagging features as well, as it is a feature for logged in users.


#### To Be Added/Fixed
  - Working User/Account model so that features such as ingredient flagging and unit measurements preferences are stored per user.
  - Implement an ingredient substitute for flagged recipes
  - Implement a recipe suggestion when viewing recipes that are virtually undoable (i.e. cannot substitute eggs with anything else for Omelette, as it is the main defining ingredient)

###### Notes
  - As database is not committed, sample entry provided in recipe_test.txt. Sample json data structure provided below. 
  - Pasting a list of string (following instructions: ["...", "...", ...] according to json format) will auto convert to numbered list after save (applies to admin panel too). Text wrapped with ("") also converts to remove the symbol, to follow overall json format conversion.



### Project Check In 03

#### Changelog
  - Added custom User model through extending django.contrib.auth.models User via AbstractUser
    - for user auth behaviours, used get_user_model() to obtain auth credentials, as on settings.py AUTH_USER_MODEL is now pointing to the custom-defined User from accounts/models.py
  - Flags are now per user, with POST method sent to the server on toggle (thru ingredient_flag.js)
  - Search component implemented with responsive text input. Triggers search filter as user types.
  - Implemented "Import from API" and "Export as JSON" functionalities. This eases up test development for APIs and other backend functions.
    - .env file will be provided on submission note, specifically for the recipe api key. Current API source tested and imported: recipeapi.io
  - Included Source field on Recipe model that will be utilised for linking user modified recipe details
  - User page available thru /user/`<username>`. Currently only has the recipe_created counter and link to recipes imported/created by the user.


#### To Be Added/Fixed
  - Implement an ingredient substitute for flagged recipes
  - Implement a recipe suggestion when viewing recipes that are virtually undoable (i.e. cannot substitute eggs with anything else for Omelette, as it is the main defining ingredient)
  - Implement a "fork" feature where users can modify and create their own version of an existing recipe

###### Notes
  - .env file will be provided on submission note, specifically for the recipe api key. Current API source tested and imported: recipeapi.io
