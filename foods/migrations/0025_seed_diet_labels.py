from django.db import migrations

LABELS = [
    # key, name, blocked categories, exception words
    ("dairy_free", "Dairy free", ["dairy"], []),
    ("sugar_free", "Sugar free", ["sweetener"],
     ["splenda", "stevia", "sucralose", "erythritol", "monk fruit",
      "xylitol", "aspartame", "saccharin", "allulose"]),
    ("egg_free", "Egg free", ["egg"], []),
    ("nut_free", "Nut free", ["nut"], []),
    ("vegetarian", "Vegetarian", ["meat", "poultry", "seafood", "fish"], []),
    ("vegan", "Vegan", ["meat", "poultry", "seafood", "fish", "dairy", "egg"], []),
]


def seed(apps, schema_editor):
    DietLabel = apps.get_model("foods", "DietLabel")
    DietLabelException = apps.get_model("foods", "DietLabelException")
    IngredientCategory = apps.get_model("foods", "IngredientCategory")

    for order, (key, name, categories, words) in enumerate(LABELS):
        label, _ = DietLabel.objects.get_or_create(key=key, defaults={"name": name, "order": order})
        for category_name in categories:
            category = (IngredientCategory.objects.filter(name__iexact=category_name).first()
                        or IngredientCategory.objects.create(name=category_name))
            label.blocked_categories.add(category)
        for word in words:
            DietLabelException.objects.get_or_create(label=label, word=word)


def unseed(apps, schema_editor):
    apps.get_model("foods", "DietLabel").objects.filter(key__in=[row[0] for row in LABELS]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('foods', '0024_dietlabel_dietlabelexception'),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]
