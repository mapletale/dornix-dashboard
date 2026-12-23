"""Media servers screen: browse a Jellyfin or Plex library and play it.

Left, the current folder as a list (a tap on a folder, series or season
opens it; on a film or episode it shows the details). Right, the details
of the selected item with Play / Resume and Watched. Every server call runs
on a worker thread; the screen shows "Loading..." meanwhile and the error
when a server cannot be reached, so a sleeping NAS never freezes the UI.

Playback goes through the same libVLC player as local files; progress is
reported back to the server, so another device resumes where this one
stopped.
"""

from __future__ import annotations

import io
import threading
import tkinter as tk

from dornix_dashboard.core import mainthread
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _
from dornix_dashboard.core.thumbnails import _LANCZOS, HAS_PIL, Image, ImageTk
from dornix_dashboard.core.utils import format_duration, format_short_duration, get_logger
from dornix_dashboard.services.media_servers.base import ServerWorker, report_async
from dornix_dashboard.services.network import fetch_url
from dornix_dashboard.ui.components import (
    Button,
    Card,
    ScrollableFrame,
    bind_tap,
    safe_text,
    truncate,
)

log = get_logger("ServersView")

KIND_ICONS = {
    "library": "folder",
    "folder": "folder",
    "series": "video",
    "season": "folder",
    "movie": "play",
    "episode": "play",
    "video": "play",
}
CONTINUE = {"id": "__resume__", "kind": "resume", "title": ""}


