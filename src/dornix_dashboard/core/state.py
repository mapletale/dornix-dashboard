# -*- coding: utf-8 -*-
"""Small JSON files that keep the program's state between runs.

Timers, the shopping list, where the music stopped: each lives in its own
file under ``config.STATE_DIR`` (the shopping list, which is your data
rather than the program's, under ``config.DATA_DIR``). A file that a
version before 3.0 left in DATA_DIR is moved over on first use. Writes are atomic (a temporary file, then a
rename), so a power cut mid-write leaves the previous version rather than
half a file, and a damaged file is set aside and replaced with the default
instead of stopping the program.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import json
import os
import threading

from dornix_dashboard import config
from dornix_dashboard.core import paths
from dornix_dashboard.core.utils import get_logger
import io
from dornix_dashboard.core.compat import replace_file, to_text

log = get_logger("State")

_lock = threading.Lock()


# Kept with the user's data, not with the program's state.
DATA_FILES = frozenset(["shopping.json"])


def path_for(name):
    data_dir = config.DATA_DIR
    if name in DATA_FILES:
        return os.path.join(data_dir, name)
    state_dir = getattr(config, "STATE_DIR", None) or data_dir
    path = os.path.join(state_dir, name)
    if state_dir != data_dir:
        path = paths.move_into_place(os.path.join(data_dir, name), path)
    return path


def load(name, default=None):
    """The stored value, or ``default`` when there is none or it is broken."""
    return load_file(path_for(name), default)


def load_file(path, default=None):
    """load() for a file elsewhere than the usual folders."""
    if not os.path.isfile(path):
        return default
    try:
        with io.open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (EnvironmentError, ValueError) as exc:
        log.warning("Could not read %s (%s); starting afresh", path, exc)
        try:
            replace_file(path, path + ".broken")
        except EnvironmentError:
            pass
        return default


def save(name, value):
    """Store ``value`` (anything JSON can hold). Returns False on failure."""
    return save_file(path_for(name), value)


def save_file(path, value):
    """save() for a file elsewhere than the usual folders."""
    temporary = path + ".tmp"
    with _lock:
        try:
            folder = os.path.dirname(path)
            if folder and not os.path.isdir(folder):
                os.makedirs(folder)
            with io.open(temporary, "w", encoding="utf-8") as handle:
                # json.dumps() gives bytes on Python 2 when all is ASCII;
                # the text file wants unicode either way.
                text = json.dumps(value, ensure_ascii=False, indent=1, sort_keys=True)
                handle.write(to_text(text))
                handle.flush()
                os.fsync(handle.fileno())
            replace_file(temporary, path)
            return True
        except (EnvironmentError, TypeError, ValueError) as exc:
            log.warning("Could not save %s: %s", path, exc)
            try:
                os.remove(temporary)
            except EnvironmentError:
                pass
            return False
