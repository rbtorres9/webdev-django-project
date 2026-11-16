from django.db import models
from django.conf import settings
from django.utils import timezone

# local store of original API recipes
class RecipeOriginal(models.Model):
    source_name = models.CharField(max_length=100)       # "recipeapi.io"
    source_ref = models.CharField(max_length=50)         # id on that API
    name = models.CharField(max_length=150)              # copied out of data, for local search
    data = models.JSONField()                            # raw API recipe, same shape the API returns
    fetched_at = models.DateTimeField(auto_now_add=True)

    listed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                  on_delete=models.SET_NULL, related_name="originals_listed")
    listed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["source_name", "source_ref"], name="unique_original_per_source"),
        ]

    def __str__(self):
        return f"{self.name} ({self.source_name} #{self.source_ref})"

    def list_for(self, user):
        self.listed_by = user
        self.listed_at = timezone.now()
        self.save(update_fields=["listed_by", "listed_at"])
