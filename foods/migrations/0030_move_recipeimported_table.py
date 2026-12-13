# RecipeImported moves to the "api" app. Step 1 of 3: rename its table only
# (foods_recipeimported -> api_recipeimported); rows are kept as-is.
# Step 2 is api/0001_initial, step 3 is foods/0031.

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('foods', '0029_remove_unit_created_at_recipe_created_at'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.AlterModelTable(name='RecipeImported', table='api_recipeimported'),
            ],
        ),
    ]
