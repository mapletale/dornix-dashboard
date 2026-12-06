#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Keep the translations in step with the code.

    python tools/i18n.py extract            print a .pot of every string
    python tools/i18n.py update ru          add new strings to core/locale/ru.po
    python tools/i18n.py check [ru ...]     list strings without a translation

Strings are found by reading the source with the ast module, so it sees
exactly what Python sees: _("..."), N_("..."), gettext("..."),
ngettext("one", "many", n), pgettext("context", "...") and
npgettext("context", "one", "many", n). The first arguments must be
string literals (adjacent literals are joined, as Python joins them).

`update` keeps every existing translation, adds new strings with an empty
msgstr and drops strings the code no longer uses. Nothing else is
needed: the program reads .po files directly.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import ast
import os
import sys
import io

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from dornix_dashboard.core.compat import string_types, to_text  # noqa: E402

# The package folder: source references in the .po files are relative to it.
ROOT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "dornix_dashboard"
)
LOCALE_DIR = os.path.join(ROOT, "core", "locale")
SOURCE_DIRS = ("core", "services", "ui")
SOURCE_FILES = ("cli.py", "config.py")
SKIP = ("vendor", "__pycache__", "tests")

# function name -> (index of context or None, index of msgid, index of plural or None)
KEYWORDS = {
    "_": (None, 0, None),
    "N_": (None, 0, None),
    "NC_": (0, 1, None),
    "gettext": (None, 0, None),
    "ngettext": (None, 0, 1),
    "pgettext": (0, 1, None),
    "npgettext": (0, 1, 2),
}


def source_files():
    for name in SOURCE_FILES:
        yield os.path.join(ROOT, name)
    for folder in SOURCE_DIRS:
        for base, dirs, files in os.walk(os.path.join(ROOT, folder)):
            dirs[:] = sorted(d for d in dirs if d not in SKIP)
            for name in sorted(files):
                if name.endswith(".py"):
                    yield os.path.join(base, name)


def _literal(node):
    """The text of a string literal node (Python 2 and 3 trees), else None."""
    constant = getattr(ast, "Constant", None)
    if constant is not None and isinstance(node, constant):
        value = node.value
    elif isinstance(node, ast.Str):  # Python 2, and 3 before 3.8
        value = node.s
    else:
        return None
    return to_text(value) if isinstance(value, string_types) else None


def messages():
    """[(context, msgid, plural, [locations])] in order of first use."""
    found = {}
    order = []
    for path in source_files():
        # Bytes: Python 2 refuses to parse unicode that has a coding line.
        with open(path, "rb") as handle:
            tree = ast.parse(handle.read(), path)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if name not in KEYWORDS:
                continue
            ctx_i, id_i, plural_i = KEYWORDS[name]
            args = node.args
            if len(args) <= max(i for i in (ctx_i, id_i, plural_i) if i is not None):
                continue
            msgid = _literal(args[id_i])
            context = _literal(args[ctx_i]) if ctx_i is not None else None
            plural = _literal(args[plural_i]) if plural_i is not None else None
            if msgid is None or (ctx_i is not None and context is None):
                continue
            key = (context, msgid)
            location = "%s:%d" % (os.path.relpath(path, ROOT).replace(os.sep, "/"), node.lineno)
            if key not in found:
                found[key] = [context, msgid, plural, []]
                order.append(key)
            found[key][3].append(location)
    # The weekday and month tables are marked N_() but shown through
    # pgettext for dates; core/i18n.py lists them for us.
    sys.path.insert(0, os.path.dirname(ROOT))
    from dornix_dashboard.core import i18n

    for context, msgid in i18n.extra_messages():
        key = (context, msgid)
        if key not in found:
            found[key] = [context, msgid, None, ["core/i18n.py"]]
            order.append(key)
    return [tuple(found[k]) for k in order]


def quote(text):
    escaped = (
        text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
    )
    if "\\n" in escaped and len(escaped) > 60:
        parts = escaped.split("\\n")
        lines = [part + "\\n" for part in parts[:-1]] + ([parts[-1]] if parts[-1] else [])
        return '""\n' + "\n".join('"%s"' % line for line in lines)
    return '"%s"' % escaped


