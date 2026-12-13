# views split by area; urls.py keeps using views.<name>
from .units import unit_add
from .ingredients import (ingredient_list, category_list, ingredient_delete, ingredient_delete_undo, ingredient_undo,
                          ingredient_flag_toggle, category_flag_toggle)
from .recipes import recipe_list, recipe_detail, recipe_create, recipe_edit, recipe_delete
from .imported import imported_list, recipe_imported, imported_add, imported_refresh
