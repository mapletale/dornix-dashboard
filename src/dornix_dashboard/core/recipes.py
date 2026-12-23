# -*- coding: utf-8 -*-
"""Recipe loading.

Recipes are JSON. The format is explicit rather than guessed at, which
matters for two reasons: an ingredient carries its amount as a number, so
scaling a batch is arithmetic instead of pattern-matching prose, and a
malformed file reports the exact line and column rather than silently
losing half its content.

    {
      "title": "Pancakes",
      "time": "30 min",
      "serves": 4,
      "source": "grandmother",
      "tags": ["breakfast"],
      "ingredients": [
        {"amount": 300, "unit": "g", "name": "flour"},
        {"amount": 3, "name": "eggs"},
        {"name": "salt to taste"}
      ],
      "steps": ["Mix the flour and sugar.", "Pour in the milk."],
      "notes": "Best with sour cream."
    }

Only "title" is required. An ingredient without an "amount" is passed
through untouched when scaling, which is how "salt to taste" survives.

Older plain-text recipes are still read, so an existing collection keeps
working; convert_recipes.py turns them into JSON.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import json
import os
import re

from dornix_dashboard import config
from dornix_dashboard.core.i18n import _
from dornix_dashboard.core.compat import list_names, string_types, to_text
from dornix_dashboard.core.utils import get_logger
import io
from dornix_dashboard.core.compat import replace_file

log = get_logger("Recipes")

# Values that read better as fractions than as decimals when scaled.
NICE_FRACTIONS = [
    (0.125, "1/8"),
    (0.25, "1/4"),
    (1.0 / 3, "1/3"),
    (0.375, "3/8"),
    (0.5, "1/2"),
    (0.625, "5/8"),
    (2.0 / 3, "2/3"),
    (0.75, "3/4"),
    (0.875, "7/8"),
]

# Kept tight on purpose: a loose tolerance once rewrote 1/7 of a cup as
# 1/8, which is a quiet lie about the quantity.
FRACTION_TOLERANCE = 0.008


def empty_recipe(title="", filename=""):
    return {
        "title": title,
        "filename": filename,
        "time": None,
        "prep": None,
        "cook": None,
        "serves": None,
        "source": None,
        "tags": [],
        "ingredients": [],
        "steps": [],
        "notes": "",
        "scale_factor": 1,
        "error": None,
    }


def is_finite(number):
    """False for infinity and "not a number", which float() accepts as text
    ("inf", "nan") and which no amount can be."""
    return number - number == 0


def _text(value):
    """Stripped unicode, or None for nothing. Never raises."""
    if value is None:
        return None
    if isinstance(value, (dict, list, tuple)):
        # Structured junk where text belongs: not worth showing.
        return None
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float) and is_finite(value) and value == int(value):
        value = int(value)
    return to_text(value).strip() or None


def _as_list(value):
    """A JSON field that should be a list: a lone string becomes one item,
    anything else that is not a list is ignored."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, string_types):
        return [value]
    return []


def format_amount(value):
    """Render a scaled amount the way a person would write it."""
    if value is None:
        return ""
    if value < 0:
        value = 0.0

    whole = int(value)
    remainder = value - whole

    if remainder < 0.005:
        return "%d" % whole

    for fraction_value, text in NICE_FRACTIONS:
        if abs(remainder - fraction_value) < FRACTION_TOLERANCE:
            return "%d %s" % (whole, text) if whole else text

    rendered = '{:.2f}'.format(value)
    return rendered.rstrip("0").rstrip(".")


def format_ingredient(ingredient):
    """One ingredient as a single line for display."""
    parts = []
    amount = ingredient.get("amount")
    if amount is not None:
        parts.append(format_amount(amount))
    unit = ingredient.get("unit")
    if unit:
        parts.append(unit)
    name = ingredient.get("name")
    if name:
        parts.append(name)
    return " ".join(parts)


