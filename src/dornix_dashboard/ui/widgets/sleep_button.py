# -*- coding: utf-8 -*-
"""The sleep timer's button: each press steps 15, 30, 45, 60, 90 min, off."""

from __future__ import absolute_import, division, print_function, unicode_literals

from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _
from dornix_dashboard.core.utils import format_duration
from dornix_dashboard.ui.components import Button


class SleepButton(Button):
    def __init__(self, parent, sleep_timer, **kwargs):
        self.sleep_timer = sleep_timer
        kwargs.setdefault("variant", "ghost")
        kwargs.setdefault("size", T.SIZE_SMALL)
        Button.__init__(self, parent, "", command=self._press, **kwargs)
        sleep_timer.add_listener(self._show)
        self._show()
        self._tick()

    def _press(self):
        self.sleep_timer.cycle()

    def _show(self):
        try:
            left = self.sleep_timer.remaining()
            if left is None:
                self.set_text(_("Sleep timer"), icon=T.icon("sleep"))
                self.set_fg(T.TEXT_MUTED)
            else:
                self.set_text(format_duration(left), icon=T.icon("sleep"))
                self.set_fg(T.ACCENT)
        except Exception:
            pass  # destroyed while the listener ran

    def _tick(self):
        if self.sleep_timer.active:
            self._show()
        self.after(1000, self._tick)
