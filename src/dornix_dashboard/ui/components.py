# -*- coding: utf-8 -*-
"""Reusable widgets styled from the theme.

Everything is built on Frame and Label rather than tk.Button: the native
button draws its own border and highlight that cannot be reconciled with a
custom palette.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import threading
try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk
try:
    import tkFont as tkfont
except ImportError:
    import tkinter.font as tkfont

from dornix_dashboard import config
from dornix_dashboard.core import mainthread, mixer
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.compat import to_text


def safe_text(value):
    """Coerce anything to unicode for display. Never raises."""
    return to_text(value)


def pointer_inside(widget, event):
    """True when the pointer of `event` is over `widget` or a child of it.

    A button fires on release only when the finger is still on it, so
    sliding off a button cancels the press, as on any touch screen.
    """
    try:
        under = widget.winfo_containing(event.x_root, event.y_root)
    except Exception:
        return True
    while under is not None:
        if under is widget:
            return True
        under = getattr(under, "master", None)
    return False


def bind_tap(widgets, callback):
    """Call callback() when one of `widgets` is tapped.

    A tap is a press and release on the same widget without dragging a
    list in between: rows inside a scrolling list (shopping items, recipe
    ingredients) must not tick themselves when a finger scrolls past.
    """
    widgets = list(widgets) if isinstance(widgets, (list, tuple)) else [widgets]
    owner = widgets[0]

    def release(event):
        if ScrollableFrame.dragging() or not pointer_inside(owner, event):
            return None
        callback()
        return "break"

    for widget in widgets:
        widget.bind("<ButtonRelease-1>", release, add="+")


def truncate(value, limit):
    value = safe_text(value)
    if len(value) <= limit:
        return value
    return value[: max(0, limit - 1)] + "\u2026"


_measure_fonts = {}


def fit_text(value, font, width):
    """`value` cut with an ellipsis to fit `width` pixels in `font`.

    Returns (text, cut). Measured, not counted: "WWW" and "iii" differ
    threefold in width, so a character limit either cut short titles or
    let long ones spill over.
    """
    value = safe_text(value)
    try:
        measure = _measure_fonts.get(font)
        if measure is None:
            measure = _measure_fonts[font] = tkfont.Font(font=font)
        if measure.measure(value) <= width:
            return value, False
        low, high = 0, len(value)
        while low < high:  # the longest prefix that fits with the ellipsis
            middle = (low + high + 1) // 2
            if measure.measure(value[:middle].rstrip() + "\u2026") <= width:
                low = middle
            else:
                high = middle - 1
        return value[:low].rstrip() + "\u2026", True
    except Exception:
        limit = max(4, int(width // 7))
        return truncate(value, limit), len(value) > limit


class Tooltip(object):
    """A label with the full text that appears while the pointer rests.

    Placed inside the window rather than in a separate pop-up window: a
    kiosk window manager may stack pop-ups below the fullscreen window.
    """

    DELAY_MS = 450
    _shown = None

    def __init__(self, widgets, text):
        self.text = safe_text(text)
        self.widgets = widgets if isinstance(widgets, (list, tuple)) else [widgets]
        self._job = None
        for widget in self.widgets:
            widget.bind("<Enter>", self._schedule, add="+")
            widget.bind("<Leave>", self._hide, add="+")
            widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, event):
        self._cancel()
        if not self.text:
            return  # a reused card whose title fits
        widget = event.widget
        self._job = widget.after(self.DELAY_MS, lambda: self._show(widget, event))

    def _cancel(self):
        if self._job is not None:
            try:
                self.widgets[0].after_cancel(self._job)
            except Exception:
                pass
            self._job = None

    def _show(self, widget, event):
        self._job = None
        Tooltip.hide_any()
        try:
            top = widget.winfo_toplevel()
            label = tk.Label(
                top,
                text=self.text,
                bg=T.BG_RAISED,
                fg=T.TEXT,
                font=T.font(T.SIZE_SMALL),
                padx=T.SP_S,
                pady=T.SP_XS,
                relief="solid",
                bd=1,
                wraplength=max(200, int(top.winfo_width() * 0.45)),
                justify="left",
            )
            label.update_idletasks()
            x = widget.winfo_rootx() - top.winfo_rootx()
            y = widget.winfo_rooty() - top.winfo_rooty() + widget.winfo_height() + 2
            x = max(0, min(x, top.winfo_width() - label.winfo_reqwidth()))
            if y + label.winfo_reqheight() > top.winfo_height():
                y = max(0, widget.winfo_rooty() - top.winfo_rooty() - label.winfo_reqheight() - 2)
            label.place(x=x, y=y)
            label.lift()
            Tooltip._shown = label
        except Exception:
            Tooltip._shown = None

    def _hide(self, _event=None):
        self._cancel()
        Tooltip.hide_any()

    @classmethod
    def hide_any(cls):
        label, cls._shown = cls._shown, None
        if label is not None:
            try:
                label.destroy()
            except Exception:
                pass


class Button(tk.Frame):
    VARIANTS = {
        "default": (lambda: T.BG_RAISED, lambda: T.TEXT),
        "primary": (lambda: T.ACCENT_DIM, lambda: T.TEXT),
        "ghost": (lambda: T.BG_SURFACE, lambda: T.TEXT_MUTED),
        "danger": (lambda: T.BG_RAISED, lambda: T.DANGER),
        "success": (lambda: T.BG_RAISED, lambda: T.SUCCESS),
    }

    def __init__(
        self,
        parent,
        text,
        command=None,
        variant="default",
        size=None,
        width=None,
        icon=None,
        pady=None,
        padx=None,
        **kwargs
    ):
        bg_fn, fg_fn = self.VARIANTS.get(variant, self.VARIANTS["default"])
        self._base_bg = bg_fn()
        self._base_fg = fg_fn()

        tk.Frame.__init__(self, parent, bg=self._base_bg, highlightthickness=0, **kwargs)
        self.command = command
        self.enabled = True

        self.label = tk.Label(
            self,
            text=self._compose(text, icon),
            bg=self._base_bg,
            fg=self._base_fg,
            font=T.font(size or T.SIZE_BODY, "bold"),
            padx=T.SP_M if padx is None else padx,
            pady=T.SP_S if pady is None else pady,
        )
        if width:
            self.label.config(width=width)
        self.label.pack(fill=tk.BOTH, expand=True)

        for widget in (self, self.label):
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)
            widget.bind("<Button-1>", self._on_press)
            widget.bind("<ButtonRelease-1>", self._on_release)

    def _compose(self, text, icon):
        return '{}  {}'.format(icon, text) if icon else text

    def _paint(self, bg):
        self.config(bg=bg)
        self.label.config(bg=bg)

    def _on_enter(self, _event=None):
        if self.enabled:
            self._paint(T.BG_HOVER)

    def _on_leave(self, _event=None):
        self._paint(self._base_bg if self.enabled else T.BG_SURFACE)

    def _on_press(self, _event=None):
        if self.enabled:
            self._paint(T.BG_ACTIVE)

    def _on_release(self, event=None):
        if not self.enabled:
            return
        if (event is not None and not pointer_inside(self, event)) or ScrollableFrame.dragging():
            self._paint(self._base_bg)
            return
        self._paint(T.BG_HOVER)
        if self.command:
            self.command()

    def set_text(self, text, icon=None):
        self.label.config(text=self._compose(text, icon))

    def set_fg(self, colour):
        self.label.config(fg=colour)

    def set_enabled(self, enabled):
        self.enabled = enabled
        if enabled:
            self._paint(self._base_bg)
            self.label.config(fg=self._base_fg)
        else:
            self._paint(T.BG_SURFACE)
            self.label.config(fg=T.TEXT_DIM)


class NavButton(tk.Frame):
    """Primary navigation entry: icon above label, with an active bar."""

    # How much room a button takes: the full form has the icon above the
    # caption; "compact" puts them on one line; "icons" drops the caption.
    STYLES = ("full", "tight", "compact", "icons")

    def __init__(self, parent, icon, text, command=None, style="full", **kwargs):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, highlightthickness=0, **kwargs)
        self.command = command
        self.active = False

        self.indicator = tk.Frame(self, bg=T.BG_DEEP, width=max(2, T.SP_XS // 2))
        self.indicator.pack(side=tk.LEFT, fill=tk.Y)

        self.body = tk.Frame(self, bg=T.BG_DEEP)
        self.body.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        pad = int(getattr(config, "NAV_BUTTON_PAD", T.SP_S) * T.SCALE)
        icon_size = T.SIZE_H2 + 2 if style == "full" else T.SIZE_BODY
        self.icon_label = tk.Label(
            self.body, text=icon, bg=T.BG_DEEP, fg=T.TEXT_MUTED, font=T.font(icon_size)
        )
        self.text_label = tk.Label(
            self.body, text=text, bg=T.BG_DEEP, fg=T.TEXT_DIM, font=T.font(T.SIZE_TINY, "bold")
        )
        if style == "full":
            self.icon_label.pack(pady=(pad, 0))
            self.text_label.pack(pady=(1, T.SP_S))
        elif style == "tight":
            self.icon_label.pack(pady=(max(2, pad // 3), 0))
            self.text_label.pack(pady=(0, max(2, pad // 3)))
        elif style == "compact":
            self.icon_label.pack(side=tk.LEFT, padx=(T.SP_XS, T.SP_XS), pady=max(2, pad // 2))
            self.text_label.pack(side=tk.LEFT, pady=max(2, pad // 2))
        else:
            self.icon_label.pack(pady=max(2, pad // 2))

        for widget in (self, self.body, self.icon_label, self.text_label):
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)
            widget.bind("<Button-1>", self._on_click)

    def _paint(self, bg, icon_fg, text_fg, indicator):
        for widget in (self, self.body, self.icon_label, self.text_label):
            widget.config(bg=bg)
        self.icon_label.config(fg=icon_fg)
        self.text_label.config(fg=text_fg)
        self.indicator.config(bg=indicator)

    def _on_enter(self, _event=None):
        if not self.active:
            self._paint(T.BG_SURFACE, T.TEXT, T.TEXT_MUTED, T.BG_SURFACE)

    def _on_leave(self, _event=None):
        self.set_active(self.active)

    def _on_click(self, _event=None):
        if self.command:
            self.command()

    def set_active(self, active):
        self.active = active
        if active:
            self._paint(T.BG_SURFACE, T.ACCENT, T.TEXT, T.ACCENT)
        else:
            self._paint(T.BG_DEEP, T.TEXT_MUTED, T.TEXT_DIM, T.BG_DEEP)


class RailButton(tk.Frame):
    """Compact rail entry: icon and label on one line when they fit."""

    def __init__(self, parent, icon, text, command=None, **kwargs):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, highlightthickness=0, **kwargs)
        self.command = command
        self.active = False

        text_value, size = self._fit(icon, text)
        self.label = tk.Label(
            self,
            text=text_value,
            bg=T.BG_DEEP,
            fg=T.TEXT_MUTED,
            font=T.font(size, "bold"),
            pady=max(3, T.SP_XS),
            justify="center",
        )
        self.label.pack(fill=tk.BOTH, expand=True)

        for widget in (self, self.label):
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)
            widget.bind("<Button-1>", self._on_click)

    @staticmethod
    def _fit(icon, text):
        """(label text, font size) that fit the rail's width.

        A translated caption (the Russian "SETTINGS") can be wider than the rail:
        the icon then goes above it, and if that is not enough the
        caption gets a size smaller - never a word broken in two.
        """
        room = T.NAV_RAIL_W - 2 * T.SP_XS
        one_line = '{} {}'.format(icon, text)
        size = T.SIZE_TINY
        if tkfont.Font(font=T.font(size, "bold")).measure(one_line) <= room:
            return one_line, size
        while size > 6 and tkfont.Font(font=T.font(size, "bold")).measure(text) > room:
            size -= 1
        return '{}\n{}'.format(icon, text), size

    def _paint(self, bg, fg):
        self.config(bg=bg)
        self.label.config(bg=bg, fg=fg)

    def _on_enter(self, _event=None):
        if not self.active:
            self._paint(T.BG_SURFACE, T.TEXT)

    def _on_leave(self, _event=None):
        self.set_active(self.active)

    def _on_click(self, _event=None):
        if self.command:
            self.command()

    def set_active(self, active):
        self.active = active
        if active:
            self._paint(T.ACCENT_DIM, T.TEXT)
        else:
            self._paint(T.BG_DEEP, T.TEXT_MUTED)

    def set_text(self, icon, text):
        value, size = self._fit(icon, text)
        self.label.config(text=value, font=T.font(size, "bold"))


class VolumeControl(tk.Frame):
    """System volume with a visible numeric readout.

    The mixer tool runs on a worker thread: a slow or missing sound server
    can take a second or more, and that must never freeze touches or the
    clock.
    """

    def __init__(self, parent, step=None, **kwargs):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, **kwargs)
        self.step = step or config.VOLUME_STEP
        self.value = None
        self._busy = False
        self._pending_target = None

        self.readout = tk.Label(
            self,
            text="--",
            bg=T.BG_DEEP,
            fg=T.TEXT,
            font=T.font(T.SIZE_SMALL, "bold", T.FAMILY_MONO),
        )
        self.readout.pack(pady=(T.SP_XS, 1))

        buttons = tk.Frame(self, bg=T.BG_DEEP)
        buttons.pack(fill=tk.X, pady=(0, T.SP_XS))
        buttons.grid_columnconfigure(0, weight=1, uniform="vol")
        buttons.grid_columnconfigure(1, weight=1, uniform="vol")

        self.btn_down = self._make_button(buttons, "-", -self.step)
        self.btn_down.grid(row=0, column=0, sticky="ew", padx=(T.SP_XS, 1))
        self.btn_up = self._make_button(buttons, "+", self.step)
        self.btn_up.grid(row=0, column=1, sticky="ew", padx=(1, T.SP_XS))

        self.refresh()
        self.after(T.TICK_VOLUME_MS, self._tick)

    def _make_button(self, parent, caption, delta):
        label = tk.Label(
            parent, text=caption, bg=T.BG_RAISED, fg=T.TEXT, font=T.font(T.SIZE_H2, "bold"), pady=1
        )
        label.bind("<Button-1>", lambda e: self.change(delta))
        label.bind("<Enter>", lambda e: label.config(bg=T.BG_HOVER))
        label.bind("<Leave>", lambda e: label.config(bg=T.BG_RAISED))
        return label

    @staticmethod
    def read_system_volume():
        """Worker thread only: runs the mixer tool."""
        return mixer.get_volume()

    def _run(self, work):
        """Run work() on a thread, then show its result on the Tk thread."""
        if self._busy:
            return False
        self._busy = True

        def worker():
            try:
                value = work()
            except Exception:
                value = None
            mainthread.post(self._done, value)

        thread = threading.Thread(target=worker, name="Volume")
        thread.daemon = True
        thread.start()
        return True

    def _done(self, value):
        self._busy = False
        if not self.winfo_exists():
            return  # the menu was rebuilt in another style meanwhile
        if value is not None:
            self._display(value)
        elif self.value is None:
            self.readout.config(text="n/a", fg=T.TEXT_DIM)
        # A press that arrived while the mixer was busy is applied now,
        # instead of being lost.
        if self._pending_target is not None:
            target, self._pending_target = self._pending_target, None
            self._apply(target)

    def change(self, delta):
        base = self._pending_target
        if base is None:
            base = self.value if self.value is not None else 50
        target = max(0, min(100, base + delta))
        # Show immediately; the button should feel instant.
        self._display(target)
        if self._busy:
            self._pending_target = target
            return
        self._apply(target)

    def _apply(self, target):
        def work():
            return mixer.set_volume(target)

        if not self._run(work):
            self._pending_target = target

    def refresh(self):
        self._run(self.read_system_volume)

    def _display(self, value):
        self.value = value
        if value == 0:
            colour = T.TEXT_DIM
        elif value > 85:
            colour = T.WARNING
        else:
            colour = T.TEXT
        self.readout.config(text="%d%%" % value, fg=colour)

    def _tick(self):
        try:
            self.refresh()
        except Exception:
            pass
        self.after(T.TICK_VOLUME_MS, self._tick)


class IconButton(tk.Frame):
    """A small square button: an icon with a word underneath.

    The label stays because an icon alone is ambiguous for anything that
    cannot be undone - a bare cross could as easily mean "close" as
    "delete" - and the word costs only a few pixels at this size.
    """

    def __init__(self, parent, icon, caption, command=None, variant="default", **kwargs):
        self._base_bg = T.BG_RAISED
        self._base_fg = {"danger": T.DANGER, "success": T.SUCCESS, "accent": T.ACCENT}.get(
            variant, T.TEXT
        )

        tk.Frame.__init__(self, parent, bg=self._base_bg, highlightthickness=0, **kwargs)
        self.command = command
        self.enabled = True

        pad = max(2, int(config.DETAIL_ACTION_PADDING * T.SCALE))

        self.icon_label = tk.Label(
            self, text=icon, bg=self._base_bg, fg=self._base_fg, font=T.font(T.SIZE_ACTION_ICON)
        )
        self.icon_label.pack(pady=(pad, 0))

        self.caption_label = tk.Label(
            self,
            text=caption,
            bg=self._base_bg,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_ACTION_LABEL, "bold"),
        )
        if config.DETAIL_ACTION_SHOW_LABELS:
            self.caption_label.pack(pady=(0, pad))
        else:
            self.icon_label.pack_configure(pady=pad)

        for widget in (self, self.icon_label, self.caption_label):
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)
            widget.bind("<Button-1>", self._on_press)
            widget.bind("<ButtonRelease-1>", self._on_release)

    def _paint(self, background):
        for widget in (self, self.icon_label, self.caption_label):
            widget.config(bg=background)

    def _on_enter(self, _event=None):
        if self.enabled:
            self._paint(T.BG_HOVER)

    def _on_leave(self, _event=None):
        self._paint(self._base_bg if self.enabled else T.BG_SURFACE)

    def _on_press(self, _event=None):
        if self.enabled:
            self._paint(T.BG_ACTIVE)

    def _on_release(self, event=None):
        if not self.enabled:
            return
        if (event is not None and not pointer_inside(self, event)) or ScrollableFrame.dragging():
            self._paint(self._base_bg)
            return
        self._paint(T.BG_HOVER)
        if self.command:
            self.command()

    def set_enabled(self, enabled):
        self.enabled = enabled
        if enabled:
            self._paint(self._base_bg)
            self.icon_label.config(fg=self._base_fg)
            self.caption_label.config(fg=T.TEXT_DIM)
        else:
            self._paint(T.BG_SURFACE)
            self.icon_label.config(fg=T.TEXT_DIM)
            self.caption_label.config(fg=T.TEXT_DIM)

    def set_caption(self, caption):
        self.caption_label.config(text=caption)

    def set_icon(self, icon):
        self.icon_label.config(text=icon)


class Card(tk.Frame):
    def __init__(self, parent, padding=None, **kwargs):
        tk.Frame.__init__(self, parent, bg=T.BG_SURFACE, highlightthickness=0, **kwargs)
        pad = T.SP_M if padding is None else padding
        self.inner = tk.Frame(self, bg=T.BG_SURFACE)
        self.inner.pack(fill=tk.BOTH, expand=True, padx=pad, pady=pad)


class SectionTitle(tk.Label):
    def __init__(self, parent, text, **kwargs):
        tk.Label.__init__(
            self,
            parent,
            text=text.upper(),
            bg=T.BG_SURFACE,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_TINY, "bold"),
            anchor="w",
            **kwargs
        )


class Chip(tk.Frame):
    """Small pill for metadata such as time, servings or tags."""

    def __init__(self, parent, text, colour=None, bg=None, **kwargs):
        background = bg or T.BG_RAISED
        tk.Frame.__init__(self, parent, bg=background, **kwargs)
        tk.Label(
            self,
            text=text,
            bg=background,
            fg=colour or T.TEXT_MUTED,
            font=T.font(T.SIZE_TINY, "bold"),
            padx=T.SP_S,
            pady=max(2, T.SP_XS // 2),
        ).pack()


class FlowFrame(tk.Frame):
    """Lays its children out left to right, wrapping onto new rows.

    For short buttons whose number is not known in advance (quick labels,
    list entries): a row of them would run off a narrow screen.
    """

    def __init__(self, parent, gap=None, **kwargs):
        tk.Frame.__init__(self, parent, **kwargs)
        self.gap = T.SP_XS if gap is None else gap
        self.items = []
        self._width = 0
        self.bind("<Configure>", self._on_configure)

    def add(self, widget):
        self.items.append(widget)
        self._layout()
        return widget

    def clear(self):
        for widget in self.items:
            widget.destroy()
        self.items = []

    def _on_configure(self, event):
        if event.width != self._width:
            self._width = event.width
            self._layout()

    def _layout(self):
        width = self._width or self.winfo_width()
        if width <= 1:
            width = T.CONTENT_W // 2
        x = y = row_height = 0
        for widget in self.items:
            w = widget.winfo_reqwidth()
            h = widget.winfo_reqheight()
            if x and x + w > width:
                x, y = 0, y + row_height + self.gap
                row_height = 0
            widget.place(x=x, y=y)
            x += w + self.gap
            row_height = max(row_height, h)
        self.config(height=max(1, y + row_height))


class ProgressBar(tk.Frame):
    def __init__(self, parent, height=None, colour=None, **kwargs):
        bar_height = height or max(3, int(4 * T.SCALE))
        tk.Frame.__init__(self, parent, bg=T.BG_RAISED, height=bar_height, **kwargs)
        self.pack_propagate(False)
        self.colour = colour or T.ACCENT
        self.canvas = tk.Canvas(self, bg=T.BG_RAISED, height=bar_height, highlightthickness=0, bd=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self._fraction = 0.0
        self.canvas.bind("<Configure>", lambda e: self._redraw())

    def set_fraction(self, fraction):
        try:
            fraction = float(fraction)
        except (TypeError, ValueError):
            fraction = 0.0
        self._fraction = max(0.0, min(1.0, fraction))
        self._redraw()

    def _redraw(self):
        self.canvas.delete("all")
        width = self.canvas.winfo_width()
        height = self.canvas.winfo_height()
        if width <= 1:
            return
        filled = int(width * self._fraction)
        if filled > 0:
            self.canvas.create_rectangle(0, 0, filled, height, fill=self.colour, outline="")


class ScrollableFrame(tk.Frame):
    """Scrollable area.

    The wheel is bound once for the whole application, and each event goes
    to the scrollable frame under the pointer. The old version bound the
    wheel on hover and unbound *every* wheel handler on leave, so moving
    from one list to another (or over a child widget, which counts as
    leaving) could leave neither of them scrolling.
    """

    _registry = []
    _installed = False

    def __init__(self, parent, bg=None, fit_width=False, **kwargs):
        """fit_width: as wide as the content (a side menu), instead of
        stretching the content to the frame."""
        background = bg or T.BG_DEEP
        tk.Frame.__init__(self, parent, bg=background, **kwargs)
        self.fit_width = fit_width

        self.canvas = tk.Canvas(self, bg=background, highlightthickness=0, bd=0)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.inner = tk.Frame(self.canvas, bg=background)
        self._window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")

        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)

        ScrollableFrame._registry.append(self)
        self.bind("<Destroy>", self._on_destroy, add="+")
        if not ScrollableFrame._installed:
            ScrollableFrame._installed = True
            for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                self.bind_all(sequence, ScrollableFrame._dispatch_wheel, add="+")
            # Touch screens have no wheel: dragging a finger scrolls too.
            self.bind_all("<ButtonPress-1>", ScrollableFrame._drag_start, add="+")
            self.bind_all("<B1-Motion>", ScrollableFrame._drag_move, add="+")
            self.bind_all("<ButtonRelease-1>", ScrollableFrame._drag_end, add="+")

    def _on_destroy(self, event):
        if event.widget is self and self in ScrollableFrame._registry:
            ScrollableFrame._registry.remove(self)

    # -- finger scrolling ----------------------------------------------------
    # One drag at a time, app-wide. "all" bindings run after the widget's
    # own, so a button's release handler still sees the drag and ignores
    # the tap; the state is cleared after the release has been handled.
    _drag = None
    DRAG_THRESHOLD_PX = 12
    _NO_DRAG = (tk.Entry, tk.Text, tk.Listbox, tk.Scale, tk.Scrollbar, tk.Spinbox)

    @classmethod
    def dragging(cls):
        return bool(cls._drag and cls._drag["active"])

    @staticmethod
    def _frame_under(event):
        widget = getattr(event, "widget", None)
        try:
            under = widget.winfo_containing(event.x_root, event.y_root)
        except Exception:
            under = widget
        while under is not None:
            if isinstance(under, ScrollableFrame) and under in ScrollableFrame._registry:
                return under
            under = getattr(under, "master", None)
        return None

    @classmethod
    def _drag_start(cls, event):
        cls._drag = None
        if isinstance(getattr(event, "widget", None), cls._NO_DRAG):
            return
        frame = cls._frame_under(event)
        if frame is None or frame._content_fits():
            return
        cls._drag = {
            "frame": frame,
            "y": event.y_root,
            "top": frame.canvas.yview()[0],
            "active": False,
        }

    @classmethod
    def _drag_move(cls, event):
        drag = cls._drag
        if not drag:
            return
        dy = event.y_root - drag["y"]
        threshold = max(cls.DRAG_THRESHOLD_PX, int(cls.DRAG_THRESHOLD_PX * T.SCALE))
        if not drag["active"] and abs(dy) < threshold:
            return
        drag["active"] = True
        frame = drag["frame"]
        try:
            height = max(1, frame.inner.winfo_reqheight())
            frame.canvas.yview_moveto(max(0.0, drag["top"] - float(dy) / height))
        except tk.TclError:
            cls._drag = None

    @classmethod
    def _drag_end(cls, _event):
        cls._drag = None

    @staticmethod
    def _dispatch_wheel(event):
        widget = getattr(event, "widget", None)
        # Listboxes and text fields scroll themselves.
        if isinstance(widget, (tk.Listbox, tk.Text)):
            return
        try:
            under = widget.winfo_containing(event.x_root, event.y_root)
        except Exception:
            under = widget
        while under is not None:
            if isinstance(under, ScrollableFrame) and under in ScrollableFrame._registry:
                under._on_wheel(event)
                return
            under = getattr(under, "master", None)

    def _on_inner_configure(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        if self.fit_width:
            self.canvas.configure(width=self.inner.winfo_reqwidth())

    def _on_canvas_configure(self, event):
        if not self.fit_width:
            self.canvas.itemconfig(self._window, width=event.width)

    def _content_fits(self):
        try:
            return self.inner.winfo_reqheight() <= self.canvas.winfo_height()
        except Exception:
            return False

    def _on_wheel(self, event):
        if self._content_fits():
            # Scrolling content shorter than the view only shifts it about.
            return
        try:
            delta = getattr(event, "delta", 0)
            if getattr(event, "num", None) == 5 or delta < 0:
                self.canvas.yview_scroll(1, "units")
            elif getattr(event, "num", None) == 4 or delta > 0:
                self.canvas.yview_scroll(-1, "units")
        except Exception:
            pass

    def scroll_to_top(self):
        self.canvas.yview_moveto(0)
