# -*- coding: utf-8 -*-
"""Keep the screen on while the dashboard runs.

A wall or kitchen display that blanks after ten minutes is useless, so the
dashboard asks the OS not to. Each platform has its own way; anything that
is not available is skipped silently (it is a convenience, not a need).

* Windows: SetThreadExecutionState, released automatically on exit.
* macOS:   ``caffeinate -d -w <our pid>``, which exits with us.
* X11:     ``xset s off -dpms`` (the X server forgets it on restart).
* Wayland / other Linux: ``systemd-inhibit --what=idle`` for as long as we
  run; GNOME, KDE and most compositors honour the idle inhibitor.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import os
import subprocess
import sys
import time

from dornix_dashboard.core.utils import get_logger, run_with_timeout, which
from dornix_dashboard.core.compat import CLOSE_FDS, DEVNULL, to_text

log = get_logger("KeepAwake")

_children = []


def _spawn(cmd):
    try:
        _children.append(
            subprocess.Popen(
                cmd, stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL, close_fds=CLOSE_FDS
            )
        )
        return True
    except EnvironmentError:
        return False


def start():
    """Ask the OS to keep the display on. Returns the method used."""
    if sys.platform == "win32":
        try:
            import ctypes

            es_continuous, es_system, es_display = 0x80000000, 0x1, 0x2
            ctypes.windll.kernel32.SetThreadExecutionState(es_continuous | es_system | es_display)
            return "SetThreadExecutionState"
        except Exception:
            return None

    if sys.platform == "darwin":
        if which("caffeinate") and _spawn(["caffeinate", "-d", "-w", to_text(os.getpid())]):
            return "caffeinate"
        return None

    method = None
    if os.environ.get("DISPLAY") and which("xset"):
        for args in (["s", "off"], ["-dpms"], ["s", "noblank"]):
            try:
                code, _out = run_with_timeout(['xset'] + list(args), 5, capture=False)
                if code == 0:
                    method = "xset"
            except EnvironmentError:
                pass
    if os.environ.get("WAYLAND_DISPLAY") and which("systemd-inhibit"):
        # "sleep infinity" is GNU coreutils; it is killed in stop().
        if _spawn(
            [
                "systemd-inhibit",
                "--what=idle",
                "--who=dornix-dashboard",
                "--why=Dashboard on screen",
                "sleep",
                "infinity",
            ]
        ):
            method = "systemd-inhibit"
    return method


def stop():
    for child in _children:
        try:
            child.terminate()
            run_deadline = time.time() + 2
            while child.poll() is None and time.time() < run_deadline:
                time.sleep(0.05)
        except Exception:
            pass
    del _children[:]
