# -*- coding: utf-8 -*-
"""Python 2.7 / 3 compatibility helpers.

The target is Python 2.7. Python 3 is only used for running the logic
checks on a development machine, so everything here is the smallest shim
that keeps one source working on both.
"""
import codecs
import os
import re
import sys
import time

PY2 = sys.version_info[0] == 2

if PY2:
    text_type = unicode  # noqa: F821 - Python 2 builtin
    binary_type = str
    string_types = (str, unicode)  # noqa: F821
    import Queue as queue  # noqa: F401
else:
    text_type = str
    binary_type = bytes
    string_types = (str, bytes)
    import queue  # noqa: F401

FS_ENCODING = sys.getfilesystemencoding() or "utf-8"
if FS_ENCODING.lower() in ("ascii", "ansi_x3.4-1968"):
    # A kiosk started from an init script often has no locale at all.
    # The files on disk are UTF-8 regardless, so decode them as such.
    FS_ENCODING = "utf-8"


def to_text(value, encoding=None):
    """Anything to unicode. Bytes are decoded, never raising."""
    if value is None:
        return u""
    if isinstance(value, text_type):
        return value
    if isinstance(value, binary_type):
        for codec in (encoding or FS_ENCODING, "utf-8"):
            try:
                return value.decode(codec)
            except (UnicodeDecodeError, LookupError):
                continue
        return value.decode("utf-8", "replace")
    try:
        return text_type(value)
    except Exception:
        pass
    if PY2:
        # An exception whose message holds non-ASCII bytes (an IOError
        # naming a Cyrillic file) cannot go through unicode() directly.
        try:
            return to_text(str(value), encoding)
        except Exception:
            pass
        if isinstance(value, BaseException) and value.args:
            return u" ".join(to_text(arg, encoding) for arg in value.args)
    return u""


def to_fs(value):
    """Unicode to filesystem bytes on Python 2; unchanged on Python 3."""
    if value is None:
        return None
    if PY2 and isinstance(value, text_type):
        try:
            return value.encode(FS_ENCODING)
        except UnicodeEncodeError:
            return value.encode("utf-8", "replace")
    return value


def to_utf8(value):
    """Text as UTF-8 bytes on Python 2 (what the database stores)."""
    if value is None:
        return None
    if PY2:
        if isinstance(value, text_type):
            return value.encode("utf-8")
        return str(value)
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def expanduser(path):
    """os.path.expanduser() as text; "~" may be a folder named in Cyrillic."""
    return to_text(os.path.expanduser(to_fs(path)))


def env_text(name, default=u""):
    """An environment variable as text (bytes on Python 2)."""
    value = os.environ.get(to_native(name))
    return to_text(value) if value else default


def is_displayable(name):
    """False for a file name that could not be decoded.

    On Python 2, os.listdir(u"...") returns such a name as a byte string
    instead of unicode; Tk cannot draw it reliably and it does not
    survive a round trip through JSON, so the entry is skipped.
    """
    if isinstance(name, binary_type) and PY2:
        try:
            name.decode("utf-8")
        except UnicodeDecodeError:
            return False
        return True
    try:
        name.encode("utf-8")
    except UnicodeError:
        return False
    return True


def list_names(folder):
    """os.listdir() as text, sorted, without names that are not valid text.

    One file named in an old code page (cp1251 from a Windows disk) must
    not hide every other file of the folder: on Python 2 joining such a
    name to a unicode path raises UnicodeDecodeError.
    """
    return sorted(to_text(name) for name in os.listdir(folder) if is_displayable(name))


def walk(top, followlinks=False, onerror=None):
    """os.walk(top) for text paths; see list_names() for what is skipped.

    onerror(folder, exception) is told about folders that could not be
    listed, so a caller can tell "empty" from "unreadable".
    """
    try:
        names = list_names(top)
    except EnvironmentError as exc:
        if onerror is not None:
            onerror(top, exc)
        return
    dirs, files = [], []
    for name in names:
        (dirs if os.path.isdir(os.path.join(top, name)) else files).append(name)
    yield top, dirs, files
    for name in dirs:
        path = os.path.join(top, name)
        if followlinks or not os.path.islink(path):
            for entry in walk(path, followlinks, onerror):
                yield entry


