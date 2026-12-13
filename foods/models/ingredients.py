from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.functions import Lower
from django.db.models import Q
from django.db.models.signals import m2m_changed, post_save
from django.dispatch import receiver

from accounts.models import CategoryFlag

from ..utils import name_words, is_prep_word, is_variety_word
from .classifications import NameWord, Unit


class IngredientCategory(models.Model):
    name = models.CharField(max_length=50)
    ingredients = models.ManyToManyField("Ingredient", blank=True, related_name="categories")


    class Meta:
        ordering = ["name"]
        verbose_name_plural = "ingredient categories"
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="unique_ingredient_category_ci",
                violation_error_message="This category already exists.",
            )
        ]

    def __str__(self):
        return self.name

    # categories that can stand in for each other when swapping an ingredient
    RELATED_CATEGORIES = (
        {"meat", "poultry", "seafood", "fish"},
    )

    # {"meat"} -> {"meat", "poultry", "seafood", "fish"}; names not in a group stay as they are
    @classmethod
    def related_names(cls, names):
        names = {name.lower() for name in names}
        related = set(names)
        for group in cls.RELATED_CATEGORIES:
            if names & group:
                related |= group
        return related

    # a helper that tidies the API string (removes extra spaces, lowercases it), 
    # then returns the matching category or creates one. It returns None when the label is empty.
    @classmethod
    def from_label(cls, label):
        label = " ".join((label or "").split()).lower()
        if not label:
            return None
        return cls.objects.filter(name__iexact=label).first() or cls.objects.create(name=label)


class Ingredient(models.Model):
    name = models.CharField(max_length=100)

    # base = the ingredient a larger ingredient contains
    # e.g. coconut ice cream contains coconut, milk, etc
    base = models.ManyToManyField("self", symmetrical=False, blank=True, related_name="used_in")

    # for checking new ingredients in the admin ("New ingredients to review")
    created_at = models.DateTimeField("added", auto_now_add=True, null=True, blank=True)    # empty = added before this field
    auto_set = models.TextField("set automatically", blank=True, default="", editable=False)   # written by set_auto_bases
    reviewed = models.BooleanField(default=False, help_text="Ticked = checked, and no longer listed under New ingredients to review.")


    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                Lower('name'),
                name='unique_ingredient_name_ci',
                violation_error_message="An ingredient with this name already exists.",
            )
        ]

    def __str__(self):
        return self.name

    # an ingredient that is its own base (Beef -> Beef) is a lowest-level ingredient
    @property
    def is_lowest_level(self):
        return self.base.filter(pk=self.pk).exists()

    # (ingredient, start, end): existing ingredients whose whole name appears word for word in
    # this one, with the word positions it covers. "Peanut butter" -> [(Butter, 1, 2)]
    def _name_matches(self):
        words = name_words(self.name)
        if not words:
            return []
        maybe = Ingredient.objects.exclude(pk=self.pk).filter(
            Q(*[Q(name__icontains=w[:4]) for w in set(words)], _connector=Q.OR))
        matches = []
        for other in maybe:
            other_words = name_words(other.name)
            size = len(other_words)
            if not other_words or other_words == words:
                continue
            for start in range(len(words) - size + 1):
                if words[start:start + size] == other_words:
                    matches.append((other, start, start + size))
                    break
        return matches

    # "Beef bone" -> [Beef], "Red chili powder" -> [Chili, Chili powder]; "Sugar-free mix" -> []
    def find_bases(self):
        return [other for other, _, _ in self._name_matches()]

    # names for the words in front of the main ingredient that aren't ingredients yet and
    # aren't prep or variety words: "Peanut butter" (Butter known) -> ["Peanut"];
    # "Ground beef" -> [], "Jasmine rice" -> [].
    # Words after it are the part or form ("Chicken breast"), so they never count
    def _missing_base_names(self, matches, name_kinds):
        if not matches:
            return []
        words = name_words(self.name)
        # main ingredient = the match that ends last (the longest one if several do)
        _, head_start, _ = max(matches, key=lambda m: (m[2], m[2] - m[1]))
        covered = {i for _, start, end in matches for i in range(start, end)}
        names, run = [], []
        for i in range(head_start + 1):
            if (i < head_start and i not in covered
                    and not is_prep_word(words[i], name_kinds["prep"])
                    and not is_variety_word(words[i], name_kinds["variety"])):
                run.append(words[i])
            elif run:
                names.append(" ".join(run).capitalize())
                run = []
        return names

    # base names, set before the first save() when they were picked by hand (IngredientForm)
    known_bases = ()
    auto_added = ()

    # use exactly the picked bases; nothing is guessed from this ingredient's name.
    # Picked names that aren't ingredients yet are added (and listed in auto_added)
    def set_known_bases(self):
        self.auto_added = []
        bases, new_names = [], []
        for name in self.known_bases:
            # its own name -> finds this ingredient, so it's marked lowest level
            base = Ingredient.objects.filter(name__iexact=name).first()
            if base is None:
                base = Ingredient.objects.create(name=name)
                if not base.base.exists():
                    base.base.add(base)     # nothing found in its name, so it's lowest-level
                    base.auto_set = "Its own base (lowest level)."
                base._save_auto_set(f'Added as a base of "{self.name}". {base.auto_set}')
                self.auto_added += [base, *base.auto_added]
                new_names.append(base.name)
            bases.append(base)
        self.base.add(*bases)
        note = f"Nothing. Bases picked when it was added: {', '.join(b.name for b in bases)}."
        if new_names:
            note += f" New ingredients added for it: {', '.join(new_names)}."
        self._save_auto_set(note)

    # set this new ingredient's bases from its name, adding any missing base ingredients;
    # a single word with nothing found inside it is lowest-level, so it becomes its own base
    # auto_added = the ingredients this call created, so "Undo" can remove them too
    # What it did is saved in auto_set, for the admin's review page
    def set_auto_bases(self):
        self.auto_added = []
        matches = self._name_matches()
        name_kinds = NameWord.by_kind()
        bases = [other for other, _, _ in matches]
        for name in self._missing_base_names(matches, name_kinds):
            new = Ingredient.objects.filter(name__iexact=name).first()
            if new is None:
                new = Ingredient.objects.create(name=name)
                self.auto_added.append(new)
            if not new.base.exists():
                new.base.add(new)           # added as a base, so it's lowest-level
            bases.append(new)
        if not bases and len([w for w in name_words(self.name)
                              if not is_prep_word(w, name_kinds["prep"])]) == 1:
            bases = [self]
        self.base.add(*bases)

        if bases == [self]:
            note = "Its own base (lowest level)."
        elif bases:
            note = f"Bases: {', '.join(b.name for b in bases)}."
        else:
            note = "No base found in the name."
        if self.auto_added:
            note += f" New ingredients added for it: {', '.join(b.name for b in self.auto_added)}."
        self._save_auto_set(note)
        for new in self.auto_added:
            new._save_auto_set(f'Added as a base of "{self.name}". Its own base (lowest level).')

    # update() so saving the note doesn't run save() and its signals again
    def _save_auto_set(self, note):
        self.auto_set = note
        Ingredient.objects.filter(pk=self.pk).update(auto_set=note)