def _parse_ingredient(entry):
    """Accept either a structured entry or a plain string.

    A string is kept as a name with no amount, so it displays correctly
    and is left alone when scaling.
    """
    if isinstance(entry, string_types):
        return {"amount": None, "unit": None, "name": _text(entry) or ""}

    if not isinstance(entry, dict):
        return None

    amount = entry.get("amount")
    if amount is not None:
        try:
            amount = float(amount)
            if not is_finite(amount):
                raise ValueError(amount)
        except (TypeError, ValueError, OverflowError):
            # A non-numeric amount is text, not a quantity: keep it
            # visible rather than dropping the ingredient.
            return {
                "amount": None,
                "unit": _text(entry.get("unit")),
                "name": " ".join(
                    filter(None, [_text(entry.get("amount")), _text(entry.get("name"))])
                ),
            }

    return {
        "amount": amount,
        "unit": _text(entry.get("unit")),
        "name": _text(entry.get("name")) or "",
    }


def parse_json(text, filename=""):
    """Parse recipe JSON. Never raises; errors are reported in the result."""
    filename = to_text(filename) or ""
    try:
        return _parse_json(text, filename)
    except Exception as exc:
        log.exception("Unexpected content in %s", filename)
        recipe = empty_recipe(filename=filename)
        recipe["title"] = os.path.splitext(filename)[0] or _("Invalid recipe")
        recipe["error"] = _("Could not understand this recipe: {error}").format(error=to_text(exc))
        return recipe


def _parse_json(text, filename):
    recipe = empty_recipe(filename=filename)

    try:
        data = json.loads(to_text(text))
    except ValueError as exc:
        # json gives the line and column, which is the whole point of
        # using it: a broken file says exactly where it is broken.
        recipe["title"] = os.path.splitext(filename)[0] or _("Invalid recipe")
        recipe["error"] = _("This file is not valid JSON.") + "\n" + to_text(exc)
        return recipe

    if not isinstance(data, dict):
        recipe["title"] = os.path.splitext(filename)[0] or _("Invalid recipe")
        recipe["error"] = _("A recipe must be a JSON object, starting with {")
        return recipe

    recipe["title"] = _text(data.get("title")) or ""
    for field in ("time", "prep", "cook", "source"):
        recipe[field] = _text(data.get(field))

    serves = data.get("serves")
    recipe["serves"] = _text(serves) if serves is not None else None

    tags = data.get("tags")
    if isinstance(tags, string_types):
        tags = (_text(tags) or "").split(",")
    recipe["tags"] = [t for t in (_text(tag) for tag in _as_list(tags)) if t]

    for entry in _as_list(data.get("ingredients")):
        parsed = _parse_ingredient(entry)
        if parsed and (parsed["name"] or parsed["unit"] or parsed["amount"] is not None):
            recipe["ingredients"].append(parsed)

    for step in _as_list(data.get("steps")):
        step_text = _text(step)
        if step_text:
            recipe["steps"].append(step_text)

    recipe["notes"] = _text(data.get("notes")) or ""

    if not recipe["title"]:
        recipe["title"] = os.path.splitext(filename)[0] or _("Untitled")
    return recipe


# Durations in recipe steps, in the languages the interface ships with.
# Single letters ("m", "s") are left out on purpose: "5 m" is as likely to
# be metres. A range ("10-12 min") counts from its lower end - the time to
# start checking.
_UNITS = (
    (3600, r"hours?|hrs?|h|час(?:а|ов)?|ч|stunden?|std"),
    (60, r"minutes?|mins?|минут[аы]?|мин|minuten?"),
    (1, r"seconds?|secs?|секунд[аы]?|сек|sekunden?|sek"),
)
_NUMBER = r"\d+(?:[.,]\d+)?"
_DURATION = re.compile(
    r"(?<![\w.,])(%s)(?:\s*(?:-|\u2013|\u2014|to|до)\s*(%s))?\s*(%s)(?![^\W\d_])"
    % (_NUMBER, _NUMBER, "|".join(pattern for _seconds, pattern in _UNITS)),
    re.IGNORECASE | re.UNICODE,
)
_UNIT_SECONDS = [(re.compile(r"^(?:%s)$" % pattern, re.I | re.U), sec) for sec, pattern in _UNITS]
MAX_STEP_TIMER_SEC = 12 * 3600


