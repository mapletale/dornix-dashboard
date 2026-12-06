# -*- coding: utf-8 -*-
"""The ringing alarm: one card over everything, with Snooze and Stop.

Big buttons, because the hand that presses them has just woken up.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk

from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _
from dornix_dashboard.ui.components import Button


class AlarmBanner(tk.Frame):
    def __init__(self, root, alarm_service, **kwargs):
        tk.Frame.__init__(
            self,
            root,
            bg=T.BG_SURFACE,
            highlightthickness=2,
            highlightbackground=T.WARNING,
            **kwargs
        )
        self.service = alarm_service
        inner = tk.Frame(self, bg=T.BG_SURFACE)
        inner.pack(padx=T.SP_XL, pady=T.SP_L)
        self.title = tk.Label(
            inner,
            text="",
            bg=T.BG_SURFACE,
            fg=T.WARNING,
            font=T.font(T.SIZE_DISPLAY + 8, "bold", T.FAMILY_CLOCK),
        )
        self.title.pack()
        tk.Label(
            inner,
            text=_("Alarm"),
            bg=T.BG_SURFACE,
            fg=T.TEXT_MUTED,
            font=T.font(T.SIZE_H2, "bold"),
        ).pack(pady=(0, T.SP_L))
        buttons = tk.Frame(inner, bg=T.BG_SURFACE)
        buttons.pack(fill=tk.X)
        self.snooze_button = Button(
            buttons,
            "",
            command=self.service.snooze,
            size=T.SIZE_H2,
            pady=T.SP_M,
        )
        self.snooze_button.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, T.SP_S))
        Button(
            buttons,
            _("Stop"),
            command=self.service.stop,
            variant="primary",
            size=T.SIZE_H2,
            pady=T.SP_M,
        ).pack(side=tk.LEFT, expand=True, fill=tk.X)

    def sync(self):
        """Show while the alarm rings, hide otherwise."""
        if self.service.ringing:
            self.title.config(text="%s %s" % (T.icon("alarm"), self.service.label))
            minutes = self.service.snooze_sec // 60
            self.snooze_button.set_text(_("Snooze {n} min").format(n=minutes))
            self.place(relx=0.5, rely=0.5, anchor="center")
            self.lift()
        else:
            self.place_forget()