# the same ingredients under a second name, so the admin can have a separate page for new ones
class NewIngredient(Ingredient):
    class Meta:
        proxy = True
        verbose_name = "new ingredient"
        verbose_name_plural = "new ingredients to review"


# a new ingredient gets its base ingredients from its name ("Beef bone" -> base Beef),
# unless the person adding it picked them (known_bases).
# raw = loading a fixture, which already carries its own bases
@receiver(post_save, sender=Ingredient)
def set_bases_on_create(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        if instance.known_bases:
            instance.set_known_bases()
        else:
            instance.set_auto_bases()


#  weight of 1 unit of an ingredient (e.g. 1 cup flour = 120 g) 
class IngredientWeight(models.Model):
    ingredient = models.ForeignKey("Ingredient", on_delete=models.CASCADE, related_name="weights")
    unit = models.ForeignKey("Unit", on_delete=models.CASCADE, related_name="ingredient_weights")
    grams = models.FloatField(null=True, blank=True, validators=[MinValueValidator(0.01)])

    class Meta:
        ordering = ["unit__order"]
        constraints = [
            models.UniqueConstraint(fields=["ingredient", "unit"], name="unique_ingredient_unit_weight"),
        ]

    def __str__(self):
        grams = f"{self.grams:g} g" if self.grams is not None else "not set"
        return f"1 {self.unit.label} {self.ingredient.name} = {grams}"

    def clean(self):
        super().clean()
        if self.unit_id and self.unit.dim != Unit.VOLUME:
            raise ValidationError({"unit": "Pick a volume unit (tsp, tbsp, cup, mL…)."})


# when an ingredient joins a category, apply users' flags for that category 
@receiver(m2m_changed, sender=IngredientCategory.ingredients.through)
def apply_category_flags(sender, instance, action, pk_set, **kwargs):
    if action != "post_add" or not pk_set:
        return
    if isinstance(instance, IngredientCategory):     # dairy.ingredients.add(milk, butter)
        CategoryFlag.apply_to(pk_set, [instance.pk])
    else:                                            # butter.categories.add(dairy, fat)
        CategoryFlag.apply_to([instance.pk], pk_set)
