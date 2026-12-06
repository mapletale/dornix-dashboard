# -*- coding: utf-8 -*-
"""Shopping list screen: tick lines off, add and remove them.

Lines arrive from a recipe card (the ingredients not ticked there) or are
typed into the box at the top. Ticked lines sink to the bottom, greyed
out, until "Clear ticked" removes them.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk
try:
    import tkMessageBox as messagebox
except ImportError:
    from tkinter import messagebox

from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _, ngettext
from dornix_dashboard.ui.components import Button, Card, ScrollableFrame, bind_tap, safe_text, truncate


class ShoppingView(tk.Frame):
    def __init__(self, parent, shopping_list, **kwargs):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, **kwargs)
        self.shopping = shopping_list
        self._build()
        self.shopping.add_listener(self._on_change)
        self.refresh()

    def _build(self):
        header = tk.Frame(self, bg=T.BG_DEEP)
        header.pack(fill=tk.X, padx=T.SP_L, pady=(T.SP_L, T.SP_S))
        tk.Label(
            header,
            text=_("SHOPPING LIST"),
            bg=T.BG_DEEP,
            fg=T.TEXT,
            font=T.font(T.SIZE_H1, "bold"),
        ).pack(side=tk.LEFT)
        self.count_label = tk.Label(
            header, text="", bg=T.BG_DEEP, fg=T.TEXT_DIM, font=T.font(T.SIZE_SMALL)
        )
        self.count_label.pack(side=tk.LEFT, padx=(T.SP_M, 0))
        Button(
            header, _("Clear all"), command=self.clear_all, variant="ghost", size=T.SIZE_SMALL
        ).pack(side=tk.RIGHT)
        Button(
            header, _("Clear ticked"), command=self.clear_done, variant="ghost", size=T.SIZE_SMALL
        ).pack(side=tk.RIGHT, padx=(0, T.SP_XS))

        entry_row = tk.Frame(self, bg=T.BG_DEEP)
        entry_row.pack(fill=tk.X, padx=T.SP_L, pady=(0, T.SP_S))
        self.entry_var = tk.StringVar(value="")
        self.entry = tk.Entry(
            entry_row,
            textvariable=self.entry_var,
            bg=T.BG_RAISED,
            fg=T.TEXT,
            insertbackground=T.TEXT,
            relief="flat",
            font=T.font(T.SIZE_BODY),
        )
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=T.SP_XS)
        self.entry.bind("<Return>", lambda e: self.add_typed())
        Button(entry_row, _("Add"), command=self.add_typed, variant="primary").pack(
            side=tk.LEFT, padx=(T.SP_XS, 0)
        )

        card = Card(self)
        card.pack(fill=tk.BOTH, expand=True, padx=T.SP_L, pady=(0, T.SP_L))
        self.scroll = ScrollableFrame(card.inner, bg=T.BG_SURFACE)
        self.scroll.pack(fill=tk.BOTH, expand=True)

    # -- actions -------------------------------------------------------------

    def add_typed(self):
        text = self.entry_var.get().strip()
        if text:
            self.shopping.add(text)
            self.entry_var.set("")

    def clear_done(self):
        self.shopping.clear_done()

    def clear_all(self):
        if not self.shopping.get_items():
            return
        if messagebox.askyesno(_("Shopping list"), _("Remove every line from the list?")):
            self.shopping.clear()

    def _on_change(self):
        try:
            if self.winfo_exists():
                self.refresh()
        except Exception:
            pass

    # -- drawing ---------------------------------------------------------------

    def refresh(self):
        body = self.scroll.inner
        for widget in body.winfo_children():
            widget.destroy()

        items = self.shopping.get_items()
        open_count = sum(1 for item in items if not item["done"])
        self.count_label.config(
            text=ngettext("{n} to buy", "{n} to buy", open_count).format(n=open_count)
            if items
            else ""
        )
        if not items:
            tk.Label(
                body,
                text=_(
                    "The list is empty.\n\nType a line above, or open a recipe and tap "
                    "“Shopping list” to add what you are missing."
                ),
                bg=T.BG_SURFACE,
                fg=T.TEXT_DIM,
                font=T.font(T.SIZE_BODY),
                justify="left",
                wraplength=max(240, T.CONTENT_W - 6 * T.SP_L),
            ).pack(anchor="w", padx=T.SP_M, pady=T.SP_M)
            return

        for item in items:
            self._row(body, item)

    def _row(self, parent, item):
        done = item["done"]
        row = tk.Frame(parent, bg=T.BG_SURFACE)
        row.pack(fill=tk.X, padx=T.SP_S, pady=1)
        box = tk.Label(
            row,
            text=T.icon("checked") if done else T.icon("unchecked"),
            bg=T.BG_SURFACE,
            fg=T.SUCCESS if done else T.TEXT_DIM,
            font=T.font(T.SIZE_RECIPE_INGREDIENT),
        )
        box.pack(side=tk.LEFT, padx=(0, T.SP_S))
        text = tk.Label(
            row,
            text=safe_text(item["text"]),
            bg=T.BG_SURFACE,
            fg=T.TEXT_DIM if done else T.TEXT,
            font=T.font(T.SIZE_RECIPE_INGREDIENT, "overstrike" if done else "normal"),
            anchor="w",
            justify="left",
        )
        text.pack(side=tk.LEFT, fill=tk.X, expand=True)
        remove = tk.Label(
            row,
            text=T.icon("delete"),
            bg=T.BG_SURFACE,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_BODY, "bold"),
            padx=T.SP_M,
        )
        remove.pack(side=tk.RIGHT)
        bind_tap(remove, lambda i=item["index"]: self.shopping.remove(i))
        if item.get("source"):
            tk.Label(
                row,
                text=truncate(item["source"], 24),
                bg=T.BG_SURFACE,
                fg=T.TEXT_DIM,
                font=T.font(T.SIZE_TINY),
            ).pack(side=tk.RIGHT, padx=(T.SP_S, 0))
        bind_tap((row, box, text), lambda i=item["index"]: self.shopping.toggle(i))
