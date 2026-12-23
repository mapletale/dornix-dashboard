"""Turning the screen off and on, for the night schedule.

Only ways that the screen itself undoes on the next touch or key press
are used, so a dashboard can never be left dark with no way back:

* X11:     ``xset dpms force off`` (any input wakes it).
* Windows: SC_MONITORPOWER, the same message the power settings send.

Elsewhere (Wayland, macOS) there is no portable way, and the night screen
stays a dark clock instead; available() says which case applies.
"""

from __future__ import annotations

import os
import subprocess
import sys

from dornix_dashboard.core.utils import get_logger, which

log = get_logger("Display")


def _x11() -> bool:
    return (
        bool(os.environ.get("DISPLAY"))
        and not os.environ.get("WAYLAND_DISPLAY")
        and bool(which("xset"))
    )


def available() -> bool:
    return sys.platform == "win32" or _x11()


def _xset(*args: str) -> bool:
    try:
        done = subprocess.run(
            ["xset", *args],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
        return done.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _windows_power(state: int) -> bool:
    """state: 2 = off, -1 = on."""
    try:
        import ctypes

        hwnd_broadcast, wm_syscommand, sc_monitorpower = 0xFFFF, 0x0112, 0xF170
        ctypes.windll.user32.PostMessageW(hwnd_broadcast, wm_syscommand, sc_monitorpower, state)
        return True
    except Exception:
        return False


def screen_off() -> bool:
    if sys.platform == "win32":
        return _windows_power(2)
    if _x11():
        log.info("Turning the screen off")
        return _xset("dpms", "force", "off")
    return False


def screen_on(keep_awake: bool = True) -> bool:
    """Wake the screen. keep_awake re-applies "never blank" afterwards,
    because forcing it off switched the screen saver logic back on."""
    if sys.platform == "win32":
        return _windows_power(-1)
    if _x11():
        ok = _xset("dpms", "force", "on")
        if keep_awake:
            _xset("s", "off")
            _xset("-dpms")
        return ok
    return False
