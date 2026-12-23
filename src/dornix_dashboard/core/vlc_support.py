# -*- coding: utf-8 -*-
"""Loading of the VLC bindings.

python-vlc ships with the dashboard (core/vendor/vlc.py); a pip-installed
python-vlc takes precedence if present. libVLC itself comes from the
installed VLC player, or from a VLC unpacked into the project's vlc/
folder (see _bundled_libvlc).

The dashboard still starts without libVLC (recipes, timers, news and the
weather keep working); playback views then show a clear message instead.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import inspect
import os
import re
import sys

from dornix_dashboard import config
from dornix_dashboard.core.compat import expanduser, to_fs, to_text
from dornix_dashboard.core.utils import get_logger

log = get_logger("Vlc")

if not hasattr(inspect, "signature"):
    # python-vlc calls inspect.signature() in a few places; it only exists
    # from Python 3.3. A stand-in with the one attribute it reads covers
    # every call site at once.
    class _Signature(object):
        def __init__(self, func):
            spec = inspect.getargspec(func)
            self.parameters = dict((name, None) for name in spec.args)

    inspect.signature = _Signature


def _bundled_libvlc():
    """Use a VLC unpacked into VLC_DIR (default: a vlc/ folder in DATA_DIR).

    Meant for Windows, where the "zip" build of VLC from videolan.org can
    simply be extracted there instead of installing VLC. python-vlc reads
    the two environment variables set here; an installed VLC is used when
    the folder does not exist.
    """
    folder = getattr(config, "VLC_DIR", None)
    if not folder:
        return None
    folder = expanduser(folder)
    if not os.path.isdir(folder):
        return None
    if sys.platform == "win32":
        names = ["libvlc.dll"]
    elif sys.platform == "darwin":
        names = ["lib/libvlc.dylib", "Contents/MacOS/lib/libvlc.dylib", "libvlc.dylib"]
    else:
        names = ["libvlc.so", "libvlc.so.5", "lib/libvlc.so", "lib/libvlc.so.5"]
    library = None
    for name in names:
        candidate = os.path.join(folder, *name.split("/"))
        if os.path.isfile(candidate):
            library = candidate
            break
    if library is None:
        log.warning("%s has no %s; using the installed VLC", folder, names[0])
        return None
    # Environment values must be native strings on Python 2.
    os.environ.setdefault(str("PYTHON_VLC_LIB_PATH"), to_fs(library))
    for plugins in (
        os.path.join(folder, "plugins"),
        os.path.join(os.path.dirname(library), "plugins"),
        os.path.join(folder, "Contents", "MacOS", "plugins"),
    ):
        if os.path.isdir(plugins):
            os.environ.setdefault(str("PYTHON_VLC_MODULE_PATH"), to_fs(plugins))
            break
    if hasattr(os, "add_dll_directory"):  # Windows, Python 3.8+
        try:
            os.add_dll_directory(os.path.dirname(library))
        except EnvironmentError:
            pass
    log.info("Using the VLC in %s", folder)
    return library


_bundled_libvlc()

VLC_ERROR = None
try:
    try:
        import vlc  # a pip-installed python-vlc (or the tests' stand-in)
    except ImportError:
        from dornix_dashboard.core.vendor import vlc  # the copy shipped with the dashboard
    # Without libVLC python-vlc may still import, bound to nothing: every
    # call would then fail later. Treat that as "no VLC" right here.
    if getattr(vlc, "dll", None) is not None and not hasattr(vlc.dll, "libvlc_new"):
        raise ImportError("libVLC (the VLC player) was not found")
    HAS_VLC = True
except (ImportError, EnvironmentError, NotImplementedError, SystemExit) as exc:
    # NotImplementedError / SystemExit: python-vlc found no libVLC.
    vlc = None
    HAS_VLC = False
    VLC_ERROR = exc
    log.error(
        "VLC unavailable (%s). Install the VLC player (videolan.org, or "
        "`sudo apt-get install vlc`); audio and video will not play.",
        exc,
    )


def release_media(media):
    """Give back a media object. libVLC counts references: the one from
    media_new() (the player holds its own after set_media()) and the one
    from get_media() are ours, and python-vlc never drops them."""
    try:
        if media is not None:
            media.release()
    except Exception:
        log.debug("Could not release a media object", exc_info=True)


def libvlc_version():
    """(major, minor) of the libVLC in use, or None."""
    if not HAS_VLC:
        return None
    try:
        text = vlc.libvlc_get_version()
        if isinstance(text, bytes):
            text = text.decode("ascii", "replace")
        match = re.match(r"\s*(\d+)\.(\d+)", text)
        return (int(match.group(1)), int(match.group(2))) if match else None
    except Exception:
        return None


def _weak_cpu():
    """An Atom-class processor (the netbooks this dashboard started on)."""
    try:
        with open("/proc/cpuinfo", "rb") as handle:
            text = handle.read(8192).decode("ascii", "replace").lower()
    except EnvironmentError:
        return False
    return "atom" in text


def video_args(version=None):
    """libVLC options for films and streams from the VIDEO_* settings.

    Option names follow the libVLC version: VLC 2.0 calls its decoder
    "ffmpeg", 2.1 and later "avcodec", and libVLC refuses to start at all
    when given an option it does not know.
    """
    args = []
    output = to_text(getattr(config, "VIDEO_OUTPUT", "") or "").strip()
    if output:
        if re.match(r"^[A-Za-z0-9_-]+$", output):
            args.append("--vout=%s" % output)
        else:
            log.warning("Ignoring VIDEO_OUTPUT=%r", output)
    fast = getattr(config, "VIDEO_FAST_DECODING", "auto")
    if fast == "auto":
        fast = _weak_cpu()
    if fast:
        version = version or libvlc_version() or (3, 0)
        prefix = "ffmpeg" if version < (2, 1) else "avcodec"
        # Like mpv's --vd-lavc-fast --vd-lavc-skiploopfilter=nonref: the
        # deblocking of frames nothing else refers to is skipped, which
        # costs little to the eye and a lot less CPU on H.264.
        args += ["--%s-fast" % prefix, "--%s-skiploopfilter=1" % prefix]
    return args