def _unit_seconds(unit):
    for pattern, seconds in _UNIT_SECONDS:
        if pattern.match(unit):
            return seconds
    return 0


def find_durations(text):
    """Times mentioned in a recipe step, for one-tap timers.

    Returns [(start, end, seconds)] with the character span of each
    mention. "1 h 30 min" written together counts as one duration.
    """
    text = to_text(text)
    found = []
    for match in _DURATION.finditer(text):
        seconds = int(
            round(float(match.group(1).replace(",", ".")) * _unit_seconds(match.group(3)))
        )
        if seconds <= 0:
            continue
        if found and text[found[-1][1] : match.start()].strip() in ("", "and", "и"):
            start, _end, previous = found[-1]
            if previous >= 3600 > seconds or previous >= 60 > seconds:
                found[-1] = (start, match.end(), previous + seconds)
                continue
        found.append((match.start(), match.end(), seconds))
    return [item for item in found if item[2] <= MAX_STEP_TIMER_SEC]


def scale_recipe(recipe, factor):
    """Return a copy with the ingredient amounts and servings multiplied.

    Scaling is arithmetic on a number, not a rewrite of prose: an
    ingredient with no amount, such as "salt to taste", is untouched.
    """
    if factor == 1:
        return recipe

    scaled = dict(recipe)
    scaled["ingredients"] = []
    for ingredient in recipe.get("ingredients") or []:
        copy = dict(ingredient)
        if copy.get("amount") is not None:
            copy["amount"] = copy["amount"] * factor
        scaled["ingredients"].append(copy)

    serves = recipe.get("serves")
    if serves:
        try:
            scaled["serves"] = format_amount(float(serves) * factor)
        except (TypeError, ValueError, OverflowError):
            # Servings written as text, e.g. "4 to 6": left as it is
            # rather than guessed at.
            pass

    scaled["scale_factor"] = factor
    return scaled


def safe_filename(title, existing=None, keep=None):
    """A filename built from the title, unique within the folder.

    Rebuilt from scratch rather than taken from the caller: a title
    containing a slash or ".." must not be able to write anywhere else.
    """
    stem = (to_text(title) or "").strip().lower()
    stem = re.sub("[^\\w\\s-]", "", stem, flags=re.UNICODE)
    stem = re.sub("\\s+", "_", stem, flags=re.UNICODE).strip("_")
    if not stem:
        stem = "recipe"
    stem = stem[:60]

    candidate = stem + ".json"
    # Compared case-insensitively: on Windows and macOS "Soup.json" and
    # "soup.json" are the same file.
    taken = set(to_text(name).lower() for name in (existing or []))
    if keep:
        taken.discard(to_text(keep).lower())

    counter = 2
    while candidate.lower() in taken:
        candidate = "%s_%d.json" % (stem, counter)
        counter += 1
    return candidate


def to_json(recipe):
    """Turn a recipe back into the JSON that produced it."""
    data = {"title": recipe.get("title") or ""}

    for field in ("time", "prep", "cook", "source"):
        if recipe.get(field):
            data[field] = recipe[field]

    serves = recipe.get("serves")
    if serves:
        # A plain number stays a number; "4 to 6" stays a string.
        try:
            number = float(serves)
            data["serves"] = int(number) if number == int(number) else number
        except (TypeError, ValueError, OverflowError):
            data["serves"] = serves

    if recipe.get("tags"):
        data["tags"] = list(recipe["tags"])

    ingredients = []
    for entry in recipe.get("ingredients") or []:
        item = {}
        amount = entry.get("amount")
        if amount is not None:
            item["amount"] = int(amount) if float(amount) == int(amount) else amount
        if entry.get("unit"):
            item["unit"] = entry["unit"]
        if entry.get("name"):
            item["name"] = entry["name"]
        if item:
            ingredients.append(item)
    data["ingredients"] = ingredients
    data["steps"] = list(recipe.get("steps") or [])

    if recipe.get("notes"):
        data["notes"] = recipe["notes"]

    return json.dumps(data, ensure_ascii=False, indent=2)


