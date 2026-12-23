# -*- coding: utf-8 -*-
"""Global hotkeys via xbindkeys.

Each binding touches a flag file that the app polls. Going through the
filesystem means the shortcut works no matter which window has focus, which
plain Tk key bindings cannot guarantee across window managers.
"""
import io
import os
import re
import subprocess

from dornix_dashboard import config
from dornix_dashboard.core.utils import get_logger, which
from dornix_dashboard.core.compat import CLOSE_FDS, to_fs, to_text

log = get_logger("Hotkeys")

# Written on every start; versions before 3.0 kept it in the home folder.
LEGACY_CONFIG_PATH = os.path.join(config.HOME_DIR, u".dashboard_xbindkeysrc")


def config_path():
    return os.path.join(config.STATE_DIR, "xbindkeysrc")


def flag_path(action):
    return os.path.join(config.FLAG_DIR, "dashboard_%s.flag" % action)


class GlobalHotkeyManager(object):
    def __init__(self, bindings=None):
        self.bindings = bindings if bindings is not None else config.HOTKEYS
        self.proc = None
        self.devnull = open(os.devnull, "wb")

    def start(self):
        if not config.HOTKEYS_ENABLED or not self.bindings:
            return False
        if not getattr(config, "GLOBAL_HOTKEYS", True):
            return False
        if not os.environ.get("DISPLAY"):
            # xbindkeys is X11-only; under Wayland the keys still work
            # while the dashboard window has the focus.
            log.info("No X display; global shortcuts are off")
            return False
        if not os.path.isdir(config.FLAG_DIR):
            try:
                os.makedirs(config.FLAG_DIR)
            except Exception:
                log.warning("Cannot create %s; global shortcuts are off",
                            config.FLAG_DIR)
                return False

        binary = which("xbindkeys")
        if not binary:
            log.warning("xbindkeys not installed; global shortcuts are off. "
                        "Install it, or trigger actions by hand, e.g. "
                        "touch %s", flag_path("stop"))
            return False

        # A previous run that exited badly may have left one behind. Only
        # ours is matched, by our unique config path.
        rc_path = config_path()
        if which("pkill"):
            for pattern in (rc_path, LEGACY_CONFIG_PATH):
                try:
                    # Escaped: a folder may hold characters special to pkill.
                    pattern = re.sub(r"([][.+*?(){}|^$\\])", r"\\\1", pattern)
                    subprocess.call(["pkill", "-f", to_fs("xbindkeys.*" + pattern)],
                                    stdout=self.devnull, stderr=self.devnull)
                except Exception:
                    pass
        if os.path.isfile(LEGACY_CONFIG_PATH):
            try:
                os.remove(LEGACY_CONFIG_PATH)  # ours, from before 3.0
            except EnvironmentError:
                pass

        try:
            folder = os.path.dirname(rc_path)
            if not os.path.isdir(folder):
                os.makedirs(folder)
            with io.open(rc_path, "w", encoding="utf-8") as handle:
                for key, action, _desc in self.bindings:
                    # Quoted for the shell: the folder may contain spaces.
                    handle.write(u'"touch \'%s\' &"\n    %s\n\n'
                                 % (to_text(flag_path(action)), to_text(key)))
        except Exception:
            log.exception("Could not write %s", rc_path)
            return False

        try:
            self.proc = subprocess.Popen(
                [binary, "-f", to_fs(rc_path), "-n"],
                stdout=self.devnull, stderr=self.devnull, close_fds=CLOSE_FDS)
            log.info("Global shortcuts active:")
            for key, _action, desc in self.bindings:
                log.info("    %-16s %s", key, desc)
            return True
        except Exception:
            log.exception("Could not start xbindkeys")
            return False

    def stop(self):
        if self.proc:
            try:
                self.proc.terminate()
                self.proc.wait()
            except Exception:
                pass
            self.proc = None
