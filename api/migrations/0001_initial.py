# RecipeImported moved here from "foods". The table already exists
# (renamed in foods/0030), so this only records the model in migration state.

from django.db import migrations, models


def move_content_type(apps, schema_editor):
    # keep admin history and permissions pointing at the moved model
    ContentType = apps.get_model('contenttypes', 'ContentType')
    if not ContentType.objects.filter(app_label='api', model='recipeimported').exists():
        ContentType.objects.filter(app_label='foods', model='recipeimported').update(app_label='api')


def restore_content_type(apps, schema_editor):
    ContentType = apps.get_model('contenttypes', 'ContentType')
    if not ContentType.objects.filter(app_label='foods', model='recipeimported').exists():
        ContentType.objects.filter(app_label='api', model='recipeimported').update(app_label='foods')


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('contenttypes', '0002_remove_content_type_name'),
        ('foods', '0030_move_recipeimported_table'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.CreateModel(
                    name='RecipeImported',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('source_name', models.CharField(max_length=100)),
                        ('source_ref', models.CharField(max_length=50)),
                        ('name', models.CharField(max_length=150)),
                        ('data', models.JSONField()),
                        ('fetched_at', models.DateTimeField(auto_now_add=True)),
                    ],
                    options={
                        'ordering': ['name'],
                        'constraints': [models.UniqueConstraint(fields=('source_name', 'source_ref'), name='unique_original_per_source')],
                    },
                ),
            ],
        ),
        migrations.RunPython(move_content_type, restore_content_type),
    ]
