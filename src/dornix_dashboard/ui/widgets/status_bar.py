# -*- coding: utf-8 -*-
"""Top status strip: clock, date, air quality, weather and live indicators.

Everything shares one band so the content area keeps as much height as
possible. The clock sits on the left and the temperature on the right, both
drawn in the same face at the same size so they read as a matched pair;
their smaller companion text stacks underneath each.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import datetime
try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk
try:
    import tkFont as tkfont
except ImportError:
    import tkinter.font as tkfont

from dornix_dashboard import config
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _, format_long_date, ngettext, pgettext
from dornix_dashboard.core.utils import format_duration
from dornix_dashboard.services.weather import AQI_CONTEXT
from dornix_dashboard.ui.components import truncate

AQI_COLOURS = {1: "success", 2: "success", 3: "warning", 4: "danger", 5: "danger"}


def age_text(seconds):
    """How old a reading is, as "2h ago" / "15m ago"."""
    seconds = int(seconds or 0)
    if seconds >= 3600:
        hours = seconds // 3600
        return ngettext("{n}h ago", "{n}h ago", hours).format(n=hours)
    minutes = seconds // 60
    return ngettext("{n}m ago", "{n}m ago", minutes).format(n=minutes)


def _zero_digits(text):
    return "".join("0" if ch.isdigit() else ch for ch in text)


class StatusBar(tk.Frame):
    def __init__(
        self,
        parent,
        weather_service,
        timer_service,
        on_timer_click=None,
        sleep_timer=None,
        **kwargs
    ):
        tk.Frame.__init__(self, parent, bg=T.BG_SURFACE, height=T.STATUS_BAR_H, **kwargs)
        self.pack_propagate(False)

        self.weather = weather_service
        self.timers = timer_service
        self.on_timer_click = on_timer_click
        self.sleep_timer = sleep_timer
        self._sleep_label = None
        self._now_playing = None
        # What the indicator row was built for. The chips used to be
        # destroyed and rebuilt every second; now they are rebuilt only
        # when a timer starts, stops or finishes, and otherwise just get
        # new text.
        self._layout = None
        self._timer_labels = []

        self._build()
        self._tick_clock()
        self._tick_info()

    def _build(self):
        tk.Frame(self, bg=T.BORDER, height=1).pack(side=tk.BOTTOM, fill=tk.X)

        body = tk.Frame(self, bg=T.BG_SURFACE)
        body.pack(fill=tk.BOTH, expand=True, padx=T.SP_L)

        self.clock = tk.Label(
            body,
            text="--:--",
            bg=T.BG_SURFACE,
            fg=T.TEXT,
            font=T.font(T.SIZE_CLOCK, "bold", T.FAMILY_CLOCK),
        )
        self.clock.pack(side=tk.LEFT, anchor="center")

        date_column = tk.Frame(body, bg=T.BG_SURFACE)
        date_column.pack(side=tk.LEFT, padx=(T.SP_M, 0), anchor="center")

        self.date = tk.Label(
            date_column,
            text="",
            bg=T.BG_SURFACE,
            fg=T.TEXT_MUTED,
            font=T.font(T.SIZE_STATUS_DATE, "bold"),
            anchor="w",
        )
        self.date.pack(anchor="w")

        self.air = tk.Label(
            date_column,
            text="",
            bg=T.BG_SURFACE,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_STATUS_AIR, "bold"),
            anchor="w",
        )
        if config.STATUS_SHOW_AIR_QUALITY and getattr(self.weather, "enabled", False):
            self.air.pack(anchor="w")

        # Weather sits at the right edge, mirroring the clock: a large
        # numeral with its unit and condition stacked beside it.
        #
        # The detail column is a fixed width. Condition text from the API
        # ranges from "rain" to "thunderstorm with heavy drizzle", and
        # letting it size the block would shove the temperature sideways
        # every time the weather changed.
        # The block is packed only once the first reading arrives: an
        # empty "--" while waiting (or when weather is off) looks broken.
        weather = tk.Frame(body, bg=T.BG_SURFACE)
        self.weather_block = weather
        self._weather_shown = False
        self.body = body
        self.date_column = date_column

        self.temperature = tk.Label(
            weather,
            text="--",
            bg=T.BG_SURFACE,
            fg=T.GOLD,
            font=T.font(T.SIZE_TEMPERATURE, "bold", T.FAMILY_CLOCK),
        )
        self.temperature.pack(side=tk.LEFT, anchor="center")

        detail = tk.Frame(weather, bg=T.BG_SURFACE)
        detail.pack(side=tk.LEFT, anchor="center", padx=(T.SP_XS, 0))

        # The degree sign lives here rather than in the big label because
        # seven-segment faces have no glyph for it.
        self.unit = tk.Label(
            detail,
            text="\u00b0C",
            bg=T.BG_SURFACE,
            fg=T.GOLD,
            font=T.font(T.SIZE_H2, "bold"),
            anchor="w",
        )
        self.unit.pack(anchor="w")

        self.condition = tk.Label(
            detail,
            text="",
            bg=T.BG_SURFACE,
            fg=T.TEXT_MUTED,
            font=T.font(T.SIZE_STATUS_AIR, "bold"),
            width=config.STATUS_WEATHER_WIDTH_CHARS,
            anchor="w",
        )
        if config.STATUS_WEATHER_STYLE != "none":
            self.condition.pack(anchor="w")

        self.indicators = tk.Frame(body, bg=T.BG_SURFACE)
        self.indicators.pack(side=tk.RIGHT, padx=T.SP_M, anchor="center")
        self._chip_font = T.font(T.SIZE_BODY, "bold")
        self._measurer = None

    def _show_weather(self):
        if not self._weather_shown:
            self._weather_shown = True
            self.weather_block.pack(side=tk.RIGHT, anchor="center", before=self.indicators)
            self._layout = None  # the chips have less room now

    def _free_width(self):
        """Pixels left for the indicator chips between date and weather."""
        total = self.body.winfo_width()
        if total <= 1:
            total = T.SCREEN_W - 2 * T.SP_L
        used = self.clock.winfo_reqwidth() + self.date_column.winfo_reqwidth() + T.SP_M
        if self._weather_shown:
            used += self.weather_block.winfo_reqwidth()
        return total - used - 2 * T.SP_M

    def _tick_clock(self):
        now = datetime.datetime.now()

        if config.CLOCK_FORMAT_24H:
            pattern = "%H:%M:%S" if config.SHOW_SECONDS_ON_CLOCK else "%H:%M"
        else:
            pattern = "%I:%M:%S" if config.SHOW_SECONDS_ON_CLOCK else "%I:%M"
        self.clock.config(text=now.strftime(pattern))

        # Day and month names come from the translations rather than
        # strftime, which follows the system locale and may not match the
        # interface language.
        self.date.config(text=format_long_date(now))

        self._refresh_indicators()
        self.after(T.TICK_CLOCK_MS, self._tick_clock)

    def _tick_info(self):
        try:
            temperature = getattr(self.weather, "temperature", None)
            stale = False
            try:
                stale = bool(self.weather.is_stale())
            except Exception:
                pass
            if temperature is not None and getattr(self.weather, "enabled", False):
                self._show_weather()
                self.temperature.config(text="%d" % temperature, fg=T.TEXT_DIM if stale else T.GOLD)
                self.unit.config(
                    text="\u00b0C" if config.WEATHER_UNITS == "metric" else "\u00b0F",
                    fg=T.TEXT_DIM if stale else T.GOLD,
                )

            # An old reading is shown greyed out with its age, instead of
            # passing off yesterday's temperature as the current one.
            condition = self._condition_text()
            if stale:
                age = int(self.weather.age() or 0)
                condition = "%s (%s)" % (condition, age_text(age))
            self.condition.config(text=condition)

            aqi = getattr(self.weather, "aqi", None)
            if aqi:
                label = getattr(self.weather, "aqi_label", "")
                colour = {"success": T.SUCCESS, "warning": T.WARNING, "danger": T.DANGER}.get(
                    AQI_COLOURS.get(aqi), T.TEXT_DIM
                )
                quality = pgettext(AQI_CONTEXT, label) if label else ""
                self.air.config(text=_("Air: {quality}").format(quality=quality), fg=colour)
        except Exception:
            pass
        self.after(T.TICK_INFO_MS, self._tick_info)

    def _condition_text(self):
        """Icon and/or short label, chosen from the API condition code."""
        code = getattr(self.weather, "icon_code", None)
        icon = config.WEATHER_ICONS.get(code, config.WEATHER_ICON_UNKNOWN)
        label = _(config.WEATHER_LABELS.get(code, config.WEATHER_LABEL_UNKNOWN))

        style = config.STATUS_WEATHER_STYLE
        if style == "icon":
            return icon
        if style == "text":
            return label
        return '{} {}'.format(icon, label)

    @property
    def now_playing(self):
        return self._now_playing

    def set_now_playing(self, text):
        self._now_playing = text
        self._refresh_indicators()

    def _timer_text(self, timer):
        name = truncate(timer["label"], 10) if timer.get("label") else ""
        if timer.get("finished"):
            text = _("{name} done").format(name=name) if name else _("Done")
            return "%s %s" % (T.icon("clock"), text)
        parts = [T.icon("clock")]
        if name:
            parts.append(name)
        if timer.get("phase") == "rest":
            parts.append(T.icon("repeat"))
        parts.append(format_duration(timer["remaining"]))
        if timer.get("paused"):
            parts.append(T.icon("pause"))
        return " ".join(parts)

    @staticmethod
    def _sleep_text(seconds):
        return "%s %s" % (T.icon("sleep"), format_duration(seconds))

    def _timer_colour(self, timer):
        if timer.get("finished"):
            return T.DANGER
        if timer.get("paused"):
            return T.TEXT_MUTED
        if timer.get("phase") == "rest":
            # The break between rounds of a cycle.
            return T.ACCENT
        return T.DANGER if timer["remaining"] <= 10 else T.WARNING

    def _measure(self, text):
        if self._measurer is None:
            self._measurer = tkfont.Font(self, font=self._chip_font)
        return self._measurer.measure(text)

    def _chip_width(self, text):
        return self._measure(text) + 2 * T.SP_S + T.SP_S + 6

    def _fit_chips(self, running, sleep_left):
        """Pick the timer chips (and whether "now playing" fits) for the room.

        Chips are measured with every digit as "0", so the row does not
        reflow each second as the numbers change. Timers win over the
        track title; whatever does not fit is summarised as "+N".
        """
        room = self._free_width()
        if sleep_left is not None:
            room -= self._chip_width(_zero_digits(self._sleep_text(sleep_left)))
        shown = []
        limit = config.STATUS_MAX_TIMER_CHIPS
        more = self._measure("+99") + T.SP_S
        for index, timer in enumerate(running[:limit]):
            width = self._chip_width(_zero_digits(self._timer_text(timer)))
            reserve = more if index < len(running) - 1 else 0
            if width + reserve > room:
                break
            shown.append(timer)
            room -= width
        show_playing = False
        if self._now_playing and len(shown) == len(running):
            text = "%s %s" % (
                T.icon("music"),
                truncate(self._now_playing, config.STATUS_NOW_PLAYING_CHARS),
            )
            show_playing = self._chip_width(text) <= room
        return shown, show_playing

    def _refresh_indicators(self):
        try:
            running = self.timers.get_running()
        except Exception:
            running = []

        sleep_left = self.sleep_timer.remaining() if self.sleep_timer is not None else None
        shown, show_playing = self._fit_chips(running, sleep_left)
        limit = len(shown)
        layout = (
            tuple((t["id"], bool(t.get("finished"))) for t in shown),
            max(0, len(running) - limit),
            self._now_playing if show_playing else None,
            sleep_left is not None,
        )

        if layout == self._layout:
            for label, timer in zip(self._timer_labels, shown):
                label.config(text=self._timer_text(timer), fg=self._timer_colour(timer))
            if self._sleep_label is not None and sleep_left is not None:
                self._sleep_label.config(text=self._sleep_text(sleep_left))
            return

        self._layout = layout
        self._timer_labels = []
        self._sleep_label = None
        for widget in self.indicators.winfo_children():
            widget.destroy()

        for timer in shown:
            finished = bool(timer.get("finished"))
            chip_bg = T.BG_ACTIVE if finished else T.BG_RAISED
            chip = tk.Frame(self.indicators, bg=chip_bg)
            chip.pack(side=tk.LEFT, padx=(0, T.SP_S))
            label = tk.Label(
                chip,
                text=self._timer_text(timer),
                bg=chip_bg,
                fg=self._timer_colour(timer),
                font=self._chip_font,
                padx=T.SP_S,
                pady=3,
            )
            label.pack()
            self._timer_labels.append(label)
            if self.on_timer_click:
                # A tap on a ringing timer silences it and opens the
                # timers screen.
                for widget in (chip, label):
                    widget.bind("<Button-1>", lambda e, t=timer: self.on_timer_click(t))

        if len(running) > limit:
            tk.Label(
                self.indicators,
                text="+%d" % (len(running) - limit),
                bg=T.BG_SURFACE,
                fg=T.TEXT_DIM,
                font=T.font(T.SIZE_SMALL),
            ).pack(side=tk.LEFT)

        if sleep_left is not None:
            chip = tk.Frame(self.indicators, bg=T.BG_RAISED)
            chip.pack(side=tk.LEFT, padx=(T.SP_S, 0))
            self._sleep_label = tk.Label(
                chip,
                text=self._sleep_text(sleep_left),
                bg=T.BG_RAISED,
                fg=T.ACCENT,
                font=T.font(T.SIZE_BODY, "bold"),
                padx=T.SP_S,
                pady=3,
            )
            self._sleep_label.pack()

        if self._now_playing and show_playing:
            chip = tk.Frame(self.indicators, bg=T.BG_RAISED)
            chip.pack(side=tk.LEFT, padx=(T.SP_S, 0))
            tk.Label(
                chip,
                text="{} {}".format(
                    T.icon("music"), truncate(self._now_playing, config.STATUS_NOW_PLAYING_CHARS)
                ),
                bg=T.BG_RAISED,
                fg=T.ACCENT,
                font=T.font(T.SIZE_BODY, "bold"),
                padx=T.SP_S,
                pady=3,
            ).pack()
