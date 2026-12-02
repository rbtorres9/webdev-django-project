from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('foods', '0021_rename_preparation_recipeingredient_texture'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.DeleteModel(name='CategoryFlag'),
                migrations.DeleteModel(name='IngredientFlag'),
            ],
            database_operations=[],
        ),
    ]