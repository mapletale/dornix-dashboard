# -*- coding: utf-8 -*-
"""Timers screen, in two parts. The countdowns themselves live in core.timers.

Top, MINUTE timers: one small tile per preset (config.TIMERS). Tap - a beep
- the tile becomes its own countdown with a Stop button; at the end the
signal sounds and the tile is back as it was. Nothing to pause, restart or
close.

Below, INTERVAL timers: one card per interval (config.TIMER_INTERVALS),
showing its steps (6:00 then 0:30) on a timeline. Tap to start; it then
runs round after round, the timeline filling step by step and starting
empty again each round, with a beep at every change of step, until Stop.

Timers started elsewhere (a recipe step) get a tile of their own at the end
of the minute row while they run.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk

from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _
from dornix_dashboard.core.timers import REST
from dornix_dashboard.core.utils import format_duration
from dornix_dashboard.ui.components import Button, truncate

MINUTE_TILE_MIN_W = 112  # at scale 1.0
INTERVAL_CARD_MIN_W = 168


def _minutes_text(seconds):
    """ "5 min" for whole minutes, else "1:30"."""
    if seconds % 60 == 0 and seconds < 3600 * 10:
        return _("{n} min").format(n=seconds // 60)
    return format_duration(seconds)


class TimersView(tk.Frame):
    def __init__(self, parent, timer_service, **kwargs):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, **kwargs)
        self.service = timer_service
        self.minute_tiles = []
        self.interval_tiles = []
        self._extra_ids = None
        self._build()
        self._tick()

    # -- layout ------------------------------------------------------------

    def _build(self):
        header = tk.Frame(self, bg=T.BG_DEEP)
        header.pack(fill=tk.X, padx=T.SP_L, pady=(T.SP_L, T.SP_S))
        tk.Label(
            header, text=_("TIMERS"), bg=T.BG_DEEP, fg=T.TEXT, font=T.font(T.SIZE_H1, "bold")
        ).pack(side=tk.LEFT)
        self.hint = tk.Label(
            header, text="", bg=T.BG_DEEP, fg=T.WARNING, font=T.font(T.SIZE_SMALL)
        )
        self.hint.pack(side=tk.LEFT, padx=(T.SP_M, 0))

        body = tk.Frame(self, bg=T.BG_DEEP)
        body.pack(fill=tk.BOTH, expand=True, padx=T.SP_L, pady=(0, T.SP_L))
        self._section_title(body, _("Minute timers")).pack(fill=tk.X, padx=T.SP_XS)
        self.minute_grid = tk.Frame(body, bg=T.BG_DEEP)
        self.minute_grid.pack(fill=tk.BOTH, expand=True, pady=(T.SP_XS, T.SP_M))
        self._section_title(body, _("Interval timers")).pack(fill=tk.X, padx=T.SP_XS)
        self.interval_grid = tk.Frame(body, bg=T.BG_DEEP)
        self.interval_grid.pack(fill=tk.BOTH, expand=True, pady=(T.SP_XS, 0))
        self._build_minutes([])
        self._build_intervals()

    def _section_title(self, parent, text):
        return tk.Label(
            parent,
            text=text.upper(),
            bg=T.BG_DEEP,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_TINY, "bold"),
            anchor="w",
        )

    def _columns(self, minimum, count):
        width = T.CONTENT_W - 2 * T.SP_L
        fit = max(2, int(width // max(1, int(minimum * T.SCALE) + T.SP_XS * 2)))
        return max(1, min(fit, max(count, 1)))

    def _place(self, grid, tiles, minimum, shape_count):
        for child in grid.grid_slaves():
            child.grid_forget()
        columns = self._columns(minimum, shape_count)
        rows = (len(tiles) + columns - 1) // columns
        for column in range(columns):
            grid.grid_columnconfigure(column, weight=1, uniform="col")
        for row in range(max(rows, 1)):
            grid.grid_rowconfigure(row, weight=1, uniform="row")
        for index, tile in enumerate(tiles):
            row, column = divmod(index, columns)
            tile.grid(row=row, column=column, sticky="nsew", padx=T.SP_XS, pady=T.SP_XS)

    def _build_minutes(self, extras):
        """The preset tiles, then one tile per running timer that did not
        come from a tile (a recipe step)."""
        for tile in self.minute_tiles:
            tile.destroy()
        self.minute_tiles = []
        for index, (seconds, label, _rest, _rounds) in enumerate(self.service.presets):
            tile = TimerTile(
                self.minute_grid,
                _minutes_text(seconds),
                truncate(label, 14) if label else "",
                [],
                start=lambda i=index: self._start(self.service.start_minute, i),
                stop=self._stop,
            )
            tile.slot = "m%d" % index
            self.minute_tiles.append(tile)
        for timer in extras:
            tile = TimerTile(
                self.minute_grid,
                _minutes_text(timer["base"]),
                truncate(timer["title"], 14),
                [],
                start=None,
                stop=self._stop,
            )
            tile.timer_id = timer["id"]
            self.minute_tiles.append(tile)
        self._extra_ids = tuple(t["id"] for t in extras)
        self._place(self.minute_grid, self.minute_tiles, MINUTE_TILE_MIN_W, 99)

    def _build_intervals(self):
        for index, (seconds, label, rest, rounds) in enumerate(self.service.intervals):
            steps = [(seconds, T.WARNING, format_duration(seconds))]
            if rest:
                steps.append((rest, T.ACCENT, format_duration(rest)))
            # The steps themselves are on the timeline below.
            if rounds:
                caption = "%s \u00d7%d" % (T.icon("repeat"), rounds)
            else:
                caption = "%s %s" % (T.icon("repeat"), _("on repeat"))
            tile = TimerTile(
                self.interval_grid,
                truncate(label or _minutes_text(seconds), 14),
                caption,
                steps,
                start=lambda i=index: self._start(self.service.start_interval, i),
                stop=self._stop,
                interval=True,
            )
            tile.slot = "i%d" % index
            self.interval_tiles.append(tile)
        self._place(
            self.interval_grid,
            self.interval_tiles,
            INTERVAL_CARD_MIN_W,
            len(self.interval_tiles),
        )

    # -- actions -----------------------------------------------------------

    def _start(self, starter, index):
        if starter(index) is None:
            self._flash_hint(_("Too many timers - stop one first"))
        self.refresh()

    def _stop(self, timer_id):
        self.service.cancel(timer_id)
        self.refresh()

    def _flash_hint(self, text):
        self.hint.config(text=text)
        self.after(3000, lambda: self.hint.config(text=""))

    # -- showing -----------------------------------------------------------

    def refresh(self):
        timers = self.service.get_all()
        by_slot = dict((t["slot"], t) for t in timers if t["slot"])
        extras = [t for t in timers if not t["slot"]]
        if tuple(t["id"] for t in extras) != self._extra_ids:
            self._build_minutes(extras)
        by_id = dict((t["id"], t) for t in extras)
        for tile in self.minute_tiles + self.interval_tiles:
            if tile.slot:
                tile.show(by_slot.get(tile.slot))
            else:
                tile.show(by_id.get(tile.timer_id))

    def _tick(self):
        try:
            if self.winfo_ismapped():
                self.refresh()
        except Exception:
            pass
        self.after(T.TICK_CLOCK_MS, self._tick)


class TimerTile(tk.Frame):
    """One timer's tile. Idle: what it is, tap to start. Running: the time
    left, the progress (a timeline of steps for an interval timer) and
    Stop."""

    def __init__(self, parent, name, caption, steps, start, stop, interval=False):
        tk.Frame.__init__(self, parent, bg=T.BG_SURFACE, highlightthickness=0)
        self.slot = None
        self.timer_id = None
        self.start_command = start
        self.stop_command = stop
        self.steps = steps
        self.interval = interval
        self._running_id = None

        inner = tk.Frame(self, bg=T.BG_SURFACE)
        inner.pack(fill=tk.BOTH, expand=True, padx=T.SP_S, pady=T.SP_S)
        self.inner = inner
        # The stop row first in the packing order, so it never gets
        # squeezed off a short tile.
        self.stop_button = Button(
            inner,
            "%s %s" % (T.icon("stop"), _("Stop")),
            variant="danger",
            size=T.SIZE_SMALL,
            pady=max(2, T.SP_XS),
            command=self._stop,
        )
        self.timeline = Timeline(inner)
        if interval:
            self.name = tk.Label(
                inner,
                text=name,
                bg=T.BG_SURFACE,
                fg=T.TEXT,
                font=T.font(T.SIZE_H2, "bold"),
                anchor="w",
            )
            self.round = tk.Label(
                inner, text="", bg=T.BG_SURFACE, fg=T.ACCENT, font=T.font(T.SIZE_TINY, "bold")
            )
        self.value = tk.Label(
            inner,
            text="" if interval else name,
            bg=T.BG_SURFACE,
            fg=T.TEXT,
            font=T.font(T.SIZE_DISPLAY if interval else T.SIZE_H2, "bold", T.FAMILY_MONO),
        )
        self.caption = tk.Label(
            inner,
            text=caption,
            bg=T.BG_SURFACE,
            fg=T.TEXT_MUTED,
            font=T.font(T.SIZE_SMALL, "bold"),
        )
        self.idle_name = name
        self.idle_caption = caption
        self._layout(False)
        for widget in (self, inner, self.value, self.caption, self.timeline) + (
            (self.name, self.round) if interval else ()
        ):
            widget.bind("<Button-1>", self._tap)

    def _layout(self, running):
        for widget in self.inner.pack_slaves():
            widget.pack_forget()
        if self.interval:
            self.name.pack(side=tk.TOP, fill=tk.X)
            if running:
                self.stop_button.pack(side=tk.BOTTOM, fill=tk.X, pady=(T.SP_XS, 0))
            self.timeline.pack(side=tk.BOTTOM, fill=tk.X, pady=(T.SP_XS, 0))
            if running:
                self.value.pack(side=tk.TOP, expand=True)
                self.round.place(relx=1.0, x=0, y=0, anchor="ne", in_=self.name)
            else:
                self.round.place_forget()
                self.caption.pack(side=tk.TOP, expand=True)
        else:
            if running:
                self.stop_button.pack(side=tk.BOTTOM, fill=tk.X, pady=(T.SP_XS, 0))
                self.timeline.pack(side=tk.BOTTOM, fill=tk.X, pady=(T.SP_XS, 0))
            centre = (self.value, self.caption) if self.caption.cget("text") else (self.value,)
            for number, widget in enumerate(centre):
                widget.pack(side=tk.TOP, expand=number == 0, anchor="s" if len(centre) > 1 else "center")
            if len(centre) > 1:
                self.caption.pack_configure(expand=True, anchor="n")

    def _tap(self, _event=None):
        if self._running_id is None and self.start_command:
            self.start_command()

    def _stop(self):
        if self._running_id is not None:
            self.stop_command(self._running_id)

    def show(self, timer):
        running = timer is not None
        if running != (self._running_id is not None):
            self._running_id = timer["id"] if running else None
            if not self.interval:
                self.caption.config(
                    text=(self.idle_caption or self.idle_name) if running else self.idle_caption
                )
                if not running:
                    self.value.config(text=self.idle_name, fg=T.TEXT)
            self._layout(running)
        if not running:
            if self.interval:
                self.timeline.show(self.steps, 0, 0.0)
            return
        self._running_id = timer["id"]
        resting = timer.get("phase") == REST
        left = timer["remaining"]
        if resting:
            colour = T.ACCENT
        else:
            colour = T.DANGER if left <= 10 else T.WARNING
        self.value.config(text=format_duration(left), fg=colour)
        total = timer["total"] or 1
        done = 1.0 - float(left) / total
        if self.interval:
            steps = [(timer["base"], T.WARNING, format_duration(timer["base"]))]
            if timer["rest"]:
                steps.append((timer["rest"], T.ACCENT, format_duration(timer["rest"])))
            self.timeline.show(steps, 1 if resting else 0, done)
            rounds = timer.get("rounds") or 0
            number = timer.get("round") or 1
            self.round.config(
                text="%s %d" % (T.icon("repeat"), number)
                if not rounds
                else "%s %d/%d" % (T.icon("repeat"), number, rounds)
            )
        else:
            self.timeline.show([(total, colour, "")], 0, done)


class Timeline(tk.Canvas):
    """A timer's progress as a row of steps, each filling up in turn.

    A plain timer is one thin step. A cycle's round is two: the cooking
    time and the break, each labelled with its length; the one under way
    fills, the finished one stays full, the next one waits dimmed, and a
    new round starts empty again. A short break still gets a readable
    share of the width.
    """

    MIN_SHARE = 0.22

    def __init__(self, parent):
        self.thin = max(4, int(5 * T.SCALE))
        self.thick = max(12, int(16 * T.SCALE))
        tk.Canvas.__init__(
            self, parent, bg=T.BG_SURFACE, height=self.thin, highlightthickness=0, bd=0
        )
        self._state = None
        self.bind("<Configure>", lambda e: self._draw())

    def show(self, steps, index, fraction):
        """steps: [(seconds, colour, label)]; index: the step under way;
        fraction: how much of it is done."""
        state = (tuple(steps), index, round(max(0.0, min(1.0, fraction)), 3))
        if state == self._state:
            return
        self._state = state
        height = self.thick if any(label for _s, _c, label in steps) else self.thin
        if int(self.cget("height")) != height:
            self.config(height=height)
        self._draw()

    def _shares(self, steps):
        total = float(sum(max(1, seconds) for seconds, _c, _l in steps))
        shares = [max(1, seconds) / total for seconds, _c, _l in steps]
        if len(shares) > 1:
            small = [i for i, share in enumerate(shares) if share < self.MIN_SHARE]
            if small and len(small) < len(shares):
                spare = 1.0 - self.MIN_SHARE * len(small)
                rest_total = sum(share for i, share in enumerate(shares) if i not in small)
                shares = [
                    self.MIN_SHARE if i in small else share / rest_total * spare
                    for i, share in enumerate(shares)
                ]
        return shares

    def _draw(self):
        self.delete("all")
        if not self._state:
            return
        steps, index, fraction = self._state
        width = self.winfo_width()
        height = int(self.cget("height"))
        if width <= 1:
            return
        gap = max(2, int(3 * T.SCALE)) if len(steps) > 1 else 0
        usable = width - gap * (len(steps) - 1)
        x = 0
        font = T.font(T.SIZE_TINY, "bold", T.FAMILY_MONO)
        for number, (share, (seconds, colour, label)) in enumerate(zip(self._shares(steps), steps)):
            right = x + int(round(usable * share))
            if number == len(steps) - 1:
                right = width
            # The whole step, dimmed; then the part that is done, solid.
            self.create_rectangle(x, 0, right, height, fill=T.BG_RAISED, outline="")
            if number < index:
                filled = right
            elif number == index:
                filled = x + int((right - x) * fraction)
            else:
                filled = x
            if filled > x:
                self.create_rectangle(x, 0, filled, height, fill=colour, outline="")
            if label and right - x > 8 * len(label):
                # Light text with a dark shadow reads on the dimmed and the
                # filled part alike, also where the fill edge crosses it.
                centre_x, centre_y = (x + right) // 2, height // 2
                self.create_text(
                    centre_x + 1, centre_y + 1, text=label, fill=T.BG_DEEP, font=font
                )
                self.create_text(centre_x, centre_y, text=label, fill=T.TEXT, font=font)
            x = right + gap
