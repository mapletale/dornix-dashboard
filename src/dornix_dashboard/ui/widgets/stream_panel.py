# -*- coding: utf-8 -*-
"""Video > STREAM: open a network stream by its address, as in VLC.

An address field with Play, the streams saved in the settings and the
recently played ones. Tapping a row plays it. The view does the playing;
this widget only collects the address and shows what happened.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk

from dornix_dashboard.core import streams
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _
from dornix_dashboard.ui.components import Button, Card, ScrollableFrame, SectionTitle, safe_text
from dornix_dashboard.core.compat import to_text

EXAMPLES = (
    "http://192.168.1.10:8080/stream",
    "rtsp://192.168.1.20:554/live",
    "udp://@239.0.0.1:1234",
)


class StreamPanel(tk.Frame):
    def __init__(self, parent, history, on_play, **kwargs):
        """on_play(url, name) starts playback; it returns an error text or None."""
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, **kwargs)
        self.history = history
        self.on_play = on_play
        self._build()
        self.refresh()

    def _build(self):
        card = Card(self)
        card.pack(fill=tk.X)
        inner = card.inner

        SectionTitle(inner, _("Open network stream")).pack(fill=tk.X)

        row = tk.Frame(inner, bg=T.BG_SURFACE)
        row.pack(fill=tk.X, pady=(T.SP_S, 0))
        Button(row, _("Play"), command=self.play_typed, variant="primary").pack(
            side=tk.RIGHT, padx=(T.SP_S, 0)
        )
        Button(row, _("Paste"), command=self.paste, variant="ghost", size=T.SIZE_SMALL).pack(
            side=tk.RIGHT, padx=(T.SP_S, 0)
        )
        self.url_var = tk.StringVar(value="")
        self.entry = tk.Entry(
            row,
            textvariable=self.url_var,
            bg=T.BG_RAISED,
            fg=T.TEXT,
            insertbackground=T.ACCENT,
            relief="flat",
            font=T.font(T.SIZE_BODY),
        )
        self.entry.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.entry.bind("<Return>", lambda e: self.play_typed())
        self.entry.bind("<KeyRelease>", lambda e: self.show_status(""))

        self.status = tk.Label(
            inner,
            text="",
            bg=T.BG_SURFACE,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_SMALL),
            anchor="w",
            justify=tk.LEFT,
        )
        self.status.pack(fill=tk.X, pady=(T.SP_S, 0))
        # Wrap long messages and examples to the card instead of cutting them.
        self.status.bind("<Configure>", lambda e: self.status.config(wraplength=max(50, e.width)))

        lists = Card(self)
        lists.pack(fill=tk.BOTH, expand=True, pady=(T.SP_S, 0))
        self.scroll = ScrollableFrame(lists.inner, bg=T.BG_SURFACE)
        self.scroll.pack(fill=tk.BOTH, expand=True)

    # -- content -------------------------------------------------------------

    def refresh(self):
        body = self.scroll.inner
        for widget in body.winfo_children():
            widget.destroy()

        saved = streams.saved_streams()
        recent = self.history.recent()

        if saved:
            SectionTitle(body, _("Saved")).pack(fill=tk.X, pady=(0, T.SP_XS))
            for name, url in saved:
                self._row(body, name, url, removable=False)

        if recent:
            header = tk.Frame(body, bg=T.BG_SURFACE)
            header.pack(fill=tk.X, pady=((T.SP_M if saved else 0), T.SP_XS))
            SectionTitle(header, _("Recent")).pack(side=tk.LEFT)
            Button(
                header,
                _("Clear list"),
                command=self.clear_recent,
                variant="ghost",
                size=T.SIZE_TINY,
                pady=T.SP_XS,
            ).pack(side=tk.RIGHT)
            for item in recent:
                self._row(body, item["name"], item["url"], removable=True)

        if not saved and not recent:
            tk.Label(
                body,
                text=_(
                    "Type the address that VLC, ffmpeg or OBS streams to on the other "
                    "computer, for example:"
                )
                + "\n"
                + "\n".join(EXAMPLES)
                + "\n\n"
                + _("Addresses you want to keep can be saved in Settings > Streams."),
                bg=T.BG_SURFACE,
                fg=T.TEXT_DIM,
                font=T.font(T.SIZE_SMALL),
                justify=tk.LEFT,
                anchor="nw",
            ).pack(fill=tk.X)

    def _row(self, parent, name, url, removable):
        row = tk.Frame(parent, bg=T.BG_RAISED)
        row.pack(fill=tk.X, pady=(0, T.SP_XS))
        if removable:
            Button(
                row,
                "×",
                command=lambda u=url: self.forget(u),
                variant="ghost",
                size=T.SIZE_SMALL,
            ).pack(side=tk.RIGHT, fill=tk.Y)
        Button(
            row,
            _("Play"),
            command=lambda u=url, n=name: self._play(u, n),
            size=T.SIZE_SMALL,
        ).pack(side=tk.RIGHT, fill=tk.Y, padx=(T.SP_S, 0))
        text = tk.Frame(row, bg=T.BG_RAISED)
        text.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=T.SP_S, pady=T.SP_XS)
        title = tk.Label(
            text,
            text=safe_text(name),
            bg=T.BG_RAISED,
            fg=T.TEXT,
            font=T.font(T.SIZE_BODY, "bold"),
            anchor="w",
        )
        title.pack(fill=tk.X)
        address = tk.Label(
            text,
            text=streams.display_url(url),
            bg=T.BG_RAISED,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_TINY),
            anchor="w",
        )
        address.pack(fill=tk.X)
        for widget in (text, title, address):
            widget.bind("<ButtonRelease-1>", lambda e, u=url, n=name: self._tap(u, n))

    # -- actions -----------------------------------------------------------------

    def _tap(self, url, name):
        if not ScrollableFrame.dragging():
            self._play(url, name)

    def play_typed(self):
        try:
            url = streams.normalize_url(self.url_var.get())
        except streams.StreamError as error:
            self.show_status(to_text(error), error=True)
            return
        self.url_var.set(url)
        self._play(url, None)

    def _play(self, url, name):
        error = self.on_play(url, name)
        if error:
            self.show_status(error, error=True)
        else:
            self.show_status(
                _("Connecting to {address}...").format(address=streams.display_url(url))
            )
            self.refresh()

    def paste(self):
        try:
            text = self.clipboard_get()
        except tk.TclError:
            self.show_status(_("The clipboard is empty"), error=True)
            return
        self.url_var.set(text.strip())
        self.entry.icursor(tk.END)
        self.entry.focus_set()

    def forget(self, url):
        self.history.forget(url)
        self.refresh()

    def clear_recent(self):
        self.history.clear()
        self.refresh()

    def show_status(self, text, error=False):
        self.status.config(text=text, fg=T.WARNING if error else T.TEXT_DIM)

    def focus_entry(self):
        self.entry.focus_set()
