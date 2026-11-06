from django.db import models
from django.contrib.auth.models import AbstractUser

# Create your models here.
class User(AbstractUser):

    @property
    def recipes_added(self):
        return self.recipes_created.count()