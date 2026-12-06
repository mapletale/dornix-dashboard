# -*- coding: utf-8 -*-
"""Timers screen. The countdowns themselves live in core.timers.

Top: the timers that are running, each with its time left and the three
things you do to a kitchen timer - one more minute, pause, stop. Below:
one tile per preset (tap to start; tap again to start a second one) and a
"Custom" tile that opens a duration picker with big +/- buttons, which
works with a finger or a trackpad and needs no keyboard.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk

from dornix_dashboard import config
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _
from dornix_dashboard.core.timers import quick_labels
from dornix_dashboard.core.utils import format_duration
from dornix_dashboard.ui.components import Button, Card, FlowFrame, ProgressBar, truncate

CARD_MIN_W = 230  # at scale 1.0
TILE_MIN_W = 150
CUSTOM_MAX_SEC = 12 * 3600


class TimersView(tk.Frame):
    def __init__(self, parent, timer_service, **kwargs):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, **kwargs)
        self.service = timer_service
        self.cards = {}
        self._layout = None
        self.custom_seconds = 5 * 60
        self.custom_label = ""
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
            header,
            text=_("tap a tile to start a timer"),
            bg=T.BG_DEEP,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_SMALL),
        )
        self.hint.pack(side=tk.LEFT, padx=(T.SP_M, 0))
        self.btn_stop_all = Button(
            header, _("Stop all"), command=self._stop_all, variant="ghost", size=T.SIZE_SMALL
        )
        self.btn_stop_all.pack(side=tk.RIGHT)

        # Packed only while timers run (see _render_active).
        self.active_area = tk.Frame(self, bg=T.BG_DEEP)

        self.lower = tk.Frame(self, bg=T.BG_DEEP)
        self.lower.pack(fill=tk.BOTH, expand=True, padx=T.SP_L, pady=(T.SP_S, T.SP_L))

        self.presets_frame = tk.Frame(self.lower, bg=T.BG_DEEP)
        self.custom_frame = tk.Frame(self.lower, bg=T.BG_DEEP)
        self._build_presets()
        self._build_custom()
        self.presets_frame.pack(fill=tk.BOTH, expand=True)

    def _columns(self, minimum):
        width = T.CONTENT_W - 2 * T.SP_L
        return max(2, min(6, int(width // max(1, int(minimum * T.SCALE) + T.SP_XS * 2))))

    def _build_presets(self):
        grid = self.presets_frame
        columns = self._columns(TILE_MIN_W)
        tiles = [(seconds, label) for seconds, label in self.service.presets]
        count = len(tiles) + 1  # and the custom tile
        rows = (count + columns - 1) // columns
        for column in range(columns):
            grid.grid_columnconfigure(column, weight=1, uniform="preset")
        for row in range(rows):
            grid.grid_rowconfigure(row, weight=1, uniform="presetrow")
        self._preset_shape = (rows, columns)
        self._tiles_capped = None
        grid.bind("<Configure>", self._fit_tiles)

        for index, (seconds, label) in enumerate(tiles):
            row, column = divmod(index, columns)
            self._preset_tile(grid, seconds, label, index).grid(
                row=row, column=column, sticky="nsew", padx=T.SP_XS, pady=T.SP_XS
            )
        row, column = divmod(len(tiles), columns)
        self._custom_tile(grid).grid(
            row=row, column=column, sticky="nsew", padx=T.SP_XS, pady=T.SP_XS
        )

    def _fit_tiles(self, event):
        """Tiles fill the space, but no taller than they are wide.

        On a landscape screen the rows share the height; on a portrait one
        that would make each tile a tall narrow slab, so they keep a tile's
        proportions and the spare space stays below them.
        """
        rows, columns = self._preset_shape
        cap = int(event.width / max(1, columns) * 0.75)
        capped = event.height / max(1, rows) > cap
        if capped == self._tiles_capped:
            return
        self._tiles_capped = capped
        for row in range(rows):
            if capped:
                self.presets_frame.grid_rowconfigure(row, weight=0, minsize=cap, uniform="")
            else:
                self.presets_frame.grid_rowconfigure(row, weight=1, minsize=0, uniform="presetrow")

    def _tile(self, parent, big, small, command, colour=None):
        card = Card(parent, padding=T.SP_S)
        holder = card.inner
        centre = tk.Frame(holder, bg=T.BG_SURFACE)
        centre.pack(expand=True)
        value = tk.Label(
            centre,
            text=big,
            bg=T.BG_SURFACE,
            fg=colour or T.TEXT,
            font=T.font(T.SIZE_H1, "bold", T.FAMILY_MONO),
        )
        value.pack()
        caption = tk.Label(
            centre,
            text=small,
            bg=T.BG_SURFACE,
            fg=T.TEXT_MUTED,
            font=T.font(T.SIZE_SMALL, "bold"),
        )
        caption.pack()
        widgets = (card, holder, centre, value, caption)

        def paint(colour):
            for widget in widgets:
                widget.config(bg=colour)

        for widget in widgets:
            widget.bind("<Button-1>", lambda e: command())
            widget.bind("<Enter>", lambda e: paint(T.BG_HOVER))
            widget.bind("<Leave>", lambda e: paint(T.BG_SURFACE))
        return card

    def _preset_tile(self, parent, seconds, label, index):
        if seconds % 60 == 0 and seconds < 3600 * 10:
            big = _("{n} min").format(n=seconds // 60)
        else:
            big = format_duration(seconds)
        return self._tile(
            parent, big, truncate(label, 16) if label else " ", lambda: self._start_preset(index)
        )

    def _custom_tile(self, parent):
        return self._tile(parent, "+", _("Custom"), self.open_custom, colour=T.ACCENT)

    def _build_custom(self):
        frame = self.custom_frame
        card = Card(frame)
        card.pack(fill=tk.BOTH, expand=True)
        inner = card.inner

        top = tk.Frame(inner, bg=T.BG_SURFACE)
        top.pack(fill=tk.X)
        tk.Label(
            top,
            text=_("New timer"),
            bg=T.BG_SURFACE,
            fg=T.TEXT_MUTED,
            font=T.font(T.SIZE_SMALL, "bold"),
        ).pack(side=tk.LEFT)

        self.custom_value = tk.Label(
            inner,
            text="",
            bg=T.BG_SURFACE,
            fg=T.ACCENT,
            font=T.font(T.SIZE_DISPLAY + 6, "bold", T.FAMILY_MONO),
        )
        self.custom_value.pack(pady=(0, T.SP_S))

        steps = tk.Frame(inner, bg=T.BG_SURFACE)
        steps.pack(fill=tk.X)
        deltas = [
            (-600, "-10"),
            (-60, "-1"),
            (-10, _("-10 s")),
            (10, _("+10 s")),
            (60, "+1"),
            (600, "+10"),
        ]
        for column, (delta, caption) in enumerate(deltas):
            steps.grid_columnconfigure(column, weight=1, uniform="step")
            if delta in (-600, -60, 60, 600):
                caption = _("{delta} min").format(delta=caption)
            Button(steps, caption, command=lambda d=delta: self._adjust(d), size=T.SIZE_BODY).grid(
                row=0, column=column, sticky="ew", padx=1
            )

        tk.Label(
            inner,
            text=_("Name (optional)"),
            bg=T.BG_SURFACE,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_TINY, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(T.SP_M, T.SP_XS))

        self.labels_flow = FlowFrame(inner, bg=T.BG_SURFACE)
        self.labels_flow.pack(fill=tk.X)
        self.label_buttons = {}
        for text in quick_labels():
            button = Button(
                self.labels_flow,
                text,
                variant="ghost",
                size=T.SIZE_SMALL,
                command=lambda t=text: self._pick_label(t),
            )
            self.labels_flow.add(button)
            self.label_buttons[text] = button

        # The name field and the buttons share the bottom row. It goes first
        # in the packing order (before=top), so on a short screen with running
        # timers above it the quick names give way, never Start.
        bottom = tk.Frame(inner, bg=T.BG_SURFACE)
        bottom.pack(side=tk.BOTTOM, fill=tk.X, pady=(T.SP_S, 0), before=top)
        Button(bottom, _("Start"), command=self._start_custom, variant="primary").pack(
            side=tk.RIGHT
        )
        Button(bottom, _("Cancel"), command=self.close_custom, variant="ghost").pack(
            side=tk.RIGHT, padx=(T.SP_S, T.SP_S)
        )
        self.name_var = tk.StringVar(value="")
        entry = tk.Entry(
            bottom,
            textvariable=self.name_var,
            bg=T.BG_RAISED,
            fg=T.TEXT,
            insertbackground=T.TEXT,
            relief="flat",
            font=T.font(T.SIZE_BODY),
        )
        entry.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        entry.bind("<KeyRelease>", lambda e: self._paint_labels())
        entry.bind("<Return>", lambda e: self._start_custom())
        self._paint_custom()

    # -- custom timer ------------------------------------------------------

    def open_custom(self):
        self.presets_frame.pack_forget()
        self.custom_frame.pack(fill=tk.BOTH, expand=True)
        self.name_var.set("")
        self._paint_custom()

    def close_custom(self):
        self.custom_frame.pack_forget()
        self.presets_frame.pack(fill=tk.BOTH, expand=True)

    def _adjust(self, delta):
        self.custom_seconds = max(10, min(CUSTOM_MAX_SEC, self.custom_seconds + delta))
        self._paint_custom()

    def _pick_label(self, text):
        self.name_var.set("" if self.name_var.get() == text else text)
        self._paint_labels()

    def _paint_custom(self):
        self.custom_value.config(text=format_duration(self.custom_seconds))
        self._paint_labels()

    def _paint_labels(self):
        chosen = self.name_var.get().strip()
        for text, button in self.label_buttons.items():
            button.set_fg(T.ACCENT if text == chosen else T.TEXT_MUTED)

    def _start_custom(self):
        if self.service.start(self.custom_seconds, self.name_var.get().strip()) is None:
            self._flash_hint(_("Too many timers - stop one first"))
            return
        self._click(True)
        self.close_custom()
        self.refresh()

    # -- actions -----------------------------------------------------------

    def _click(self, high=True):
        """Audible feedback for a timer button (TIMER_CLICK_SOUND)."""
        sfx = getattr(self.service, "sfx", None)
        if sfx is not None and getattr(config, "TIMER_CLICK_SOUND", True):
            try:
                sfx.click(high)
            except Exception:
                pass

    def _start_preset(self, index):
        if self.service.start_preset(index) is None:
            self._flash_hint(_("Too many timers - stop one first"))
        else:
            self._click(True)
        self.refresh()

    def _flash_hint(self, text):
        self.hint.config(text=text, fg=T.WARNING)
        self.after(
            3000, lambda: self.hint.config(text=_("tap a tile to start a timer"), fg=T.TEXT_DIM)
        )

    def _stop_all(self):
        self.service.stop_all()
        self._click(False)
        self.refresh()

    def _act(self, action, timer_id):
        action(timer_id)
        # Stopping and pausing sound lower; +1 min and resuming higher.
        timer = self.service.get(timer_id)
        off = action == self.service.cancel or bool(timer and timer.get("paused"))
        self._click(not off)
        self.refresh()

    # -- active timers -----------------------------------------------------

    def _render_active(self, timers):
        for widget in self.active_area.winfo_children():
            widget.destroy()
        self.cards = {}
        if not timers:
            # Taken off the screen, not just emptied: Tk keeps a frame at
            # the size of its last children after they are destroyed,
            # which left a black band above the tiles.
            self.active_area.pack_forget()
            return
        if not self.active_area.winfo_manager():
            self.active_area.pack(fill=tk.X, padx=T.SP_L, pady=(0, T.SP_S), before=self.lower)
        columns = self._columns(CARD_MIN_W)
        for column in range(columns):
            self.active_area.grid_columnconfigure(column, weight=1, uniform="active")
        for index, timer in enumerate(timers):
            row, column = divmod(index, columns)
            self._active_card(timer).grid(
                row=row, column=column, sticky="nsew", padx=T.SP_XS, pady=T.SP_XS
            )

    def _active_card(self, timer):
        card = Card(self.active_area, padding=T.SP_S)
        inner = card.inner
        title = tk.Label(
            inner,
            text="",
            bg=T.BG_SURFACE,
            fg=T.TEXT,
            font=T.font(T.SIZE_SMALL, "bold"),
            anchor="w",
        )
        title.pack(fill=tk.X)
        value = tk.Label(
            inner,
            text="",
            bg=T.BG_SURFACE,
            fg=T.WARNING,
            font=T.font(T.SIZE_DISPLAY, "bold", T.FAMILY_MONO),
        )
        value.pack(pady=(0, T.SP_XS))
        bar = ProgressBar(inner)
        bar.pack(fill=tk.X, pady=(0, T.SP_S))

        buttons = tk.Frame(inner, bg=T.BG_SURFACE)
        buttons.pack(fill=tk.X)
        for column in range(3):
            buttons.grid_columnconfigure(column, weight=1, uniform="tbtn")
        timer_id = timer["id"]
        plus = Button(
            buttons,
            _("+1 min"),
            size=T.SIZE_SMALL,
            command=lambda: self._act(self.service.add_time, timer_id),
        )
        plus.grid(row=0, column=0, sticky="ew", padx=1)
        pause = Button(
            buttons,
            "",
            size=T.SIZE_SMALL,
            command=lambda: self._act(self.service.pause, timer_id),
        )
        pause.grid(row=0, column=1, sticky="ew", padx=1)
        stop = Button(
            buttons,
            "",
            variant="danger",
            size=T.SIZE_SMALL,
            command=lambda: self._act(self.service.cancel, timer_id),
        )
        stop.grid(row=0, column=2, sticky="ew", padx=1)
        self.cards[timer_id] = {
            "title": title,
            "value": value,
            "bar": bar,
            "pause": pause,
            "stop": stop,
        }
        return card

    def _paint_card(self, timer):
        card = self.cards.get(timer["id"])
        if not card:
            return
        card["title"].config(text=truncate(timer["title"], 28))
        if timer["finished"]:
            card["value"].config(text=_("DONE"), fg=T.DANGER)
            card["bar"].colour = T.DANGER
            card["bar"].set_fraction(1)
            card["pause"].set_enabled(False)
            card["pause"].set_text(_("Pause"))
            card["stop"].set_text(_("Close"))
            return
        if timer["paused"]:
            colour = T.TEXT_MUTED
        else:
            colour = T.DANGER if timer["remaining"] <= 10 else T.WARNING
        card["value"].config(text=format_duration(timer["remaining"]), fg=colour)
        total = timer["total"] or 1
        card["bar"].colour = colour
        card["bar"].set_fraction(1.0 - float(timer["remaining"]) / total)
        card["pause"].set_enabled(True)
        card["pause"].set_text(_("Resume") if timer["paused"] else _("Pause"))
        card["stop"].set_text(_("Stop"))

    def refresh(self):
        timers = self.service.get_all()
        layout = tuple((t["id"], t["finished"]) for t in timers)
        if layout != self._layout:
            self._layout = layout
            self._render_active(timers)
        for timer in timers:
            self._paint_card(timer)
        self.btn_stop_all.set_enabled(bool(timers))

    def _tick(self):
        try:
            if self.winfo_ismapped():
                self.refresh()
        except Exception:
            pass
        self.after(T.TICK_CLOCK_MS, self._tick)