def _title_from_filename(name):
    title = os.path.splitext(to_text(name))[0].replace("_", " ").strip()
    return title[:1].upper() + title[1:]


# Recipes folders that have had the examples offered (in DATA_DIR).
SAMPLES_STATE = "recipe_samples.json"


def sample_folder(language):
    """The bundled example recipes in `language`, else in English."""
    base = os.path.join(config.ASSETS_DIR, "sample_recipes")
    for code in (language, "en"):
        folder = os.path.join(base, code or "en")
        if os.path.isdir(folder):
            return folder
    return None


class RecipeManager(object):
    def __init__(self, folder=None, language=None):
        self.folder = to_text(folder or config.RECIPES_DIR)
        self.files = []
        # Every recipes folder gets the everyday examples once, beside the
        # recipes already in it. Deleted by hand later, they stay deleted.
        if getattr(config, "RECIPES_SAMPLES_ON_START", True):
            self._samples_once(language)
        self.refresh_list()

    def _samples_once(self, language):
        from dornix_dashboard.core import state

        done = state.load(SAMPLES_STATE, [])
        if not isinstance(done, list):
            done = []
        key = os.path.abspath(self.folder)
        if key in done:
            return
        try:
            added = self.install_samples(language)
        except Exception:
            log.exception("Could not add the example recipes")
            return
        if added:
            log.info("Added %d example recipes to %s", added, self.folder)
        done.append(key)
        state.save(SAMPLES_STATE, done)

    def install_samples(self, language=None):
        """Copy the example recipes in; skips titles already here. Returns a count."""
        if language is None:
            from dornix_dashboard.core.i18n import current_language

            language = current_language()
        folder = sample_folder(language)
        if not folder:
            return 0
        self.refresh_list()
        present = set(os.path.splitext(name)[0].lower() for name in self.files)
        added = 0
        for name in list_names(folder):
            if not name.endswith(".json"):
                continue
            try:
                with io.open(os.path.join(folder, name), encoding="utf-8") as handle:
                    recipe = parse_json(handle.read(), filename=name)
            except Exception:
                log.exception("Could not read the example recipe %s", name)
                continue
            if recipe.get("error"):
                continue
            stem = os.path.splitext(safe_filename(recipe["title"]))[0]
            if stem.lower() in present:
                continue
            target, error = self.save(recipe)
            if target:
                present.add(stem.lower())
                added += 1
            else:
                log.warning("Could not add the example recipe %s: %s", name, error)
        return added

    def refresh_list(self):
        self.files = []
        if not os.path.exists(self.folder):
            return
        try:
            for name in list_names(self.folder):
                if name.startswith("."):
                    continue
                if name.lower().endswith((".json", ".txt", ".md")):
                    self.files.append(name)
        except EnvironmentError:
            log.exception("Could not read the recipes folder")

    def get_count(self):
        return len(self.files)

    def get_titles(self):
        """Names for the list, from the file names: "buckwheat_with_mushrooms.json"
        is shown as "Buckwheat with mushrooms" (no file has to be read for it)."""
        return [_title_from_filename(name) for name in self.files]

    def get_recipe(self, index):
        """A parsed recipe, or a placeholder when out of range."""
        if not self.files or index < 0 or index >= len(self.files):
            placeholder = empty_recipe(title=_("No recipes yet"))
            placeholder["notes"] = _("Put .json recipes in {folder} and press Reload.").format(
                folder=self.folder
            )
            return placeholder

        filename = self.files[index]
        path = os.path.join(self.folder, filename)
        try:
            # "-sig": Windows Notepad puts an invisible mark at the start.
            with io.open(path, encoding="utf-8-sig") as handle:
                text = handle.read()
        except Exception as exc:
            log.exception("Could not read %s", filename)
            broken = empty_recipe(title=os.path.splitext(filename)[0], filename=filename)
            broken["error"] = _("Could not read this file: {error}").format(error=to_text(exc))
            return broken

        if filename.lower().endswith(".json"):
            return parse_json(text, filename=filename)

        # Older plain-text recipes still load, so an existing collection
        # keeps working. convert_recipes.py turns them into JSON.
        from dornix_dashboard.core.recipes_legacy import parse_text

        try:
            recipe = parse_text(text, filename=filename)
        except Exception as exc:
            log.exception("Could not parse %s", filename)
            recipe = empty_recipe(title=os.path.splitext(filename)[0], filename=filename)
            recipe["error"] = _("Could not read this file: {error}").format(error=to_text(exc))
            return recipe
        recipe["error"] = None
        recipe["legacy"] = True
        return recipe

    # -- editing -----------------------------------------------------------

    def save(self, recipe, filename=None):
        """Write a recipe to the folder. Returns (filename, error)."""
        title = (to_text(recipe.get("title")) or "").strip()
        filename = to_text(filename) if filename else None
        if not title:
            return None, _("A recipe needs a title.")

        if not os.path.exists(self.folder):
            try:
                os.makedirs(self.folder)
            except Exception as exc:
                return None, _("Could not create {folder}: {error}").format(
                    folder=self.folder, error=to_text(exc)
                )

        target = filename
        if target and target.lower().endswith(".json"):
            # Rename when the title changed, so the file stays findable.
            expected = safe_filename(title, self.files, keep=target)
            if os.path.splitext(expected)[0] != os.path.splitext(target)[0]:
                target = expected
        else:
            target = safe_filename(title, self.files)

        target = os.path.basename(target)
        path = os.path.join(self.folder, target)

        root = os.path.join(os.path.realpath(self.folder), "")
        if not os.path.realpath(path).startswith(root):
            return None, _("Refusing to write outside the recipes folder.")

        temporary = path + ".tmp"
        try:
            with io.open(temporary, "w", encoding="utf-8") as handle:
                handle.write(to_json(recipe))
                handle.flush()
                os.fsync(handle.fileno())
            # replace_file() is atomic on POSIX and Windows; removing it
            # first would leave a window where the recipe does not exist.
            replace_file(temporary, path)
        except Exception as exc:
            log.exception("Could not save %s", target)
            if os.path.exists(temporary):
                try:
                    os.remove(temporary)
                except Exception:
                    pass
            return None, _("Could not save: {error}").format(error=to_text(exc))

        # Renaming leaves the old file behind.
        if filename and filename != target:
            old = os.path.join(self.folder, os.path.basename(filename))
            if (
                os.path.realpath(old).startswith(root)
                and os.path.realpath(old) != os.path.realpath(path)
                and os.path.exists(old)
            ):
                try:
                    if old.lower().endswith(".json"):
                        os.remove(old)
                    else:
                        # A plain-text original, now converted: what its
                        # layout said beyond our fields must not be lost.
                        replace_file(old, old + ".old")
                except Exception:
                    log.warning("Could not remove the old file %s", filename)

        self.refresh_list()
        return target, None

    def delete(self, filename):
        """Remove a recipe file. Returns (ok, error)."""
        if not filename:
            return False, _("No file given.")

        filename = to_text(filename)
        path = os.path.join(self.folder, os.path.basename(filename))
        root = os.path.join(os.path.realpath(self.folder), "")
        if not os.path.realpath(path).startswith(root):
            return False, _("Refusing to delete outside the recipes folder.")

        if not os.path.exists(path):
            # Reporting success for a file that was never there hides a
            # mistake in whatever asked for the deletion.
            return False, _("There is no such recipe: {name}").format(
                name=os.path.basename(filename)
            )

        try:
            os.remove(path)
        except Exception as exc:
            log.exception("Could not delete %s", filename)
            return False, _("Could not delete: {error}").format(error=to_text(exc))

        self.refresh_list()
        return True, None

    def index_of(self, filename):
        try:
            return self.files.index(to_text(filename))
        except ValueError:
            return 0
