"""Text helpers.

Everything inside the application is ``str``. Bytes only arrive from a few
places (subprocess output, old database rows, odd file names) and go
through :func:`to_text` once, at the edge.
"""

from __future__ import annotations

import sys

FS_ENCODING = sys.getfilesystemencoding() or "utf-8"


def to_text(value: object, encoding: str | None = None) -> str:
    """Return *value* as ``str`` without ever raising.

    ``None`` becomes ``""``; bytes are decoded (file-system encoding, then
    UTF-8, then UTF-8 with replacement); anything else goes through ``str``.
    """
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (bytes, bytearray)):
        for codec in (encoding or FS_ENCODING, "utf-8"):
            try:
                return bytes(value).decode(codec)
            except (UnicodeDecodeError, LookupError):
                continue
        return bytes(value).decode("utf-8", "replace")
    try:
        return str(value)
    except Exception:
        return ""


def is_displayable(name: str) -> bool:
    """False for a file name that was not valid in the file-system encoding.

    Python 3 maps such bytes to lone surrogates ("surrogateescape"). Tk
    cannot draw them and they do not round-trip through JSON, so those
    entries are skipped with a warning rather than shown as garbage.
    """
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True