class ServersView(tk.Frame):
    def __init__(self, parent, servers, player, on_before_play=None, on_now_playing=None, **kw):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, **kw)
        self.servers = servers
        self.player = player
        self.on_before_play = on_before_play
        self.on_now_playing = on_now_playing
        self.worker = ServerWorker()
        self.server = servers[0] if servers else None
        self.path = []  # the folders opened, from the library down
        self.items = []
        self.selected = None
        self._poster = None
        self._poster_for = None
        self._build()
        if self.server:
            self.open_root()

    # -- layout --------------------------------------------------------------

    def _build(self):
        header = tk.Frame(self, bg=T.BG_DEEP)
        header.pack(fill=tk.X, padx=T.SP_L, pady=(T.SP_L, T.SP_S))
        tk.Label(
            header,
            text=_("MEDIA SERVERS"),
            bg=T.BG_DEEP,
            fg=T.TEXT,
            font=T.font(T.SIZE_H1, "bold"),
        ).pack(side=tk.LEFT)
        self.server_buttons = {}
        if len(self.servers) > 1:
            for server in self.servers:
                button = Button(
                    header,
                    server.title,
                    command=lambda s=server: self.switch_server(s),
                    variant="ghost",
                    size=T.SIZE_SMALL,
                )
                button.pack(side=tk.LEFT, padx=(T.SP_S, 0))
                self.server_buttons[server.name] = button
        Button(
            header, _("Continue"), command=self.open_resume, variant="ghost", size=T.SIZE_SMALL
        ).pack(side=tk.RIGHT)
        Button(header, _("Home"), command=self.open_root, variant="ghost", size=T.SIZE_SMALL).pack(
            side=tk.RIGHT, padx=(0, T.SP_XS)
        )

        crumbs = tk.Frame(self, bg=T.BG_DEEP)
        crumbs.pack(fill=tk.X, padx=T.SP_L)
        self.btn_back = Button(
            crumbs, "‹ " + _("Back"), command=self.go_back, variant="ghost", size=T.SIZE_SMALL
        )
        self.btn_back.pack(side=tk.LEFT)
        self.where = tk.Label(
            crumbs, text="", bg=T.BG_DEEP, fg=T.TEXT_MUTED, font=T.font(T.SIZE_SMALL, "bold")
        )
        self.where.pack(side=tk.LEFT, padx=(T.SP_S, 0))

        body = tk.Frame(self, bg=T.BG_DEEP)
        body.pack(fill=tk.BOTH, expand=True, padx=T.SP_L, pady=(T.SP_S, T.SP_L))

        detail = Card(body, width=max(220, int(T.CONTENT_W * 0.36)))
        detail.pack(side=tk.RIGHT, fill=tk.Y, padx=(T.SP_M, 0))
        detail.pack_propagate(False)
        self._build_detail(detail.inner)

        list_card = Card(body)
        list_card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.list = ScrollableFrame(list_card.inner, bg=T.BG_SURFACE)
        self.list.pack(fill=tk.BOTH, expand=True)

        if not self.server:
            self._message(
                _("No media server is set up.\n\nAdd a Jellyfin or Plex address in Settings.")
            )

    def _build_detail(self, parent):
        self.poster = tk.Label(parent, bg=T.BG_SURFACE)
        self.poster.pack(anchor="w")
        self.d_title = tk.Label(
            parent,
            text="",
            bg=T.BG_SURFACE,
            fg=T.TEXT,
            font=T.font(T.SIZE_H2, "bold"),
            anchor="w",
            justify="left",
        )
        self.d_title.pack(fill=tk.X, pady=(T.SP_S, 0))
        self.d_meta = tk.Label(
            parent,
            text="",
            bg=T.BG_SURFACE,
            fg=T.TEXT_MUTED,
            font=T.font(T.SIZE_SMALL),
            anchor="w",
            justify="left",
        )
        self.d_meta.pack(fill=tk.X)
        self.d_overview = tk.Label(
            parent,
            text="",
            bg=T.BG_SURFACE,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_SMALL),
            anchor="nw",
            justify="left",
        )
        self.d_overview.pack(fill=tk.BOTH, expand=True, pady=(T.SP_S, 0))
        actions = tk.Frame(parent, bg=T.BG_SURFACE)
        actions.pack(side=tk.BOTTOM, fill=tk.X)
        self.btn_play = Button(
            actions, _("PLAY"), command=self.play_selected, variant="primary", size=T.SIZE_BODY
        )
        self.btn_play.pack(fill=tk.X)
        row = tk.Frame(actions, bg=T.BG_SURFACE)
        row.pack(fill=tk.X, pady=(T.SP_XS, 0))
        self.btn_restart = Button(
            row, _("From the start"), command=lambda: self.play_selected(True), size=T.SIZE_SMALL
        )
        self.btn_restart.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 1))
        self.btn_watched = Button(row, _("WATCHED"), command=self.toggle_watched, size=T.SIZE_SMALL)
        self.btn_watched.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(1, 0))
        for label in (self.d_title, self.d_meta, self.d_overview):
            label.bind("<Configure>", lambda e, w=label: w.config(wraplength=max(80, e.width - 4)))
        self.show_detail(None)

    # -- navigation ----------------------------------------------------------

    def refresh(self):
        """Called when the screen is shown."""

    def switch_server(self, server):
        if server is not self.server:
            self.server = server
            self.open_root()

    def open_root(self):
        if not self.server:
            return
        self.path = []
        self._load(self.server.libraries)
        for name, button in self.server_buttons.items():
            button.set_fg(T.ACCENT if name == self.server.name else T.TEXT_MUTED)

    def open_resume(self):
        if not self.server:
            return
        self.path = [dict(CONTINUE, title=_("Continue watching"))]
        self._load(self.server.resume)

    def open(self, item):
        self.path.append(item)
        self._load(self.server.children, item)

    def go_back(self):
        if not self.path:
            return
        self.path.pop()
        if not self.path:
            self.open_root()
        elif self.path[-1]["kind"] == "resume":
            self._load(self.server.resume)
        else:
            self._load(self.server.children, self.path[-1])

    def _load(self, fn, *args):
        server = self.server
        self._message(_("Loading..."))
        self._update_crumbs()
        self.worker.call(
            fn,
            args,
            on_done=lambda items, s=server: self._loaded(s, items),
            on_error=lambda exc, s=server: self._failed(s, exc),
        )

    def _update_crumbs(self):
        names = [self.server.title] if self.server else []
        names += [item["title"] for item in self.path]
        self.where.config(text=truncate(" › ".join(names), 80))
        self.btn_back.set_enabled(bool(self.path))

    def _loaded(self, server, items):
        if server is not self.server or not self.winfo_exists():
            return
        self.items = items or []
        if self.selected is not None:
            # Keep the card only while its item is in the list shown, with
            # the fresh data (position, watched) the server just sent.
            fresh = [i for i in self.items if i["id"] == self.selected["id"]]
            self.show_detail(fresh[0] if fresh else None)
        self._render()

    def _failed(self, server, exc):
        if server is not self.server or not self.winfo_exists():
            return
        self.show_detail(None)
        self._message(
            _("Could not reach {server}:\n{error}").format(server=server.title, error=exc)
        )

    # -- list ----------------------------------------------------------------

    def _clear_list(self):
        for widget in self.list.inner.winfo_children():
            widget.destroy()
        self.list.scroll_to_top()

    def _message(self, text):
        self._clear_list()
        tk.Label(
            self.list.inner,
            text=text,
            bg=T.BG_SURFACE,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_BODY),
            justify="center",
        ).pack(expand=True, pady=T.SP_XL)

    def _render(self):
        self._clear_list()
        if not self.items:
            self._message(_("Nothing here"))
            return
        for item in self.items:
            self._row(item)

    def _row(self, item):
        selected = self.selected is not None and self.selected["id"] == item["id"]
        bg = T.BG_ACTIVE if selected else T.BG_SURFACE
        row = tk.Frame(self.list.inner, bg=bg)
        row.pack(fill=tk.X, pady=1)
        icon = tk.Label(
            row,
            text=T.icon(KIND_ICONS.get(item["kind"], "folder")),
            bg=bg,
            fg=T.SUCCESS if item["watched"] else T.TEXT_DIM,
            font=T.font(T.SIZE_BODY),
            width=2,
        )
        icon.pack(side=tk.LEFT, padx=(T.SP_S, T.SP_XS), pady=T.SP_S)
        text = tk.Frame(row, bg=bg)
        text.pack(side=tk.LEFT, fill=tk.X, expand=True, pady=T.SP_XS)
        title = tk.Label(
            text,
            text=truncate(safe_text(item["title"]), 70),
            bg=bg,
            fg=T.TEXT,
            font=T.font(T.SIZE_BODY, "bold"),
            anchor="w",
        )
        title.pack(fill=tk.X)
        note = self._row_note(item)
        widgets = [row, icon, text, title]
        if note:
            line = tk.Label(
                text, text=note, bg=bg, fg=T.TEXT_MUTED, font=T.font(T.SIZE_TINY), anchor="w"
            )
            line.pack(fill=tk.X)
            widgets.append(line)
        bind_tap(widgets, lambda i=item: self._tap(i))

    @staticmethod
    def _row_note(item):
        parts = []
        if item.get("subtitle"):
            parts.append(safe_text(item["subtitle"]))
        if item.get("year"):
            parts.append(str(item["year"]))
        if item.get("duration"):
            parts.append(format_short_duration(item["duration"]))
        if item["watched"]:
            parts.append(_("watched"))
        elif item.get("position"):
            parts.append(
                _("stopped at {position}").format(position=format_duration(item["position"]))
            )
        return "   ".join(parts)

    def _tap(self, item):
        if item["playable"]:
            self.selected = item
            self.show_detail(item)
            self._render()
        else:
            self.selected = None
            self.show_detail(None)
            self.open(item)

    # -- details -------------------------------------------------------------

    def show_detail(self, item):
        self.selected = item
        self._poster_for = None  # one still loading is not for this item
        if item is None:
            self.d_title.config(text=_("Nothing selected"))
            self.d_meta.config(text="")
            self.d_overview.config(text=_("Pick a film or an episode."))
            self.poster.config(image="")
            self._poster = None
            self.btn_play.set_text(_("PLAY"))
            self.btn_watched.set_text(_("WATCHED"))
            for button in (self.btn_play, self.btn_restart, self.btn_watched):
                button.set_enabled(False)
            return
        self.d_title.config(text=safe_text(item["title"]))
        self.d_meta.config(text=self._row_note(item))
        self.d_overview.config(text=safe_text(item.get("overview") or ""))
        resume = item.get("position") or 0
        if resume and not item["watched"]:
            self.btn_play.set_text(_("RESUME  {position}").format(position=format_duration(resume)))
        else:
            self.btn_play.set_text(_("PLAY"))
        self.btn_play.set_enabled(True)
        self.btn_restart.set_enabled(bool(resume))
        self.btn_watched.set_text(_("UNWATCH") if item["watched"] else _("WATCHED"))
        self.btn_watched.set_enabled(True)
        self._load_poster(item)

    def _load_poster(self, item):
        self.poster.config(image="")
        self._poster = None
        url = item.get("image")
        if not (HAS_PIL and url):
            return
        self._poster_for = item["id"]
        # A third of the screen's height, but not so tall in portrait
        # that the description has no room left.
        height = max(60, min(int(T.CONTENT_H * 0.32), int(T.CONTENT_W * 0.25)))

        def work():
            data = fetch_url(url, timeout=10)
            if not data:
                return
            try:
                image = Image.open(io.BytesIO(data))
                # Scaled both ways: a server sends a modest poster, and on
                # a 4K screen it would otherwise be a stamp.
                width = max(1, int(round(image.width * height / float(image.height))))
                image = image.convert("RGB").resize((width, height), _LANCZOS)
                mainthread.post(self._show_poster, item["id"], image)
            except Exception as exc:
                log.info("Poster not shown: %s", exc)

        thread = threading.Thread(target=work, name="Poster")
        thread.daemon = True
        thread.start()

    def _show_poster(self, item_id, image):
        if item_id != self._poster_for or not self.winfo_exists():
            return
        self._poster = ImageTk.PhotoImage(image)
        self.poster.config(image=self._poster)

    # -- actions -------------------------------------------------------------

    def toggle_watched(self):
        item, server = self.selected, self.server
        if not item:
            return
        wanted = not item["watched"]

        def done(_result):
            item["watched"] = wanted
            if wanted:
                item["position"] = 0
            if self.selected is item:
                self.show_detail(item)
            self._render()

        self.worker.call(
            server.set_watched,
            (item, wanted),
            on_done=done,
            on_error=self._failed_action,
            keep=True,
        )

    def _failed_action(self, exc):
        self.btn_play.set_enabled(self.selected is not None)  # to try again
        self.d_meta.config(
            text=_("Could not reach {server}:\n{error}").format(
                server=self.server.title if self.server else "", error=exc
            )
        )

    def play_selected(self, from_start=False):
        item, server = self.selected, self.server
        if not item:
            return
        start = 0 if (from_start or item["watched"]) else (item.get("position") or 0)
        self.btn_play.set_enabled(False)
        self.worker.call(
            server.stream_url,
            (item,),
            on_done=lambda url: self._start(server, item, url, start),
            on_error=self._failed_action,
        )

    def _start(self, server, item, url, start):
        self.btn_play.set_enabled(True)
        if self.on_before_play:
            try:
                self.on_before_play()
            except Exception:
                log.exception("Could not stop audio before the video")

        def on_checkpoint(elapsed):
            item["position"] = elapsed
            report_async(server, item, elapsed, "playing")

        def on_finished(elapsed, natural_end, duration):
            failed = self.player.last_failed or (
                natural_end and not duration and (elapsed or 0) < 1
            )
            if failed:
                # Nothing was shown: the place on the server stays as it was.
                elapsed, natural_end = start, False
            elif natural_end:
                item["watched"], item["position"] = True, 0
            else:
                item["position"] = elapsed
            report_async(server, item, elapsed, "stopped")
            if natural_end and duration:
                # Direct play does not let the server see the end; say so.
                self.worker.call(server.set_watched, (item, True), keep=True)
            if self.on_now_playing:
                self.on_now_playing(None)
            if self.winfo_exists():
                self.show_detail(item)
                self._render()
                if failed:
                    self.d_meta.config(text=_("Could not play this file"))

        if not self.player.play(
            url, start_time=start, on_checkpoint=on_checkpoint, on_finished=on_finished
        ):
            self.d_meta.config(text=_("Could not play this file"))
            return
        report_async(server, item, start, "started")
        if self.on_now_playing:
            label = (
                item["title"]
                if not item.get("subtitle")
                else "%s %s"
                % (
                    item["subtitle"],
                    item["title"],
                )
            )
            self.on_now_playing(label)