def render_entry(context, msgid, plural, locations, translation=None, nplurals=2):
    lines = []
    for start in range(0, len(locations), 4):
        lines.append("#: " + " ".join(locations[start : start + 4]))
    if any("{" in text for text in (msgid, plural or "")):
        lines.append("#, python-brace-format")
    if context is not None:
        lines.append("msgctxt " + quote(context))
    lines.append("msgid " + quote(msgid))
    if plural is not None:
        lines.append("msgid_plural " + quote(plural))
        forms = translation if isinstance(translation, list) else []
        for index in range(nplurals):
            value = forms[index] if index < len(forms) else ""
            lines.append("msgstr[%d] %s" % (index, quote(value)))
    else:
        lines.append("msgstr " + quote(translation if isinstance(translation, string_types) else ""))
    return "\n".join(lines)


POT_HEADER = """# Translations for dornix-dashboard.
msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\\n"
"Content-Transfer-Encoding: 8bit\\n"
"""


def extract():
    entries = [render_entry(*entry) for entry in messages()]
    return POT_HEADER + "\n" + "\n\n".join(entries) + "\n"


def _read_po(path):
    """(header text, {(context, msgid): translation})"""
    sys.path.insert(0, os.path.dirname(ROOT))
    from dornix_dashboard.core.i18n import parse_po

    with io.open(path, encoding="utf-8") as handle:
        text = handle.read()
    header_end = text.find("\n\n")
    header = text[:header_end] if header_end > 0 else text
    catalog, _headers = parse_po(text)
    return header, catalog


def _nplurals(header):
    import re

    match = re.search(r"nplurals\s*=\s*(\d+)", header)
    return int(match.group(1)) if match else 2


def update(code):
    path = os.path.join(LOCALE_DIR, code + ".po")
    header, catalog = _read_po(path)
    nplurals = _nplurals(header)
    entries = []
    for context, msgid, plural, locations in messages():
        key = msgid if context is None else context + "\x04" + msgid
        translation = catalog.get(key)
        if plural is not None and isinstance(translation, string_types):
            translation = [translation]
        entries.append(render_entry(context, msgid, plural, locations, translation, nplurals))
    with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(header.rstrip("\n") + "\n\n" + "\n\n".join(entries) + "\n")
    return path


def missing(code):
    path = os.path.join(LOCALE_DIR, code + ".po")
    header, catalog = _read_po(path)
    nplurals = _nplurals(header)
    result = []
    for context, msgid, plural, locations in messages():
        key = msgid if context is None else context + "\x04" + msgid
        translation = catalog.get(key)
        if plural is not None:
            forms = translation if isinstance(translation, list) else []
            if len(forms) < nplurals or not all(forms):
                result.append((msgid, locations[0]))
        elif not translation:
            result.append((msgid, locations[0]))
    return result


def _fields(text):
    import string

    try:
        return sorted(
            {
                name
                for _lit, name, _spec, _conv in string.Formatter().parse(text)
                if name is not None
            }
        )
    except ValueError:
        return None


def placeholder_errors(code):
    """Translations whose {placeholders} differ from the English."""
    path = os.path.join(LOCALE_DIR, code + ".po")
    _header, catalog = _read_po(path)
    errors = []
    for context, msgid, plural, locations in messages():
        if "{" not in msgid and "{" not in (plural or ""):
            continue
        key = msgid if context is None else context + "\x04" + msgid
        translation = catalog.get(key)
        if not translation:
            continue
        wanted = _fields(msgid)
        if wanted is None:
            continue  # a literal brace, not a format string
        forms = translation if isinstance(translation, list) else [translation]
        for form in forms:
            got = _fields(form)
            # A plural form may leave out {n} ("one minute"), but must not
            # invent fields the code does not pass.
            if got is None or not set(got) <= set(wanted) or (plural is None and got != wanted):
                errors.append((msgid, form, locations[0]))
    return errors


def languages():
    return sorted(name[:-3] for name in os.listdir(LOCALE_DIR) if name.endswith(".po"))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in ("extract", "update", "check"):
        print(__doc__)
        return 2
    command, codes = argv[0], argv[1:]
    if command == "extract":
        sys.stdout.write(extract())
        return 0
    if command == "update":
        for code in codes or languages():
            print("updated", update(code))
        return 0
    failed = 0
    for code in codes or languages():
        gaps = missing(code)
        for msgid, where in gaps:
            print("%s: %s  (%s)" % (code, msgid.replace("\n", "\\n"), where))
        failed += len(gaps)
        for msgid, form, where in placeholder_errors(code):
            print("%s: placeholders differ: %r -> %r  (%s)" % (code, msgid, form, where))
            failed += 1
    print("%d problem(s)" % failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
