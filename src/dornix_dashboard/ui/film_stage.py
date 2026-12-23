# -*- coding: utf-8 -*-
"""Making room for the film window.

libVLC opens a window of its own for a film and asks the window manager to
make it fullscreen. Most window managers put it on top of the dashboard.
Some allow only one fullscreen window at a time and leave the first one
there (i3 before 4.2, the one in Ubuntu 12.04): the film then plays, with
sound, behind a dashboard that seems to ignore the button.

Nothing tells a program about that directly, but it shows: the dashboard
is still uncovered and still has the keyboard. Then it gives up fullscreen
for as long as a film runs, and from then on before each film starts.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

from dornix_dashboard.core import state
from dornix_dashboard.core.utils import get_logger

log = get_logger("FilmStage")

STATE_FILE = "film_stage.json"
COME_BACK_POLL_MS = 300
COME_BACK_TRIES = 10


class FilmStage(object):
    def __init__(self, window):
        self.window = window
        self.aside = False
        # Learnt from the first film, and kept for the next start.
        saved = state.load(STATE_FILE, {})
        self.needed = bool(saved.get("step_aside")) if isinstance(saved, dict) else False
        self._visible = True
        try:
            window.bind("<Visibility>", self._on_visibility, add="+")
        except Exception:
            log.debug("No visibility events from this Tk", exc_info=True)

    def _on_visibility(self, event):
        # Events of the widgets inside arrive here as well.
        if event.widget is self.window:
            self._visible = event.state != "VisibilityFullyObscured"

    def hides_film(self):
        """True when the film must be behind the dashboard. Both signs are
        needed: with a compositor every window counts as visible."""
        try:
            return bool(
                self._visible
                and self._is_fullscreen()
                and self.window.focus_get() is not None
            )
        except Exception:
            return False

    def film_starts(self):
        if self.needed and not self.aside:
            self._leave()

    def step_aside(self):
        log.info("The film is behind the dashboard; leaving fullscreen while films run")
        self.needed = True
        state.save(STATE_FILE, {"step_aside": True})
        self._leave()

    def _leave(self):
        self.aside = True
        self.window.attributes("-fullscreen", False)
        # The window manager must hear of it before the film's window comes.
        self.window.update_idletasks()

    def come_back(self):
        if self.aside:
            self.aside = False
            self._fill_screen(COME_BACK_TRIES)

    def _fill_screen(self, tries):
        """The film's window may take a moment to go, and until then the
        window manager refuses: ask until it agrees."""
        if self.aside or tries <= 0 or self._is_fullscreen():
            return
        self.window.attributes("-fullscreen", True)
        self.window.after(COME_BACK_POLL_MS, self._fill_screen, tries - 1)

    def _is_fullscreen(self):
        # What the window manager granted, not what was asked for.
        return self.window.attributes("-fullscreen") in (1, "1", True)
