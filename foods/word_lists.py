"""Loads the word lists in foods/data/*.csv into their tables (runs after every `migrate`, see apps.py)."""
import csv
import re
from pathlib import Path

from django.db import transaction

from .utils import name_words, singular

DATA = Path(__file__).resolve().parent / "data"
NAME_WORDS_CSV = DATA / "name_words.csv"
DISH_WORDS_CSV = DATA / "dish_words.csv"
KINDS = ("prep", "variety")


# ("<file>, line N", [value, ...]) for each row that isn't blank, values trimmed
def _read_rows(path, columns):
    # utf-8-sig: Excel puts a BOM at the start of the CSVs it saves
    with open(path, encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not set(columns) <= set(reader.fieldnames or []):
            raise ValueError(f"{path}: the first line must be {','.join(columns)}")
        for row in reader:
            values = [(row[column] or "").strip() for column in columns]
            if any(values):
                yield f"{path}, line {reader.line_num}", values


# {"ground": "prep", ...}; raises ValueError naming the line if a row can't be used
def read_name_words(path=NAME_WORDS_CSV):
    words = {}
    for where, (word, kind) in _read_rows(path, ("word", "kind")):
        kind = kind.lower()
        parts = name_words(word)        # lowercase and singular, as names are split
        if len(parts) != 1 or " " in word:
            raise ValueError(f"{where}: {word!r} must be a single word (letters and hyphens)")
        if kind not in KINDS:
            raise ValueError(f"{where}: kind must be one of {', '.join(KINDS)}, not {kind!r}")
        if words.setdefault(parts[0], kind) != kind:
            raise ValueError(f"{where}: {word!r} is listed as both kinds")
    return words


# [("pie", "crust"), ...] without repeats; raises ValueError naming the line if a row can't be used
def read_dish_words(path=DISH_WORDS_CSV):
    pairs = {}                          # a dict keeps the file's order
    for where, values in _read_rows(path, ("dish", "word")):
        for value in values:
            if not re.fullmatch(r"[A-Za-z]{3,}", value):
                raise ValueError(f"{where}: {value!r} must be a single word (3 or more letters, no hyphens)")
        pairs[tuple(singular(value.lower()) for value in values)] = True
    return list(pairs)


# Both imports add only the rows the table doesn't have yet and return how many were added;
# rows already there are left alone, so changes made in the admin are never overwritten

def import_name_words(path=NAME_WORDS_CSV, model=None, using="default"):
    if model is None:
        from .models import NameWord as model
    words = read_name_words(path)
    with transaction.atomic(using=using):
        existing = set(model.objects.using(using).values_list("word", flat=True))
        new = [model(word=word, kind=kind) for word, kind in words.items() if word not in existing]
        model.objects.using(using).bulk_create(new)
    return len(new)


def import_dish_words(path=DISH_WORDS_CSV, model=None, using="default"):
    if model is None:
        from .models import DishWord as model
    pairs = read_dish_words(path)
    with transaction.atomic(using=using):
        existing = set(model.objects.using(using).values_list("dish", "word"))
        new = [model(dish=dish, word=word) for dish, word in pairs if (dish, word) not in existing]
        model.objects.using(using).bulk_create(new)
    return len(new)


# post_migrate receiver
def import_after_migrate(sender, using, verbosity=1, apps=None, **kwargs):
    for model_name, load, path in (("NameWord", import_name_words, NAME_WORDS_CSV),
                                   ("DishWord", import_dish_words, DISH_WORDS_CSV)):
        model = None
        if apps is not None:
            try:
                model = apps.get_model("foods", model_name)
            except LookupError:         # migrated back to before this table existed
                continue
        added = load(model=model, using=using)
        if added and verbosity >= 1:
            print(f"  Added {added} word{'s' if added != 1 else ''} from {path.name}")
