# -*- coding: utf-8 -*-
"""Start the dashboard when the user logs in.

    dornix-dashboard --install-autostart     set it up
    dornix-dashboard --remove-autostart      undo it
    dornix-dashboard --install-menu-entry    add it to the applications menu
    dornix-dashboard --remove-menu-entry     undo that

Linux and other XDG desktops get a ``.desktop`` file in
``~/.config/autostart`` - the one mechanism every desktop session and
most minimal window-manager setups (via ``dex`` or the session manager)
honour, and one that starts the app inside the graphical session where
DISPLAY / WAYLAND_DISPLAY are already set. Windows gets a small ``.cmd``
in the Startup folder, macOS a LaunchAgent.

The command recorded is the dornix-dashboard command that is running (or
the current interpreter with ``-m dornix_dashboard``, or the checkout's
run.py), plus --config when a personal settings file is
in use, so the autostarted copy is the same one that was just tested by
hand. Both entries live in the user's home folder.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import os
import subprocess
import sys

from dornix_dashboard import config
from dornix_dashboard.core import paths
import io
from dornix_dashboard.core.compat import env_text, expanduser, shell_quote, to_text

ENTRY = config.APP_NAME


def _drop_legacy(path):
    """Remove the entry an older version wrote under the old name
    (smart-dashboard.desktop), so the dashboard does not start twice."""
    if not path:
        return None
    name = os.path.basename(path).replace(ENTRY, paths.LEGACY_APP_NAME)
    old = os.path.join(os.path.dirname(path), name)
    if old != path and os.path.exists(old):
        os.remove(old)
        return old
    return None


def program():
    """The command that starts this very copy, without options."""
    launcher = env_text("DASHBOARD_LAUNCHER")
    if launcher and os.path.isfile(launcher):
        # The dornix-dashboard command that started us (pipx, pip, install.sh).
        return [launcher]
    elif config.LEGACY_ROOT:  # started with run.py
        script = os.path.join(config.LEGACY_ROOT, "run.py")
        if os.path.isfile(script):
            return [to_text(sys.executable), script]
    return [to_text(sys.executable), "-m", "dornix_dashboard"]


def command():
    args = program()
    if config.PERSONAL_CONFIG:
        args += ["--config", config.PERSONAL_CONFIG]
    return args


def _xdg_path():
    base = env_text("XDG_CONFIG_HOME") or os.path.join(expanduser("~"), ".config")
    return os.path.join(base, "autostart", ENTRY + ".desktop")


def menu_target():
    """The applications-menu entry (XDG desktops only)."""
    if sys.platform.startswith("win") or sys.platform == "darwin":
        return None
    base = env_text("XDG_DATA_HOME") or os.path.join(
        expanduser("~"), ".local", "share"
    )
    return os.path.join(base, "applications", ENTRY + ".desktop")


def _windows_path():
    appdata = env_text("APPDATA") or expanduser("~")
    return os.path.join(
        appdata, "Microsoft", "Windows", "Start Menu", "Programs", "Startup", ENTRY + ".cmd"
    )


def _mac_path():
    return os.path.join(expanduser("~"), "Library", "LaunchAgents", "org.%s.plist" % ENTRY)


def target():
    """Where the autostart entry lives on this system."""
    if sys.platform.startswith("win"):
        return _windows_path()
    if sys.platform == "darwin":
        return _mac_path()
    return _xdg_path()


def _desktop_exec(args):
    # The Desktop Entry spec quotes with double quotes and escapes
    # `"`, `` ` ``, `$` and `\` inside them.
    def quote(arg):
        if arg and not any(ch in arg for ch in " \t\n\"'\\$`<>~|&;*?#()"):
            return arg
        escaped = "".join("\\" + ch if ch in '"`$\\' else ch for ch in arg)
        return '"%s"' % escaped

    # A literal percent sign is written twice: %f, %u... are field codes.
    return " ".join(quote(arg) for arg in args).replace("%", "%%")


def _work_dir():
    return config.LEGACY_ROOT or expanduser("~")


def render(platform=None, args=None, menu=False):
    platform = platform or sys.platform
    args = args or command()
    if platform.startswith("win"):
        line = subprocess.list2cmdline(args)
        # pythonw.exe would hide the console, but then errors before the
        # log is opened vanish; "start" detaches and minimises instead.
        return '@echo off\r\ncd /d "%s"\r\nstart "" /min %s\r\n' % (_work_dir(), line)
    if platform == "darwin":
        items = "".join("    <string>%s</string>\n" % _xml(arg) for arg in args)
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0"><dict>\n'
            "  <key>Label</key><string>org.%s</string>\n"
            "  <key>ProgramArguments</key><array>\n%s  </array>\n"
            "  <key>WorkingDirectory</key><string>%s</string>\n"
            "  <key>RunAtLoad</key><true/>\n"
            "</dict></plist>\n" % (ENTRY, items, _xml(_work_dir()))
        )
    text = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Dornix Dashboard\n"
        "Comment=Home dashboard: films, music, radio, recipes, timers, weather\n"
        "Exec=%s\n"
        "Path=%s\n"
        "Terminal=false\n" % (_desktop_exec(args), _work_dir())
    )
    if menu:
        return text + "Icon=video-display\nCategories=AudioVideo;Utility;\n"
    return text + "X-GNOME-Autostart-enabled=true\n"


def _xml(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def install():
    path = target()
    _drop_legacy(path)
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    with io.open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(render())
    return path


def remove():
    path = target()
    _drop_legacy(path)
    if os.path.exists(path):
        os.remove(path)
        return path
    return None


def install_menu_entry():
    path = menu_target()
    _drop_legacy(path)
    if not path:
        return None
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    with io.open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(render(menu=True))
    return path


def remove_menu_entry():
    path = menu_target()
    _drop_legacy(path)
    if path and os.path.exists(path):
        os.remove(path)
        return path
    return None


def describe():
    return "%s\n  %s" % (target(), " ".join(to_text(shell_quote(a)) for a in command()))
