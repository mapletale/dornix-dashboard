#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Convert plain-text recipes to JSON.

Reads every .txt and .md file in the recipes folder and writes a .json
beside it. The original is left alone, so nothing is lost if a conversion
comes out wrong.

    python convert_recipes.py            # convert assets/recipes
    python convert_recipes.py somewhere  # convert another folder

Quantities are pulled out of each ingredient line where they can be
recognised. Check the result: a line the converter could not read becomes
a name with no amount, which displays correctly but will not scale.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import json
import os
import re
import sys

from dornix_dashboard import config
from dornix_dashboard.core.recipes_legacy import parse_text
from dornix_dashboard.core.compat import list_names, print_any_text, replace_file, to_text
import io

NUMBER = "(\\d+\\s+\\d+/\\d+|\\d+/\\d+|\\d+(?:[.,]\\d+)?)"

# "300 g flour", "2 tbsp oil", "1/2 cup sugar", "3 eggs"
LEADING = re.compile("^\\s*" + NUMBER + "\\s*(.*)$", re.UNICODE)

# "Flour - 300 g", "Salt, 1 pinch", "Eggs 3" (and the same in Russian)
TRAILING = re.compile("^(.*?)[\\s,:\u2014\u2013-]+" + NUMBER + "\\s*(\\S{0,12})\\s*$", re.UNICODE)

# Words that are units. Anything else after a leading number is the start
# of the name: "3 eggs" is three of "eggs", not three "eggs" of nothing.
UNITS = set(
    [
        "g",
        "gr",
        "gram",
        "grams",
        "kg",
        "ml",
        "l",
        "tsp",
        "tbsp",
        "cup",
        "cups",
        "oz",
        "lb",
        "lbs",
        "pinch",
        "clove",
        "cloves",
        "pc",
        "pcs",
        "piece",
        "pieces",
        "slice",
        "slices",
        "can",
        "cans",
        "pack",
        "г",
        "гр",
        "грамм",
        "кг",
        "мл",
        "л",
        "шт",
        "ст",
        "стакан",
        "стакана",
        "стаканов",
        "щепотка",
        "щепотки",
        "зубчик",
        "зубчика",
        "зубчиков",
        "пачка",
        "пачки",
        "банка",
        "ст.л",
        "ч.л",
        "стл",
        "чл",
    ]
)
# Two-word units, compared after dots are dropped: the Russian short
# forms of "tablespoon" and "teaspoon".
UNIT_PAIRS = {
    ("\u0441\u0442", "\u043b"): "\u0441\u0442. \u043b.",
    ("\u0447", "\u043b"): "\u0447. \u043b.",
}


def _unit_key(word):
    return word.lower().rstrip(".")


def to_number(text):
    text = text.strip().replace(",", ".")
    if "/" in text:
        parts = text.split()
        try:
            if len(parts) == 2:
                whole = float(parts[0])
                numerator, denominator = parts[1].split("/")
                return whole + float(numerator) / float(denominator)
            numerator, denominator = text.split("/")
            return float(numerator) / float(denominator)
        except (ValueError, ZeroDivisionError):
            return None
    try:
        return float(text)
    except ValueError:
        return None


def _split_unit(rest):
    """(unit, name) from the text after a leading number."""
    words = rest.split()
    if len(words) >= 3:
        pair = (_unit_key(words[0]), _unit_key(words[1]))
        if pair in UNIT_PAIRS:
            return UNIT_PAIRS[pair], " ".join(words[2:])
    if len(words) >= 2 and _unit_key(words[0]) in UNITS:
        return words[0], " ".join(words[1:])
    return None, rest.strip()


def split_ingredient(line):
    """Turn one text line into amount, unit and name."""
    line = to_text(line).strip()

    match = LEADING.match(line)
    if match and to_number(match.group(1)) is not None and match.group(2):
        unit, name = _split_unit(match.group(2))
        return {"amount": to_number(match.group(1)), "unit": unit, "name": name}

    match = TRAILING.match(line)
    if match and match.group(1).strip() and to_number(match.group(2)) is not None:
        unit = match.group(3).strip() or None
        return {"amount": to_number(match.group(2)), "unit": unit, "name": match.group(1).strip()}

    return {"amount": None, "unit": None, "name": line}


def say(text):
    """Print unicode safely even when stdout is a pipe with no locale."""
    print(text)


def convert(folder):
    print_any_text()
    if not os.path.isdir(folder):
        say('No such folder: {}'.format(folder))
        return 1

    converted = 0
    skipped = 0
    for name in list_names(folder):
        if not name.lower().endswith((".txt", ".md")):
            continue

        target = os.path.join(folder, os.path.splitext(name)[0] + ".json")
        if os.path.exists(target):
            say('  skipping {}: {} already exists'.format(name, os.path.basename(target)))
            skipped += 1
            continue

        try:
            with io.open(os.path.join(folder, name), encoding="utf-8-sig") as handle:
                recipe = parse_text(handle.read(), filename=name)
        except (EnvironmentError, ValueError) as exc:
            # One file in an old code page must not stop the others.
            say("  skipping {}: {}".format(name, to_text(exc)))
            skipped += 1
            continue

        ingredients = []
        for entry in recipe["ingredients"]:
            text = entry.get("name") if isinstance(entry, dict) else entry
            if text:
                ingredients.append(split_ingredient(text))

        data = {"title": recipe["title"]}
        for field in ("time", "prep", "cook", "serves", "source"):
            if recipe.get(field):
                data[field] = recipe[field]
        if recipe.get("tags"):
            data["tags"] = recipe["tags"]
        data["ingredients"] = ingredients
        data["steps"] = recipe["steps"]
        if recipe.get("notes"):
            data["notes"] = recipe["notes"]

        temporary = target + ".tmp"
        with io.open(temporary, "w", encoding="utf-8") as handle:
            handle.write(to_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=False)))
        replace_file(temporary, target)

        unscalable = len([i for i in ingredients if i["amount"] is None])
        note = (
            ""
            if not unscalable
            else "  (%d ingredient(s) without a quantity - check them)" % unscalable
        )
        say('  {} -> {}{}'.format(name, os.path.basename(target), note))
        converted += 1

    say("\n%d converted, %d skipped. The originals were not touched." % (converted, skipped))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    folder = argv[0] if argv else config.RECIPES_DIR
    return convert(to_text(folder))


if __name__ == "__main__":
    sys.exit(main())
