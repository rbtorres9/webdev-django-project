# RecipeImported moves to the "api" app. Step 3 of 3: point Recipe.original
# at api.RecipeImported, then drop the old model from foods' migration state
# (its table now belongs to api, so nothing is deleted from the database).

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0001_initial'),
        ('foods', '0030_move_recipeimported_table'),
    ]

    operations = [
        migrations.AlterField(
            model_name='recipe',
            name='original',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='recipes', to='api.recipeimported'),
        ),
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.DeleteModel(name='RecipeImported'),
            ],
        ),
    ]
