# -*- coding: utf-8 -*-
"""Reading the older plain-text recipe format.

Kept so an existing collection keeps working after the move to JSON.
Nothing new should use this: the format was forgiving to the point of
guessing, which is what made a recipe that "did not work" impossible to
diagnose. Run convert_recipes.py to turn these into JSON.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import re

from dornix_dashboard.core.compat import to_text
from dornix_dashboard.core.utils import get_logger

log = get_logger("Recipes")

# Keys are matched case-insensitively in whatever language the file is
# written in. English-only keywords meant a recipe written in Russian
# silently lost its time, servings and section headings.
HEADER_KEYS = {
    "\u0432\u0440\u0435\u043c\u044f": "time",  # "time"
    "\u0433\u043e\u0442\u043e\u0432\u0438\u0442\u044c": "time",  # "to cook"
    "\u043f\u043e\u0440\u0446\u0438\u0439": "serves",  # "servings"
    "\u043f\u043e\u0440\u0446\u0438\u0438": "serves",  # "servings"
    "\u043f\u043e\u0440\u0446\u0438\u0439\u043d\u043e\u0441\u0442\u044c": "serves",
    "\u0438\u0441\u0442\u043e\u0447\u043d\u0438\u043a": "source",  # "source"
    "\u0430\u0432\u0442\u043e\u0440": "source",  # "author"
    "\u0442\u0435\u0433\u0438": "tags",  # "tags"
    "\u043a\u0430\u0442\u0435\u0433\u043e\u0440\u0438\u044f": "tags",
    "\u043f\u043e\u0434\u0433\u043e\u0442\u043e\u0432\u043a\u0430": "prep",
    "time": "time",
    "duration": "time",
    "prep": "prep",
    "cook": "cook",
    "serves": "serves",
    "servings": "serves",
    "portions": "serves",
    "source": "source",
    "author": "source",
    "tags": "tags",
    "category": "tags",
}

SECTION_ALIASES = {
    "\u0438\u043d\u0433\u0440\u0435\u0434\u0438\u0435\u043d\u0442\u044b": "ingredients",
    "\u0441\u043e\u0441\u0442\u0430\u0432": "ingredients",
    "\u043f\u0440\u0438\u0433\u043e\u0442\u043e\u0432\u043b\u0435\u043d\u0438\u0435": "steps",
    "\u0448\u0430\u0433\u0438": "steps",
    "\u0441\u043f\u043e\u0441\u043e\u0431": "steps",
    "\u043f\u0440\u0438\u043c\u0435\u0447\u0430\u043d\u0438\u044f": "notes",
    "\u0437\u0430\u043c\u0435\u0442\u043a\u0438": "notes",
    "\u0441\u043e\u0432\u0435\u0442\u044b": "notes",
    "ingredients": "ingredients",
    "steps": "steps",
    "method": "steps",
    "instructions": "steps",
    "directions": "steps",
    "notes": "notes",
    "tips": "notes",
}

HEADER_RE = re.compile(r"^([^\d:]{2,20}?)\s*:\s*(.+)$", re.UNICODE)

# "Ingredients:" (in English or Russian) on a line of its own, with no value
# after it, is a section heading rather than a key and value.
BARE_SECTION_RE = re.compile(r"^([^\d:]{3,20}?)\s*:?\s*$", re.UNICODE)
SECTION_RE = re.compile(r"^#{1,3}\s*(.+?)\s*#*$")
BULLET_RE = re.compile("^\\s*(?:[-*\u2022]|\\d+[.)])\\s+(.*)$", re.UNICODE)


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
        "body": "",
        "scale_factor": 1,
        # What the parser could not make sense of, so the screen can say
        # so. Silently ignoring a line is what made a recipe that "did not
        # work" impossible to diagnose.
        "error": None,
    }


def parse_text(text, filename=""):
    """Parse recipe text into a structured dict. Never raises."""
    recipe = empty_recipe(filename=filename)
    if not text:
        return recipe

    lines = text.replace("\r\n", "\n").split("\n")
    index = 0

    while index < len(lines) and not lines[index].strip():
        index += 1

    if index < len(lines):
        title_line = lines[index].strip()
        recipe["title"] = SECTION_RE.sub(r"\1", title_line).strip()
        index += 1

    # Header block: key: value lines directly under the title.
    while index < len(lines):
        line = lines[index].strip()
        if not line:
            index += 1
            continue
        if SECTION_RE.match(line) and line.startswith("#"):
            break
        match = HEADER_RE.match(line)
        if not match:
            break
        key = HEADER_KEYS.get(match.group(1).strip().lower())
        if key is None:
            # An unrecognised "word: value" is not a header; it is where
            # the body begins. Consuming it would lose the line.
            break
        value = match.group(2).strip()
        if key == "tags":
            recipe["tags"] = [t.strip() for t in re.split(r"[,;]", value) if t.strip()]
        elif key:
            recipe[key] = value
        index += 1

    section = None
    body_lines = []

    while index < len(lines):
        raw = lines[index]
        line = raw.strip()
        index += 1

        heading = SECTION_RE.match(line) if line.startswith("#") else None
        if heading:
            section = SECTION_ALIASES.get(heading.group(1).strip().lower())
            continue

        # A bare "Ingredients:" (English or Russian) on its own line is a
        # heading too. Writing the hashes is a markdown habit, not
        # something to demand of someone typing out a recipe.
        bare = BARE_SECTION_RE.match(line)
        if bare:
            named = SECTION_ALIASES.get(bare.group(1).strip().lower())
            if named:
                section = named
                continue

        if not line:
            if section == "notes" and recipe["notes"]:
                recipe["notes"] += "\n"
            continue

        body_lines.append(line)
        bullet = BULLET_RE.match(raw)

        if section == "ingredients":
            recipe["ingredients"].append(bullet.group(1) if bullet else line)
        elif section == "steps":
            recipe["steps"].append(bullet.group(1) if bullet else line)
        elif section == "notes":
            recipe["notes"] = (recipe["notes"] + " " + line).strip()
        elif bullet:
            # Bullets before any heading are treated as ingredients, which
            # is what most quickly-typed recipes look like.
            recipe["ingredients"].append(bullet.group(1))
        else:
            recipe["steps"].append(line)

    recipe["body"] = "\n".join(body_lines)
    # The JSON format carries an ingredient as amount, unit and name.
    # Text ingredients are plain strings, so they become names with no
    # amount: they display correctly and are left alone when scaling.
    recipe["ingredients"] = [
        {"amount": None, "unit": None, "name": item} for item in recipe["ingredients"]
    ]
    recipe["error"] = None
    recipe["scale_factor"] = 1
    return recipe


def _diagnose(recipe):
    """Say what is missing, in terms of what to write to fix it."""
    notes = []

    if not recipe["ingredients"] and not recipe["steps"]:
        notes.append(
            "Nothing was recognised. The first line is the title; "
            "put ingredients under a line reading Ingredients: "
            "and the method under Steps:"
        )
        return notes

    if not recipe["ingredients"]:
        notes.append("No ingredients found. Add a line reading Ingredients: above them.")
    if not recipe["steps"]:
        notes.append("No method found. Add a line reading Steps: above it.")

    if recipe["ingredients"] and not any(
        any(character.isdigit() for character in line) for line in recipe["ingredients"]
    ):
        notes.append("No quantities found, so the x2 and x3 buttons will have nothing to change.")
    return notes


# ---------------------------------------------------------------------------
# QUANTITY SCALING
# ---------------------------------------------------------------------------
# Doubling a recipe means rewriting the numbers in each ingredient line.
# Only the leading quantity is touched: in "1 can (400 g) tomatoes" the
# parenthetical is a per-unit size and must stay as it is, while the count
# in front of it doubles.
#
# Plurals are left alone on purpose. Getting "2 potato" to "2 potatoes"
# right needs a dictionary per language and gets it wrong often enough to
# be more annoying than the missing letter.

# Numbers followed by these are not quantities to multiply: an oven stays
# at the same temperature however much you are cooking.
NON_SCALING_UNITS = (
    "\u00b0",
    "c",
    "f",
    "\u0441",
    "min",
    "\u043c\u0438\u043d",
    "minute",
    "\u043c\u0438\u043d\u0443\u0442",
    "hour",
    "\u0447\u0430\u0441",
    "h",
    "sec",
    "\u0441\u0435\u043a",
    "%",
)

# Letter units are matched as whole words, so "200 C" is recognised while
# "300 g" is not mistaken for one. Symbols get no word boundary, because
# \b does not treat ° or % as the end of a word.
_UNIT_SYMBOLS = ("\u00b0", "%")
_UNIT_RE = re.compile(
    r"^\s*(?:(?:{})|(?:{})\b)".format(
        "|".join(re.escape(s) for s in _UNIT_SYMBOLS),
        "|".join(re.escape(u) for u in NON_SCALING_UNITS if u not in _UNIT_SYMBOLS),
    ),
    re.IGNORECASE | re.UNICODE,
)

UNICODE_FRACTIONS = {
    "\u00bc": 0.25,
    "\u00bd": 0.5,
    "\u00be": 0.75,
    "\u2153": 1.0 / 3,
    "\u2154": 2.0 / 3,
    "\u215b": 0.125,
    "\u215c": 0.375,
    "\u215d": 0.625,
    "\u215e": 0.875,
}

# Values that read better as fractions than as decimals.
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

# Snapping tolerance. Kept tight on purpose: a loose one silently rewrote
# 1/7 of a cup as 1/8, which is a quiet lie about the quantity.
FRACTION_TOLERANCE = 0.008

_MIXED_RE = re.compile(r"^(\d+)\s+(\d+)\s*/\s*(\d+)")
_FRACTION_RE = re.compile(r"^(\d+)\s*/\s*(\d+)")
# Ranges such as "2-3", "2–3" (en dash) or "2—3" (em dash).
_RANGE_RE = re.compile("^(\\d+(?:[.,]\\d+)?)\\s*[-\u2013\u2014]\\s*(\\d+(?:[.,]\\d+)?)", re.UNICODE)
_DECIMAL_RE = re.compile(r"^(\d+(?:[.,]\d+)?)")


def _looks_decimal(text):
    """True when the author wrote the number with a decimal separator."""
    return "." in text or "," in text


def format_amount(value, prefer_fraction=True):
    """Render a scaled amount the way a person would write it.

    `prefer_fraction` follows how the source line was written: an author
    who typed "1.5" gets "4.5" back, not "4 1/2".
    """
    if value < 0:
        value = 0.0

    whole = int(value)
    remainder = value - whole

    if remainder < 0.005:
        return "%d" % whole

    if prefer_fraction:
        for fraction_value, text in NICE_FRACTIONS:
            if abs(remainder - fraction_value) < FRACTION_TOLERANCE:
                return "%d %s" % (whole, text) if whole else text

    rendered = '{:.2f}'.format(value)
    return rendered.rstrip("0").rstrip(".")


def scale_quantity(text, factor):
    """Multiply the quantity at the start of `text` by `factor`.

    Returns the line unchanged when it does not begin with a number, which
    covers entries like "salt to taste".
    """
    if factor == 1:
        return text

    stripped = text.lstrip()
    padding = text[: len(text) - len(stripped)]

    # A leading typographic fraction, e.g. "1/2 cup" written as a glyph.
    if stripped and stripped[0] in UNICODE_FRACTIONS:
        scaled = UNICODE_FRACTIONS[stripped[0]] * factor
        return padding + format_amount(scaled) + stripped[1:]

    match = _MIXED_RE.match(stripped)
    if match:
        whole, numerator, denominator = (
            int(match.group(1)),
            int(match.group(2)),
            int(match.group(3)),
        )
        if denominator:
            scaled = (whole + float(numerator) / denominator) * factor
            return padding + format_amount(scaled) + stripped[match.end() :]

    match = _FRACTION_RE.match(stripped)
    if match:
        numerator, denominator = int(match.group(1)), int(match.group(2))
        if denominator:
            scaled = (float(numerator) / denominator) * factor
            return padding + format_amount(scaled) + stripped[match.end() :]

    match = _RANGE_RE.match(stripped)
    if match:
        low_text, high_text = match.group(1), match.group(2)
        as_fraction = not (_looks_decimal(low_text) or _looks_decimal(high_text))
        low = float(low_text.replace(",", "."))
        high = float(high_text.replace(",", "."))
        return (
            padding
            + '{}-{}'.format(format_amount(low * factor, as_fraction), format_amount(high * factor, as_fraction))
            + stripped[match.end() :]
        )

    match = _DECIMAL_RE.match(stripped)
    if match:
        amount_text = match.group(1)
        amount = float(amount_text.replace(",", "."))
        return (
            padding
            + format_amount(amount * factor, not _looks_decimal(amount_text))
            + stripped[match.end() :]
        )

    return _scale_embedded(text, factor)


# A quantity that is not at the start of the line: "Flour - 300 g" and
# "Flour, 300 g" are how people actually write ingredients, and scaling
# only leading numbers left those untouched with no explanation.
_EMBEDDED_RE = re.compile(r"(?<![\d.,/])(\d+(?:[.,]\d+)?)(?![\d.,/])", re.UNICODE)

_EMBEDDED_FRACTION_RE = re.compile(r"(?<![\d.,])(\d+)\s*/\s*(\d+)(?![\d.,])", re.UNICODE)


def _scale_embedded(text, factor):
    """Multiply the first standalone number found anywhere in the line.

    Only the first: a line like "2 cups (500 ml)" states one quantity two
    ways, and doubling both is right, but "bake at 200 C for 20 min" would
    be mangled by touching everything. Numbers that look like temperatures
    or times are left alone by the unit check below.
    """
    # A fraction anywhere in the line, e.g. "Flour 1/2 cup".
    fraction = _EMBEDDED_FRACTION_RE.search(text)
    if fraction:
        numerator, denominator = int(fraction.group(1)), int(fraction.group(2))
        if denominator:
            scaled = format_amount((float(numerator) / denominator) * factor)
            return text[: fraction.start()] + scaled + text[fraction.end() :]

    match = _EMBEDDED_RE.search(text)
    if not match:
        return text

    if _UNIT_RE.match(text[match.end() : match.end() + 12]):
        return text

    amount_text = match.group(1)
    amount = float(amount_text.replace(",", "."))
    scaled = format_amount(amount * factor, not _looks_decimal(amount_text))
    return text[: match.start()] + scaled + text[match.end() :]


def scale_recipe(recipe, factor):
    """Return a copy of `recipe` with ingredients and servings scaled."""
    if factor == 1:
        return recipe

    scaled = dict(recipe)
    scaled["ingredients"] = [
        scale_quantity(line, factor) for line in recipe.get("ingredients") or []
    ]

    serves = recipe.get("serves")
    if serves:
        scaled["serves"] = scale_quantity(to_text(serves), factor)

    scaled["scale_factor"] = factor
    return scaled
