# -*- coding: utf-8 -*-
"""A drop-down list for touch screens: one button, a list to pick from.

The list opens over the whole window (on a dimmed backdrop: a tap beside
it closes it) rather than as a pop-up window, which a kiosk window manager
may put behind the fullscreen dashboard. Long lists get a filter box and
scroll by dragging with a finger as well as with the wheel.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk

from dornix_dashboard.core import fonts
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _
from dornix_dashboard.core.compat import to_text
from dornix_dashboard.ui.components import Button

FILTER_FROM = 12  # lists at least this long get a filter box
DRAG_THRESHOLD_PX = 8


class Dropdown(tk.Frame):
    def __init__(self, parent, choices, on_change=None, search=None, **kwargs):
        """choices: [(value, label)]; labels are shown as given.
        search: optional {value: extra words} the filter box also matches."""
        tk.Frame.__init__(self, parent, bg=kwargs.pop("bg", T.BG_SURFACE), **kwargs)
        self.choices = list(choices)
        self.on_change = on_change
        self.search = search or {}
        self.value = self.choices[0][0] if self.choices else None
        self.button = Button(self, self._caption(), command=self.open, size=T.SIZE_SMALL)
        self.button.pack(side=tk.LEFT)
        self._layer = None

    # -- value -----------------------------------------------------------

    def label_of(self, value):
        for option, label in self.choices:
            if option == value:
                return label
        return to_text(value) if value is not None else ""

    def _caption(self):
        return "%s  %s" % (self.label_of(self.value), T.icon("down"))

    def set(self, value):
        self.value = value
        self.button.set_text(self._caption())

    def pick(self, value):
        """Choose `value` as if tapped in the list."""
        self.close()
        changed = value != self.value
        self.set(value)
        if changed and self.on_change:
            self.on_change()

    # -- the list --------------------------------------------------------

    def open(self):
        if self._layer is not None:
            self.close()
            return
        top = self.winfo_toplevel()
        layer = tk.Frame(top, bg=T.BG_DEEP)
        layer.place(x=0, y=0, relwidth=1, relheight=1)
        layer.bind("<Button-1>", lambda e: self.close())
        self._layer = layer

        width = max(260, min(int(top.winfo_width() * 0.6), 640))
        height = max(200, int(top.winfo_height() * 0.8))
        # A short list (the languages) gets a panel that fits it.
        line = fonts.linespace(T.FAMILY, T.SIZE_BODY) or int(T.SIZE_BODY * 1.7)
        fitted = (len(self.choices) + 1) * line + 3 * T.SP_S + int(T.SIZE_SMALL * 3)
        height = min(height, max(200, fitted))
        panel = tk.Frame(
            layer, bg=T.BG_RAISED, bd=0, highlightthickness=1, highlightbackground=T.ACCENT_DIM
        )
        panel.place(relx=0.5, rely=0.5, anchor="center", width=width, height=height)

        head = tk.Frame(panel, bg=T.BG_RAISED)
        head.pack(side=tk.TOP, fill=tk.X, padx=T.SP_S, pady=T.SP_S)
        Button(head, _("Close"), command=self.close, variant="ghost", size=T.SIZE_SMALL).pack(
            side=tk.RIGHT
        )
        self.filter_var = tk.StringVar(value="")
        if len(self.choices) >= FILTER_FROM:
            tk.Label(
                head,
                text=_("Search"),
                bg=T.BG_RAISED,
                fg=T.TEXT_DIM,
                font=T.font(T.SIZE_SMALL, "bold"),
            ).pack(side=tk.LEFT)
            entry = tk.Entry(
                head,
                textvariable=self.filter_var,
                bg=T.BG_SURFACE,
                fg=T.TEXT,
                insertbackground=T.ACCENT,
                relief="flat",
                font=T.font(T.SIZE_BODY),
            )
            entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=T.SP_S, ipady=T.SP_XS)
            entry.bind("<KeyRelease>", lambda e: self._fill())
            entry.bind("<Return>", lambda e: self._pick_first())
            entry.focus_set()

        body = tk.Frame(panel, bg=T.BG_RAISED)
        body.pack(fill=tk.BOTH, expand=True, padx=T.SP_S, pady=(0, T.SP_S))
        scrollbar = tk.Scrollbar(body, orient=tk.VERTICAL, width=max(12, T.SP_L))
        self.listbox = tk.Listbox(
            body,
            bg=T.BG_SURFACE,
            fg=T.TEXT,
            selectbackground=T.ACCENT_DIM,
            selectforeground=T.TEXT,
            font=T.font(T.SIZE_BODY),
            activestyle="none",
            bd=0,
            highlightthickness=0,
            exportselection=False,
            yscrollcommand=scrollbar.set,
        )
        scrollbar.config(command=self.listbox.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.listbox.bind("<ButtonPress-1>", self._press)
        self.listbox.bind("<B1-Motion>", self._drag)
        self.listbox.bind("<ButtonRelease-1>", self._release)
        self.listbox.bind("<Return>", lambda e: self._pick_active())
        layer.bind_all("<Escape>", lambda e: self.close())
        self._fill()

    def _fill(self):
        wanted = to_text(self.filter_var.get()).strip().lower()
        self.visible = [
            (value, label)
            for value, label in self.choices
            if wanted in label.lower() or wanted in to_text(self.search.get(value, "")).lower()
        ]
        self.listbox.delete(0, tk.END)
        for _value, label in self.visible:
            self.listbox.insert(tk.END, " " + label)
        for index, (value, _label) in enumerate(self.visible):
            if value == self.value:
                self.listbox.selection_set(index)
                self.listbox.see(index)
                break

    def _press(self, event):
        self._drag_from = event.y
        self._dragged = False
        return "break"  # no selection until the finger is lifted

    def _drag(self, event):
        moved = event.y - self._drag_from
        line = max(1, self.listbox.bbox(0)[3] if self.listbox.bbox(0) else 20)
        if abs(moved) >= max(DRAG_THRESHOLD_PX, line):
            self._dragged = True
            self.listbox.yview_scroll(-int(moved / line), "units")
            self._drag_from = event.y
        return "break"

    def _release(self, event):
        if self._dragged:
            return "break"
        index = self.listbox.nearest(event.y)
        if 0 <= index < len(self.visible):
            self.pick(self.visible[index][0])
        return "break"

    def _pick_first(self):
        if self.visible:
            self.pick(self.visible[0][0])

    def _pick_active(self):
        selection = self.listbox.curselection()
        if selection:
            self.pick(self.visible[int(selection[0])][0])

    def close(self):
        layer, self._layer = self._layer, None
        if layer is not None:
            try:
                layer.unbind_all("<Escape>")
                layer.destroy()
            except Exception:
                pass
