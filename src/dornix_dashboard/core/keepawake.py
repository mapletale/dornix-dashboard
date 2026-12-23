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

from __future__ import annotations

import os
import subprocess
import sys

from dornix_dashboard.core.utils import get_logger, which

log = get_logger("KeepAwake")

_children: list[subprocess.Popen] = []


def _spawn(cmd: list[str]) -> bool:
    try:
        _children.append(
            subprocess.Popen(
                cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        )
        return True
    except OSError:
        return False


def start() -> str | None:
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
        if which("caffeinate") and _spawn(["caffeinate", "-d", "-w", str(os.getpid())]):
            return "caffeinate"
        return None

    method = None
    if os.environ.get("DISPLAY") and which("xset"):
        for args in (["s", "off"], ["-dpms"], ["s", "noblank"]):
            try:
                done = subprocess.run(
                    ["xset", *args],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                    check=False,
                )
                if done.returncode == 0:
                    method = "xset"
            except (OSError, subprocess.SubprocessError):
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


def stop() -> None:
    for child in _children:
        try:
            child.terminate()
            child.wait(timeout=2)
        except Exception:
            pass
    _children.clear()
