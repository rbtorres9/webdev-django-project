from django.db import models

# local store of original API recipes
class RecipeImported(models.Model):
    source_name = models.CharField(max_length=100)       # "recipeapi.io"
    source_ref = models.CharField(max_length=50)         # id on that API
    name = models.CharField(max_length=150)              # copied out of data, for local search
    data = models.JSONField()                            # raw API recipe, same shape the API returns
    fetched_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["source_name", "source_ref"], name="unique_original_per_source"),
        ]

    def __str__(self):
        return f"{self.name} ({self.source_name} #{self.source_ref})"

