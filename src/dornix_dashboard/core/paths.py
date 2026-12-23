# -*- coding: utf-8 -*-
"""Per-user folders, and moving files left where older versions put them.

Linux and other XDG systems follow the XDG Base Directory specification:

    config  $XDG_CONFIG_HOME or ~/.config        /dornix-dashboard
    data    $XDG_DATA_HOME   or ~/.local/share   /dornix-dashboard
    state   $XDG_STATE_HOME  or ~/.local/state   /dornix-dashboard
    cache   $XDG_CACHE_HOME  or ~/.cache         /dornix-dashboard

Windows uses %APPDATA% for settings and %LOCALAPPDATA% for the rest; macOS
uses ~/Library/Application Support (and ~/Library/Caches for the cache).
Nothing here writes outside the user's home folder.

This module must not import config: config imports it.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import os
import shutil
import sys

from dornix_dashboard.core.compat import expanduser, to_text

APP_NAME = "dornix-dashboard"
# The name used by versions before 3.0, when the project was called
# Smart Dashboard. Its folders are taken over on the first start.
LEGACY_APP_NAME = "smart-dashboard"
KINDS = ("config", "data", "state", "cache")

_XDG = {
    "config": ("XDG_CONFIG_HOME", (".config",)),
    "data": ("XDG_DATA_HOME", (".local", "share")),
    "state": ("XDG_STATE_HOME", (".local", "state")),
    "cache": ("XDG_CACHE_HOME", (".cache",)),
}


def home():
    return expanduser("~")


def user_dir(kind, platform=None, environ=None, name=APP_NAME):
    """The per-user folder of this program for ``kind`` (see KINDS)."""
    if kind not in KINDS:
        raise ValueError(kind)
    platform = platform or sys.platform
    environ = os.environ if environ is None else environ
    if platform == "win32":
        variable = "APPDATA" if kind == "config" else "LOCALAPPDATA"
        fallback = ("AppData", "Roaming") if kind == "config" else ("AppData", "Local")
        base = to_text(environ.get(variable)) or os.path.join(home(), *fallback)
        if kind == "cache":
            return os.path.join(base, name, "cache")
        if kind == "state":
            return os.path.join(base, name, "state")
        return os.path.join(base, name)
    if platform == "darwin":
        if kind == "cache":
            return os.path.join(home(), "Library", "Caches", name)
        base = os.path.join(home(), "Library", "Application Support", name)
        return os.path.join(base, "state") if kind == "state" else base
    variable, fallback = _XDG[kind]
    base = to_text(environ.get(variable))
    # The specification says a relative path in these variables is invalid
    # and must be ignored.
    if not base or not os.path.isabs(base):
        base = os.path.join(home(), *fallback)
    return os.path.join(base, name)


def adopted_user_dir(kind, platform=None, environ=None):
    """Like user_dir, but first renames the folder of the same kind that
    the program used under its old name (smart-dashboard), when only that
    one exists. Falls back to the old folder if it cannot be renamed."""
    new = user_dir(kind, platform, environ)
    old = user_dir(kind, platform, environ, name=LEGACY_APP_NAME)
    return move_into_place(old, new)


def move_into_place(old, new):
    """Move ``old`` (a file or folder) to ``new`` when only the old one
    exists. Returns the path to use: ``new`` after a successful move or
    when there was nothing to move, ``old`` when moving failed (the file
    then stays where it was and keeps working)."""
    if not old or os.path.abspath(old) == os.path.abspath(new):
        return new
    if os.path.exists(new) or not os.path.exists(old):
        return new
    try:
        folder = os.path.dirname(new)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        shutil.move(old, new)
        return new
    except (IOError, OSError):
        return old