def python_source(data):
    """Python source bytes ready for compile(), read as UTF-8.

    A settings file without a "coding" line is UTF-8 all the same (that is
    what every editor writes); Python 2 would take each byte of a Cyrillic
    folder name for a character of its own.
    """
    if not PY2 or data.startswith(codecs.BOM_UTF8):
        return data
    for line in data.splitlines()[:2]:
        if re.match(b"^[ \\t\\f]*#.*?coding[:=][ \\t]*[-\\w.]+", line):
            return data
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    return codecs.BOM_UTF8 + data


def keep_from_children():
    """Mark every open file and socket close-on-exec, before the program
    replaces itself: Python 2 leaves them open, and the new copy would hold
    the old one's sound server and display connections for good."""
    try:
        import fcntl

        numbers = [int(name) for name in os.listdir("/proc/self/fd")]
    except (ImportError, EnvironmentError, ValueError):
        return
    for number in numbers:
        if number > 2:
            try:
                flags = fcntl.fcntl(number, fcntl.F_GETFD)
                fcntl.fcntl(number, fcntl.F_SETFD, flags | fcntl.FD_CLOEXEC)
            except EnvironmentError:
                pass  # the listing's own handle, closed by now


if PY2:
    # The same object Python 3 offers as subprocess.DEVNULL: opened once,
    # never closed, shared by every child process.
    DEVNULL = open(os.devnull, "r+b")
else:
    from subprocess import DEVNULL  # noqa: F401


# Long-lived children (xbindkeys, caffeinate) must not inherit our open
# files and sockets; Windows cannot combine this with redirected output.
CLOSE_FDS = os.name == "posix"


def monotonic():
    """Seconds that only go forward, whatever is done to the clock."""
    if hasattr(time, "monotonic"):
        return time.monotonic()
    return os.times()[4]  # times(2): since boot, on Linux


def replace_file(source, target):
    """os.replace(): move `source` over `target`, atomically where possible."""
    if hasattr(os, "replace"):
        os.replace(source, target)
        return
    if sys.platform == "win32" and os.path.exists(target):
        # rename() refuses to overwrite on Windows; this is the only gap.
        os.remove(target)
    os.rename(source, target)


def start_daemon(target, args=(), name=None):
    """Start a daemon thread (Thread(daemon=True) is Python 3.3+)."""
    import threading

    thread = threading.Thread(target=target, args=args, name=name)
    thread.daemon = True
    thread.start()
    return thread


try:
    from shlex import quote as shell_quote  # noqa: F401 - Python 3.3+
except ImportError:
    from pipes import quote as shell_quote  # noqa: F401


def makedirs(path):
    """os.makedirs(path, exist_ok=True)."""
    try:
        os.makedirs(path)
    except OSError:
        if not os.path.isdir(path):
            raise


def which(command):
    """shutil.which() for Python 2: the full path of a program, or None."""
    try:
        from shutil import which as _which
    except ImportError:
        _which = None
    if _which is not None:
        return _which(command)
    if os.path.dirname(command):
        return command if os.access(command, os.X_OK) and not os.path.isdir(command) else None
    extensions = [""]
    if sys.platform == "win32":
        extensions += os.environ.get("PATHEXT", ".EXE;.BAT;.CMD").lower().split(";")
    for folder in os.environ.get("PATH", os.defpath).split(os.pathsep):
        for extension in extensions:
            path = os.path.join(folder.strip('"'), command + extension)
            if os.path.isfile(path) and os.access(path, os.X_OK):
                return path
    return None


# -- URLs and HTTP --------------------------------------------------------------

if PY2:
    import urllib2 as urllib_request  # noqa: F401
    import urllib2 as urllib_error  # noqa: F401
    from urllib import quote as _quote, urlencode as _urlencode
