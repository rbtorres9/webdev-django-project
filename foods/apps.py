from django.apps import AppConfig
from django.db.models.signals import post_migrate


class FoodsConfig(AppConfig):
    name = 'foods'

    def ready(self):
        from .word_lists import import_after_migrate
        post_migrate.connect(import_after_migrate, sender=self)
