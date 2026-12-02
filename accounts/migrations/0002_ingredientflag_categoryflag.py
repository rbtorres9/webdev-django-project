from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion

FLAG_TYPES = [('allergy', 'Allergy'), ('restriction', 'Restriction'), ('dislike', 'Dislike')]


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0001_initial'),
        ('foods', '0022_move_flags_to_accounts'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.CreateModel(
                    name='IngredientFlag',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('flag_type', models.CharField(choices=FLAG_TYPES, max_length=12)),
                        ('source', models.CharField(choices=[('user', 'Set by user'), ('category', 'From category')], default='user', max_length=8)),
                        ('created', models.DateTimeField(auto_now_add=True)),
                        ('ingredient', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='flags', to='foods.ingredient')),
                        ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='ingredient_flags', to=settings.AUTH_USER_MODEL)),
                    ],
                    options={
                        'db_table': 'foods_ingredientflag',
                        'ordering': ['flag_type'],
                        'constraints': [models.UniqueConstraint(fields=('user', 'ingredient', 'flag_type'), name='unique_user_ingredient_flag')],
                    },
                ),
                migrations.CreateModel(
                    name='CategoryFlag',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('flag_type', models.CharField(choices=FLAG_TYPES, max_length=12)),
                        ('created', models.DateTimeField(auto_now_add=True)),
                        ('category', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='flags', to='foods.ingredientcategory')),
                        ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='category_flags', to=settings.AUTH_USER_MODEL)),
                    ],
                    options={
                        'db_table': 'foods_categoryflag',
                        'ordering': ['flag_type'],
                        'constraints': [models.UniqueConstraint(fields=('user', 'category', 'flag_type'), name='unique_user_category_flag')],
                    },
                ),
            ],
            database_operations=[],
        ),
    ]