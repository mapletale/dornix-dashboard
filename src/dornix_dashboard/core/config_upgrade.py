# -*- coding: utf-8 -*-
"""Keep the personal settings file in step with the program.

A newer version may add settings. On start-up every setting that the
personal file does not mention yet - neither set nor commented out - is
appended to it as a commented-out line with its default value and the
explanation from config.py, under a header naming the version. Nothing
that is already in the file is changed, so values keep working exactly as
before; a copy of the previous file is kept next to it.

When there is no personal file at all, ``create()`` writes one with every
setting commented out (``dornix-dashboard --init-config``, and the first
start).
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import ast
import os
import re
import shutil
import time

from dornix_dashboard import __version__, config
from dornix_dashboard.core.compat import replace_file, string_types
from dornix_dashboard.core.utils import get_logger

log = get_logger("Config")

# Derived values and paths of the program itself: not settings.
INTERNAL = frozenset(
    [
        "APP_NAME",
        "BASE_DIR",
        "HOME_DIR",
        "ASSETS_DIR",
        "AUDIO_DIR",
        "LEGACY_ROOT",
        "CONFIG_DIR",
        "PERSONAL_CONFIG",
        "WEATHER_LOCATION",
    ]
)

HEADER = (
    "# -*- coding: utf-8 -*-\n"
    "# Personal settings for dornix-dashboard. Only values that differ from\n"
    '# the defaults need to be here: remove the "#" in front of a line and\n'
    "# change its value. The Settings screen writes its own block at the end\n"
    "# of this file. Every setting is explained in the program's config.py.\n"
)

ADDED_HEADER = (
    "# --- Added by dornix-dashboard %s on %s ---------------------------\n"
    "# Settings this file did not mention yet, with their default values.\n"
    "# They are commented out: the defaults apply until you change them.\n"
)


CREATED_HEADER = (
    "# --- Every setting of dornix-dashboard %s, with its default value ---\n"
    "# (written on %s). Settings that later versions add are appended\n"
    "# below on their first start, also commented out.\n"
)


def _source_path():
    return os.path.join(os.path.dirname(os.path.abspath(config.__file__)), "config.py")


def documented_settings():
    """[(name, [comment lines])] in the order config.py defines them."""
    with open(_source_path(), "rb") as handle:
        source = handle.read()
    lines = source.decode("utf-8").splitlines()
    tree = ast.parse(source)
    found = []
    seen = set()
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        name = target.id
        if not name.isupper() or name in INTERNAL or name in seen:
            continue
        seen.add(name)
        comments = []
        index = node.lineno - 2
        while index >= 0 and lines[index].lstrip().startswith("#"):
            text = lines[index].strip()
            if set(text) <= set("#-= ") or text.startswith("# ----"):
                break
            comments.insert(0, text)
            index -= 1
        inline = lines[node.lineno - 1].split("  # ", 1)
        if len(inline) == 2:
            comments.append("# " + inline[1].strip())
        found.append((name, comments[-12:]))
    return found


def _home_relative(value):
    home = config.HOME_DIR
    if isinstance(value, string_types) and home and value.startswith(home + os.sep):
        return "~" + value[len(home) :]
    if isinstance(value, list):
        return [_home_relative(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_home_relative(item) for item in value)
    return value


def _literal(value):
    # The same notation the Settings screen writes.
    from dornix_dashboard.core.settings_store import literal

    return literal(_home_relative(value))


def mentioned(text):
    """Setting names that the file sets or mentions in a commented line."""
    return set(
        re.findall(r"^[ \t]*#?[ \t]*([A-Z][A-Z0-9_]*)[ \t]*(?:=|\.append|\.extend|\+=)", text, re.M)
    )


def missing_block(text, today=None, header=ADDED_HEADER):
    """(block to append for ``text``, names in it); ("", []) when nothing
    is missing."""
    defaults = getattr(config, "_defaults_snapshot", {})
    known = mentioned(text)
    parts = []
    names = []
    for name, comments in documented_settings():
        if name in known or name not in defaults:
            continue
        value = _literal(defaults[name]).splitlines()
        entry = list(comments)
        entry.append("# %s = %s" % (name, value[0]))
        entry.extend("#     " + line.lstrip() if line.strip() else "#" for line in value[1:])
        parts.append("\n".join(entry))
        names.append(name)
    if not parts:
        return "", []
    today = today or time.strftime("%Y-%m-%d")
    return header % (__version__, today) + "\n" + "\n\n".join(parts) + "\n", names


def _split_settings_block(text):
    from dornix_dashboard.core.settings_store import BLOCK_START

    index = text.find(BLOCK_START)
    if index < 0:
        return text, ""
    return text[:index], text[index:]


def _write(path, text, mode_from=None):
    """Atomic write; the new file keeps the permissions of ``mode_from``
    (a settings file may hold an API key and be private)."""
    temporary = path + ".tmp"
    with open(temporary, "wb") as handle:
        handle.write(text.encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())
    if mode_from:
        shutil.copymode(mode_from, temporary)
    replace_file(temporary, path)


def upgrade(path=None):
    """Append the settings ``path`` does not mention yet. Returns the
    number of settings added (0 when nothing was missing or the file is
    not ours to write)."""
    path = path or config.PERSONAL_CONFIG
    if not path or not os.path.isfile(path):
        return 0
    try:
        with open(path, "rb") as handle:
            original = handle.read().decode("utf-8")
    except (EnvironmentError, UnicodeDecodeError) as exc:
        log.warning("Cannot read %s to add new settings: %s", path, exc)
        return 0
    block, names = missing_block(original)
    if not block:
        return 0
    if not os.access(path, os.W_OK) or not os.access(os.path.dirname(path) or ".", os.W_OK):
        log.info("%s is read-only; new settings not added", path)
        return 0
    body, settings_block = _split_settings_block(original)
    text = body.rstrip("\n") + "\n\n" + block
    if settings_block:
        text += "\n" + settings_block
    backup = "%s.bak-%s" % (path, __version__)
    try:
        if not os.path.exists(backup):
            shutil.copy2(path, backup)
        _write(path, text, mode_from=path)
    except EnvironmentError as exc:
        log.warning("Cannot add new settings to %s: %s", path, exc)
        return 0
    log.info("Added %d new setting(s), commented out, to %s (backup: %s)", len(names), path, backup)
    return len(names)


def create(path=None, force=False):
    """Write a settings file with every setting commented out. Returns the
    path, or None when one exists already (and force is False)."""
    path = path or os.path.join(config.CONFIG_DIR, "config.py")
    if os.path.exists(path) and not force:
        return None
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    _write(path, HEADER + "\n" + missing_block("", header=CREATED_HEADER)[0])
    if os.name == "posix":
        os.chmod(path, 0o600)  # it may get an API key later
    return path
