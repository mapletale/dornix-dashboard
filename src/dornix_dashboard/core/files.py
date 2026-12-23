"""Listing folders whose file names may not be valid text."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator

from dornix_dashboard.core.text import is_displayable


def list_names(folder: str) -> list[str]:
    """os.listdir(), sorted, without names that are not valid text.

    One file named in an old code page (cp1251 from a Windows disk) must
    not hide every other file of the folder: neither SQLite, JSON nor Tk
    accepts the lone surrogates Python puts into such a name.
    """
    return sorted(name for name in os.listdir(folder) if is_displayable(name))


def walk(
    top: str,
    followlinks: bool = False,
    onerror: Callable[[str, OSError], None] | None = None,
) -> Iterator[tuple[str, list[str], list[str]]]:
    """os.walk(top) without the names list_names() skips.

    onerror(folder, exception) is told about folders that could not be
    listed, so a caller can tell "empty" from "unreadable".
    """
    try:
        names = list_names(top)
    except OSError as exc:
        if onerror is not None:
            onerror(top, exc)
        return
    dirs: list[str] = []
    files: list[str] = []
    for name in names:
        (dirs if os.path.isdir(os.path.join(top, name)) else files).append(name)
    yield top, dirs, files
    for name in dirs:
        path = os.path.join(top, name)
        if followlinks or not os.path.islink(path):
            yield from walk(path, followlinks, onerror)
