"""Small JSON files that keep the program's state between runs.

Timers, the shopping list, where the music stopped: each lives in its own
file under ``config.STATE_DIR`` (the shopping list, which is your data
rather than the program's, under ``config.DATA_DIR``). A file that a
version before 3.0 left in DATA_DIR is moved over on first use. Writes are atomic (a temporary file, then a
rename), so a power cut mid-write leaves the previous version rather than
half a file, and a damaged file is set aside and replaced with the default
instead of stopping the program.
"""

from __future__ import annotations

import json
import os
import threading

from dornix_dashboard import config
from dornix_dashboard.core import paths
from dornix_dashboard.core.utils import get_logger

log = get_logger("State")

_lock = threading.Lock()


# Kept with the user's data, not with the program's state.
DATA_FILES = frozenset(["shopping.json"])


def path_for(name: str) -> str:
    data_dir = config.DATA_DIR
    if name in DATA_FILES:
        return os.path.join(data_dir, name)
    state_dir = getattr(config, "STATE_DIR", None) or data_dir
    path = os.path.join(state_dir, name)
    if state_dir != data_dir:
        path = paths.move_into_place(os.path.join(data_dir, name), path)
    return path


def load(name: str, default=None):
    """The stored value, or ``default`` when there is none or it is broken."""
    return load_file(path_for(name), default)


def load_file(path, default=None):
    """load() for a file elsewhere than the usual folders."""
    if not os.path.isfile(path):
        return default
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as exc:
        log.warning("Could not read %s (%s); starting afresh", path, exc)
        try:
            os.replace(path, path + ".broken")
        except OSError:
            pass
        return default


def save(name: str, value) -> bool:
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
            with open(temporary, "w", encoding="utf-8") as handle:
                json.dump(value, handle, ensure_ascii=False, indent=1, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
            return True
        except (OSError, TypeError, ValueError) as exc:
            log.warning("Could not save %s: %s", path, exc)
            try:
                os.remove(temporary)
            except OSError:
                pass
            return False