else:
    import urllib.request as urllib_request  # noqa: F401
    import urllib.error as urllib_error  # noqa: F401
    from urllib.parse import quote as _quote, urlencode as _urlencode


def to_native(value):
    """The `str` type of this Python: UTF-8 bytes on 2, text on 3.

    For what the standard library insists on having as `str`: HTTP
    header names and values, URLs handed to urllib2, environment values.
    """
    if value is None:
        return None
    if PY2:
        return value.encode("utf-8") if isinstance(value, text_type) else str(value)
    return to_text(value)


def urlencode(query):
    """urlencode() that also takes non-ASCII text on Python 2."""
    items = query.items() if hasattr(query, "items") else query
    return _urlencode([(to_native(k), to_native(v)) for k, v in items])


def quote(text, safe="/"):
    """quote() that also takes non-ASCII text on Python 2."""
    return to_text(_quote(to_native(text), safe=to_native(safe)))


class _TextOutput(object):
    """sys.stdout that takes any text; see print_any_text()."""

    def __init__(self, stream, encoding):
        self._stream = stream
        self._encoding = encoding

    def write(self, text):
        if not isinstance(text, bytes):
            text = text.encode(self._encoding, "replace")
        self._stream.write(text)

    def __getattr__(self, name):
        return getattr(self._stream, name)


def print_any_text():
    """Make print() safe for every character.

    Python 2 prints unicode as ASCII when the output goes to a pipe or a
    file ("--check-sound > report.txt"), and one Cyrillic letter in a path
    then ended the command with a traceback.
    """
    if PY2 and not isinstance(sys.stdout, _TextOutput):
        encoding = getattr(sys.stdout, "encoding", None)
        sys.stdout = _TextOutput(sys.stdout, encoding or "utf-8")


UTF8_LOCALES = ("C.UTF-8", "C.utf8", "en_US.UTF-8", "en_GB.UTF-8", "ru_RU.UTF-8")


def ensure_utf8_locale(script=None, argv=None, module=None):
    """Restart ``script`` (or ``python -m module``) once under a UTF-8
    locale when started without one.

    Python 2 fixes the file-name encoding when it starts, from the
    locale. A kiosk launched by an init script or cron often has none
    ("C" / ASCII), and then any Cyrillic file or folder name fails. The
    first UTF-8 locale this system has is used; the user's own locale is
    left alone whenever it is already UTF-8. Does nothing on Python 3.
    """
    if not PY2:
        return
    import codecs
    import locale

    try:
        if codecs.lookup(sys.getfilesystemencoding() or "ascii").name != "ascii":
            return
    except LookupError:
        pass
    if os.environ.get("DASHBOARD_LOCALE_RETRY"):
        sys.stderr.write("Warning: no UTF-8 locale; non-English file names may fail\n")
        return
    for name in UTF8_LOCALES:
        try:
            locale.setlocale(locale.LC_CTYPE, str(name))
        except locale.Error:
            continue
        env = dict(os.environ)
        env[str("LC_ALL")] = str(name)
        env[str("DASHBOARD_LOCALE_RETRY")] = str("1")
        if module:
            # The installed package: run it by name, with its folder on
            # the path in case it was found through sys.path only.
            args = [sys.executable, "-m", module]
            here = os.path.abspath(__file__)  # <parent>/dornix_dashboard/core/compat.py
            parent = os.path.dirname(os.path.dirname(os.path.dirname(here)))
            old_path = env.get(str("PYTHONPATH"))
            env[str("PYTHONPATH")] = str(os.pathsep.join([parent] + ([old_path] if old_path else [])))
        else:
            args = [sys.executable, os.path.abspath(script)]
        args += list(sys.argv[1:] if argv is None else argv)
        args = [to_native(arg) for arg in args]
        os.execve(sys.executable, args, env)
    sys.stderr.write("Warning: no UTF-8 locale installed; non-English file names may fail\n")
