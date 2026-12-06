# -*- coding: utf-8 -*-
"""A compact forecast: the next hours, then the next days.

    15:00   18:00   21:00   00:00  |  Sat      Sun      Mon
     ☁ 4°    ☂ 3°    ☂ 2°   ❄ 0°   |  ☂ 5/1°   ☀ 3/-2°  ☁ 2/-1°

Shown above the news, and used by the idle screen as text. Redrawn only
when a new report arrives, not on every tick.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import datetime
try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk

from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _, format_short_date
from dornix_dashboard.services.weather import condition_icon


def hour_label(epoch):
    return datetime.datetime.fromtimestamp(epoch).strftime("%H:%M")


def temperature(value):
    return "%d°" % int(round(value))


def day_caption(day):
    today = datetime.date.today()
    if day == today:
        return _("Today")
    if day == today + datetime.timedelta(days=1):
        return _("Tomorrow")
    return format_short_date(day)


def hour_text(entry):
    rain = " %d%%" % entry["pop"] if entry.get("pop") else ""
    return "%s %s%s" % (condition_icon(entry.get("code")), temperature(entry["temp"]), rain)


def day_text(entry):
    return "%s %s / %s" % (
        condition_icon(entry.get("code")),
        temperature(entry["max"]),
        temperature(entry["min"]),
    )


class ForecastStrip(tk.Frame):
    def __init__(self, parent, weather, hours=5, days=4, bg=None, **kwargs):
        self.bg = bg or T.BG_SURFACE
        tk.Frame.__init__(self, parent, bg=self.bg, **kwargs)
        self.weather = weather
        self.hours = hours
        self.days = days
        self._shown = None
        self._tick()

    def _cell(self, parent, top, bottom, accent=False):
        cell = tk.Frame(parent, bg=self.bg)
        tk.Label(cell, text=top, bg=self.bg, fg=T.TEXT_DIM, font=T.font(T.SIZE_TINY, "bold")).pack()
        tk.Label(
            cell,
            text=bottom,
            bg=self.bg,
            fg=T.GOLD if accent else T.TEXT,
            font=T.font(T.SIZE_SMALL, "bold"),
        ).pack()
        return cell

    def render(self):
        for widget in self.winfo_children():
            widget.destroy()
        hours = self.weather.upcoming_hours(self.hours)
        days = self.weather.upcoming_days(self.days)
        if not hours and not days:
            return False
        row = tk.Frame(self, bg=self.bg)
        row.pack(fill=tk.X, padx=T.SP_M, pady=T.SP_S)
        for entry in hours:
            self._cell(row, hour_label(entry["time"]), hour_text(entry)).pack(
                side=tk.LEFT, expand=True
            )
        if hours and days:
            tk.Frame(row, bg=T.BORDER, width=1).pack(side=tk.LEFT, fill=tk.Y, padx=T.SP_S)
        for entry in days:
            self._cell(row, day_caption(entry["date"]), day_text(entry), accent=True).pack(
                side=tk.LEFT, expand=True
            )
        return True

    def _tick(self):
        try:
            stamp = getattr(self.weather, "updated_at", None)
            if stamp != self._shown:
                self._shown = stamp
                self.render()
        except Exception:
            pass
        self.after(5000, self._tick)
