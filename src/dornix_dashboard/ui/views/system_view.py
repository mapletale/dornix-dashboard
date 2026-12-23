# -*- coding: utf-8 -*-
"""Diagnostics and session control.

The app runs on a kiosk screen with no terminal in reach, so the things you
would normally check in the log are surfaced here instead.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import os
import sys
try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk
try:
    import tkMessageBox as messagebox
except ImportError:
    from tkinter import messagebox

import dornix_dashboard
from dornix_dashboard import BUILD, __version__, config
from dornix_dashboard.core import mixer, plugins
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _, current_language
from dornix_dashboard.core.compat import to_text
from dornix_dashboard.core.utils import get_logger, which
from dornix_dashboard.ui.components import Button, Card, SectionTitle

log = get_logger("SystemView")


class SystemView(tk.Frame):
    def __init__(
        self, parent, video_manager, audio_engine, on_exit, on_quit=None, log_path=None, **kwargs
    ):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, **kwargs)
        self.manager = video_manager
        self.engine = audio_engine
        self.on_exit = on_exit
        # Closes only the dashboard, leaving the desktop session running:
        # handy for updating files without logging out.
        self.on_quit = on_quit
        self.log_path = log_path
        self._build()
        self.refresh()

    def _build(self):
        header = tk.Frame(self, bg=T.BG_DEEP)
        header.pack(fill=tk.X, padx=T.SP_L, pady=(T.SP_L, T.SP_S))
        tk.Label(
            header, text=_("SYSTEM"), bg=T.BG_DEEP, fg=T.TEXT, font=T.font(T.SIZE_H1, "bold")
        ).pack(side=tk.LEFT)
        Button(header, _("Refresh"), command=self.refresh, variant="ghost", size=T.SIZE_SMALL).pack(
            side=tk.RIGHT
        )
        # Closing and logging out live in the header, which is always on
        # screen: at the foot of the right-hand card they were pushed out
        # of sight on a 1024x600 screen by the list above them.
        if self.on_exit:
            # Only when EXIT_COMMAND is set: it logs out or powers off.
            Button(
                header,
                _("Exit session"),
                command=self._confirm_exit,
                variant="danger",
                size=T.SIZE_SMALL,
            ).pack(side=tk.RIGHT, padx=(0, T.SP_S))
        if self.on_quit:
            Button(
                header, _("Close dashboard"), command=self._confirm_quit, size=T.SIZE_SMALL
            ).pack(side=tk.RIGHT, padx=(0, T.SP_S))

        body = tk.Frame(self, bg=T.BG_DEEP)
        body.pack(fill=tk.BOTH, expand=True, padx=T.SP_L, pady=(0, T.SP_L))

        left = Card(body)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        SectionTitle(left.inner, _("Components")).pack(anchor="w", pady=(0, T.SP_S))
        self.components = tk.Frame(left.inner, bg=T.BG_SURFACE)
        self.components.pack(fill=tk.BOTH, expand=True)

        right = Card(body)
        right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(T.SP_M, 0))
        SectionTitle(right.inner, _("Library")).pack(anchor="w", pady=(0, T.SP_S))
        self.library = tk.Frame(right.inner, bg=T.BG_SURFACE)
        self.library.pack(fill=tk.BOTH, expand=True)

        SectionTitle(right.inner, _("Display")).pack(anchor="w", pady=(T.SP_M, T.SP_S))
        self.display = tk.Frame(right.inner, bg=T.BG_SURFACE)
        self.display.pack(fill=tk.X)

    def refresh(self):
        for holder in (self.components, self.library, self.display):
            for widget in holder.winfo_children():
                widget.destroy()

        try:
            from dornix_dashboard.core.thumbnails import HAS_IMAGETK, HAS_IMAGING
        except Exception:
            HAS_IMAGING = HAS_IMAGETK = False

        linux = sys.platform.startswith("linux")
        windows = sys.platform == "win32"

        def hint(linux_cmd, other):
            return linux_cmd if linux else other

        mixers = mixer.installed_backends()
        checks = [
            (
                _("VLC player"),
                self.engine.is_available(),
                _("audio and video playback"),
                hint(
                    "sudo apt-get install vlc",
                    _("install VLC from videolan.org, or unpack it into vlc/"),
                ),
            ),
            (
                "ffprobe",
                bool(which("ffprobe")),
                _("durations, auto-advance"),
                hint(
                    "sudo apt-get install ffmpeg",
                    "winget install ffmpeg" if windows else "brew install ffmpeg",
                ),
            ),
            (
                _("Volume control"),
                bool(mixers),
                _("system volume buttons") + (' ({})'.format(mixers[0]) if mixers else ""),
                hint(
                    "PipeWire (wpctl), PulseAudio (pactl) or alsa-utils",
                    _("use the keyboard volume keys") if windows else _("built in"),
                ),
            ),
            (
                _("Timer sounds"),
                bool(which("play")) or windows,
                _("beeps and countdown"),
                hint("sudo apt-get install sox", "brew install sox"),
            ),
            (
                _("Countdown sound"),
                bool(config.COUNTDOWN_SOUND) and os.path.exists(config.COUNTDOWN_SOUND),
                _("timer countdown"),
                _("missing {name} (a beep is used instead)").format(
                    name=os.path.basename(to_text(config.COUNTDOWN_SOUND or ""))
                ),
            ),
            (
                "Pillow",
                HAS_IMAGING,
                _("posters, photos and covers"),
                hint("sudo apt-get install python-imaging", "pip install Pillow"),
            ),
            (
                "Pillow ImageTk",
                HAS_IMAGETK,
                _("displaying posters"),
                hint(
                    "sudo apt-get install python-imaging-tk",
                    "pip install --force-reinstall Pillow",
                ),
            ),
        ]
        if linux:
            checks.insert(
                2,
                (
                    "xbindkeys",
                    bool(which("xbindkeys")),
                    _("shortcuts while a video has focus (X11)"),
                    "sudo apt-get install xbindkeys",
                ),
            )
        for name, ok, purpose, hint in checks:
            self._component_row(name, ok, purpose, hint)

        # The version and build, so it is easy to check that an update
        # arrived, and the folder the program runs from.
        tk.Label(
            self.components,
            text=_("Version {version}, build {build}").format(version=__version__, build=BUILD),
            bg=T.BG_SURFACE,
            fg=T.TEXT,
            font=T.font(T.SIZE_SMALL, "bold"),
        ).pack(anchor="w", pady=(T.SP_M, 0))
        tk.Label(
            self.components,
            text="Python {} \u00b7 {}".format(
                sys.version.split()[0],
                to_text(os.path.dirname(os.path.dirname(os.path.abspath(dornix_dashboard.__file__)))),
            ),
            bg=T.BG_SURFACE,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_TINY),
        ).pack(anchor="w")
        if self.log_path:
            tk.Label(
                self.components,
                text=_("Log: {path}").format(path=to_text(self.log_path)),
                bg=T.BG_SURFACE,
                fg=T.TEXT_DIM,
                font=T.font(T.SIZE_TINY),
            ).pack(anchor="w")

        try:
            films = self.manager.list_category("Movies", None)
            watched = len([f for f in films if f.get("watched")])
            started = len(
                [
                    f
                    for f in films
                    if not f.get("watched")
                    and (f.get("resume_time") or 0) > config.PROGRESS_SEED_THRESHOLD_SEC
                ]
            )
            self._stat(self.library, _("Films indexed"), len(films))
            self._stat(self.library, _("Watched"), watched, T.SUCCESS)
            self._stat(self.library, _("In progress"), started, T.WARNING)
            self._stat(
                self.library,
                _("Continue list"),
                len(self.manager.get_continue_watching()),
                T.ACCENT,
            )
        except Exception:
            log.exception("Could not gather library stats")
            tk.Label(
                self.library,
                text=_("Statistics unavailable"),
                bg=T.BG_SURFACE,
                fg=T.DANGER,
                font=T.font(T.SIZE_SMALL),
            ).pack(anchor="w")

        self._stat(self.display, _("Resolution"), "%d x %d" % (T.SCREEN_W, T.SCREEN_H))
        self._stat(self.display, _("UI scale"), '{:.2f}'.format(T.SCALE))
        self._stat(self.display, _("Poster grid"), "%d x %d" % (T.GRID_COLS, T.GRID_ROWS))
        self._stat(self.display, _("Font"), T.FAMILY)
        self._stat(self.display, _("Language"), current_language())
        self._stat(
            self.display,
            _("Settings"),
            os.path.basename(config.PERSONAL_CONFIG)
            if getattr(config, "PERSONAL_CONFIG", None)
            else _("defaults"),
        )
        self._plugins_rows()

    def _plugins_rows(self):
        """Which providers are available, and any plugin that failed."""
        report = plugins.report()
        titles = {"weather": _("Weather")}
        tk.Label(
            self.components,
            text=_("Plugins"),
            bg=T.BG_SURFACE,
            fg=T.TEXT_MUTED,
            font=T.font(T.SIZE_SMALL, "bold"),
        ).pack(anchor="w", pady=(T.SP_M, 0))
        for kind in plugins.KINDS:
            names = report["providers"].get(kind)
            if names:
                self._component_row(titles.get(kind, kind), True, ", ".join(names), "")
        for path in report["loaded"]:
            self._component_row(
                os.path.basename(path), True, _("loaded from the plugins folder"), ""
            )
        for path, error in report["failed"]:
            self._component_row(os.path.basename(path), False, "", to_text(error))

    def _component_row(self, name, ok, purpose, hint):
        row = tk.Frame(self.components, bg=T.BG_SURFACE)
        row.pack(fill=tk.X, pady=2)
        tk.Label(
            row,
            text=T.icon("dot"),
            bg=T.BG_SURFACE,
            fg=T.SUCCESS if ok else T.DANGER,
            font=T.font(T.SIZE_BODY),
        ).pack(side=tk.LEFT, padx=(0, T.SP_S))
        text = tk.Frame(row, bg=T.BG_SURFACE)
        text.pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Label(
            text,
            text=name,
            bg=T.BG_SURFACE,
            fg=T.TEXT if ok else T.DANGER,
            font=T.font(T.SIZE_SMALL, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            text,
            text=purpose if ok else hint,
            bg=T.BG_SURFACE,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_TINY),
            anchor="w",
        ).pack(anchor="w")

    def _stat(self, parent, label, value, colour=None):
        row = tk.Frame(parent, bg=T.BG_SURFACE)
        row.pack(fill=tk.X, pady=2)
        tk.Label(
            row, text=label, bg=T.BG_SURFACE, fg=T.TEXT_MUTED, font=T.font(T.SIZE_SMALL), anchor="w"
        ).pack(side=tk.LEFT)
        tk.Label(
            row,
            text=to_text(value),
            bg=T.BG_SURFACE,
            fg=colour or T.TEXT,
            font=T.font(T.SIZE_H2, "bold"),
        ).pack(side=tk.RIGHT)

    def _confirm_exit(self):
        if messagebox.askyesno(_("Exit session"), _("Close the dashboard and end the session?")):
            self.on_exit()

    def _confirm_quit(self):
        if messagebox.askyesno(
            _("Close dashboard"), _("Close the dashboard? The session stays open.")
        ):
            self.on_quit()
