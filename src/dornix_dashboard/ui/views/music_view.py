# -*- coding: utf-8 -*-
"""Music: a wall of album covers, an album page with its tracks, and the
player on the right.

Every folder with tracks in it is an album (CD1/CD2 folders are merged
into theirs, see core.albums). A tap on a cover starts the album and opens
its page, where any track can be picked; "All tracks" and "Favourites"
open the same kind of page for everything or for the starred tracks.

What plays (the queue) is kept apart from what is on screen: one album
can be browsed while another one plays, and next/previous, repeat and
shuffle always work on the album that is playing.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import os
import random
import time
try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk
try:
    import tkMessageBox as messagebox
except ImportError:
    from tkinter import messagebox

from dornix_dashboard import config
from dornix_dashboard.core import state
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.album_art import AlbumCoverCache
from dornix_dashboard.core.i18n import N_, _, ngettext
from dornix_dashboard.core.music import (PLAYLIST_ALL, PLAYLIST_FAVOURITES,
                                         PLAYLIST_UNSORTED, VIRTUAL_PLAYLISTS)
from dornix_dashboard.core.thumbnails import HAS_IMAGING
from dornix_dashboard.core.utils import format_duration, get_logger
from dornix_dashboard.ui.components import (Button, ProgressBar, SectionTitle, Tooltip,
                                            bind_tap, fit_text, safe_text)
from dornix_dashboard.ui.widgets.album_grid import AlbumGrid, initials, placeholder_colour

STATE_FILE = "music.json"
SAVE_EVERY_SEC = 15
REPEAT_MODES = ("off", "all", "one")
REPEAT_CAPTIONS = {"off": N_("Repeat off"), "all": N_("Repeat all"), "one": N_("Repeat one")}
SORT_MODES = ("name", "recent")
SORT_CAPTIONS = {"name": N_("A-Z"), "recent": N_("Newest")}
MODE_GRID = "grid"
MODE_ALBUM = "album"
VIRTUAL_GLYPHS = {PLAYLIST_ALL: "music", PLAYLIST_FAVOURITES: "star", PLAYLIST_UNSORTED: "music"}
VIRTUAL_COLOURS = {PLAYLIST_ALL: "#2E4A62", PLAYLIST_FAVOURITES: "#5C4A1E",
                   PLAYLIST_UNSORTED: "#3A3F47"}

log = get_logger("MusicView")


class MusicView(tk.Frame):
    def __init__(
        self, parent, music_manager, audio_engine, on_now_playing=None, sleep_timer=None, **kwargs
    ):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, **kwargs)
        self.manager = music_manager
        self.engine = audio_engine
        self.on_now_playing = on_now_playing
        self.sleep_timer = sleep_timer

        # On screen: the open album or list, filtered by the search.
        self.mode = MODE_GRID
        self.page_key = PLAYLIST_ALL
        self.page_rows = []
        self.items = []
        # Playing: the album or list the current track came from.
        self.queue = []
        self.queue_key = None
        self.current_index = -1
        # The playing track by path: positions shift whenever the list is
        # filtered or a file is deleted, a path does not.
        self.current_relpath = None

        saved = state.load(STATE_FILE, {}) or {}
        self.saved = saved if isinstance(saved, dict) else {}
        self.shuffle = bool(self.saved.get("shuffle", False))
        repeat = self.saved.get("repeat") or getattr(config, "MUSIC_REPEAT", "all")
        self.repeat = repeat if repeat in REPEAT_MODES else "all"
        sort = self.saved.get("sort") or getattr(config, "MUSIC_ALBUM_SORT", "name")
        self.sort = sort if sort in SORT_MODES else "name"
        self.search = ""
        # Where the last session stopped: offered by the play button until
        # something else is played.
        self.resume = None
        self._last_save = 0.0
        self._panel_source = None

        self.covers = None
        if HAS_IMAGING and getattr(config, "MUSIC_SHOW_COVERS", True):
            try:
                self.covers = AlbumCoverCache(background=T.BG_DEEP)
            except Exception:
                log.exception("Album covers are not available")

        self._build()
        self.refresh()
        self._tick_progress()
        self.engine.add_listener(self._on_engine_change)

    # -- engine ------------------------------------------------------------------

    def _owns_engine(self):
        return (
            self.engine.is_active()
            and self.engine.source == self.engine.SOURCE_MUSIC
            and getattr(self.engine, "owner", "music") == "music"
        )

    def _on_engine_change(self, _source, _owner, _title):
        """Radio, an announcement or a stop elsewhere took the engine."""
        if self._owns_engine():
            self.btn_play.set_text(T.icon("play") if self.engine.is_paused() else T.icon("pause"))
            return
        self.btn_play.set_text(T.icon("play"))
        if self.current_relpath is not None and self.resume is None:
            self._clear_now_playing()

    # -- building -------------------------------------------------------------------

    def _build(self):
        header = tk.Frame(self, bg=T.BG_DEEP)
        header.pack(side=tk.TOP, fill=tk.X, padx=T.SP_M, pady=(T.SP_M, T.SP_S))

        tk.Label(
            header, text=_("MUSIC"), bg=T.BG_DEEP, fg=T.TEXT, font=T.font(T.SIZE_H1, "bold")
        ).pack(side=tk.LEFT)

        search_box = tk.Frame(header, bg=T.BG_RAISED)
        search_box.pack(side=tk.LEFT, padx=(T.SP_L, 0))
        tk.Label(
            search_box,
            text=_("Search"),
            bg=T.BG_RAISED,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_TINY, "bold"),
        ).pack(side=tk.LEFT, padx=(T.SP_S, 0))
        self.search_entry = tk.Entry(
            search_box,
            bg=T.BG_RAISED,
            fg=T.TEXT,
            insertbackground=T.ACCENT,
            bd=0,
            highlightthickness=0,
            font=T.font(T.SIZE_SMALL),
            width=14,
        )
        self.search_entry.pack(side=tk.LEFT, padx=T.SP_S, pady=T.SP_S)
        self.search_entry.bind("<KeyRelease>", self._on_search)

        Button(
            header, _("Reload"), command=self.reload_library, variant="ghost", size=T.SIZE_SMALL
        ).pack(side=tk.RIGHT)
        self.btn_sort = Button(
            header, "", command=self._cycle_sort, variant="ghost", size=T.SIZE_SMALL
        )
        self.btn_sort.pack(side=tk.RIGHT, padx=(T.SP_S, 0))
        self.btn_favourites = Button(
            header,
            _("Favourites"),
            icon=T.icon("star"),
            command=lambda: self.open_list(PLAYLIST_FAVOURITES),
            size=T.SIZE_SMALL,
        )
        self.btn_favourites.set_fg(T.GOLD)
        self.btn_favourites.pack(side=tk.RIGHT, padx=(T.SP_S, 0))
        self.btn_all = Button(
            header, _("All tracks"), command=lambda: self.open_list(PLAYLIST_ALL),
            size=T.SIZE_SMALL,
        )
        self.btn_all.pack(side=tk.RIGHT, padx=(T.SP_S, 0))
        self._paint_sort()

        body = tk.Frame(self, bg=T.BG_DEEP)
        body.pack(fill=tk.BOTH, expand=True, padx=T.SP_M, pady=(0, T.SP_M))

        panel_w = max(260, int(300 * T.SCALE))
        panel = tk.Frame(body, bg=T.BG_SURFACE, width=panel_w)
        panel.pack(side=tk.RIGHT, fill=tk.Y, padx=(T.SP_M, 0))
        panel.pack_propagate(False)
        self.panel_w = panel_w

        self.stage = tk.Frame(body, bg=T.BG_DEEP)
        self.stage.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.grid = AlbumGrid(
            self.stage, self.covers, on_activate=self._on_album_tap,
            cover_source=self._cover_source,
        )
        header_h = int(T.SIZE_H1 * 2.2) + T.SP_M + T.SP_S
        self.grid.estimate_size(
            T.CONTENT_W - panel_w - T.SP_M * 3,
            T.CONTENT_H - header_h - T.SP_M - int(T.SIZE_H2 * 2.4),
        )
        self.album_page = tk.Frame(self.stage, bg=T.BG_DEEP)
        self._build_album_page(self.album_page)
        self.grid.pack(fill=tk.BOTH, expand=True)

        self._build_panel(panel)

    def _build_album_page(self, page):
        top = tk.Frame(page, bg=T.BG_SURFACE)
        top.pack(side=tk.TOP, fill=tk.X)

        self.page_cover_size = max(72, int(112 * T.SCALE))
        holder = tk.Frame(top, bg=T.BG_SURFACE, width=self.page_cover_size,
                          height=self.page_cover_size)
        holder.pack(side=tk.LEFT, padx=T.SP_M, pady=T.SP_M)
        holder.pack_propagate(False)
        self.page_cover = tk.Label(holder, bd=0, bg=T.BG_RAISED, fg="#E8EAED",
                                   font=T.font(T.SIZE_H1, "bold"))
        self.page_cover.pack(fill=tk.BOTH, expand=True)

        info = tk.Frame(top, bg=T.BG_SURFACE)
        info.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, pady=T.SP_M, padx=(0, T.SP_M))

        self.btn_back = Button(
            info, _("Albums"), icon=T.icon("left"), command=self.show_albums,
            variant="ghost", size=T.SIZE_SMALL, padx=T.SP_S, pady=T.SP_XS,
        )
        self.btn_back.pack(side=tk.TOP, anchor="w")
        self.page_title_font = T.font(T.SIZE_H2, "bold")
        self.page_title = tk.Label(
            info, text="", bg=T.BG_SURFACE, fg=T.TEXT, font=self.page_title_font, anchor="w"
        )
        self.page_title.pack(side=tk.TOP, fill=tk.X, pady=(T.SP_XS, 0))
        self.page_title_tip = Tooltip(self.page_title, "")
        self.page_sub = tk.Label(
            info, text="", bg=T.BG_SURFACE, fg=T.TEXT_MUTED, font=T.font(T.SIZE_SMALL), anchor="w"
        )
        self.page_sub.pack(side=tk.TOP, fill=tk.X)

        actions = tk.Frame(info, bg=T.BG_SURFACE)
        actions.pack(side=tk.TOP, anchor="w", pady=(T.SP_S, 0))
        self.btn_play_page = Button(
            actions, _("Listen"), icon=T.icon("play"), command=self.play_page,
            variant="primary", size=T.SIZE_SMALL,
        )
        self.btn_play_page.pack(side=tk.LEFT)
        Button(
            actions, _("Shuffle"), icon=T.icon("shuffle"),
            command=lambda: self.play_page(shuffle=True), size=T.SIZE_SMALL,
        ).pack(side=tk.LEFT, padx=(T.SP_S, 0))

        list_holder = tk.Frame(page, bg=T.BG_SURFACE)
        list_holder.pack(side=tk.TOP, fill=tk.BOTH, expand=True, pady=(T.SP_S, 0))
        self.listbox = tk.Listbox(
            list_holder,
            bg=T.BG_SURFACE,
            fg=T.TEXT_MUTED,
            selectbackground=T.ACCENT_DIM,
            selectforeground=T.TEXT,
            bd=0,
            highlightthickness=0,
            activestyle="none",
            # Larger than body text: each row is a finger's target.
            font=T.font(T.SIZE_H2),
            exportselection=False,
        )
        self.listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=T.SP_S, pady=T.SP_S)
        # One tap plays: this is a touch screen, and the list is the place
        # to pick a song. Favourite and Delete act on the tapped row.
        self.listbox.bind("<ButtonRelease-1>", lambda e: self._play_selected())
        self.listbox.bind("<Return>", lambda e: self._play_selected())
        self.listbox.bind("<BackSpace>", lambda e: self.show_albums())
        self.listbox.bind("<Escape>", lambda e: self.show_albums())

        scrollbar = tk.Scrollbar(
            list_holder,
            command=self.listbox.yview,
            bg=T.BG_RAISED,
            troughcolor=T.BG_SURFACE,
            bd=0,
            highlightthickness=0,
        )
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.listbox.config(yscrollcommand=scrollbar.set)

    def _build_panel(self, panel):
        inner = tk.Frame(panel, bg=T.BG_SURFACE)
        inner.pack(fill=tk.BOTH, expand=True, padx=T.SP_M, pady=T.SP_M)

        # The cover of what is playing, as large as the panel allows while
        # leaving the controls on a 600 px tall screen.
        self._cover_size = max(80, min(self.panel_w - 2 * T.SP_M, int(T.CONTENT_H * 0.27)))
        self.cover_holder = tk.Frame(inner, bg=T.BG_SURFACE, width=self._cover_size,
                                     height=self._cover_size)
        self.cover_holder.pack_propagate(False)
        self.cover = tk.Label(self.cover_holder, bd=0, bg=T.BG_RAISED, fg="#E8EAED",
                              font=T.font(T.SIZE_DISPLAY, "bold"))
        self.cover.pack(fill=tk.BOTH, expand=True)

        self._now_title = SectionTitle(inner, _("Now playing"))
        self._now_title.pack(anchor="w")
        self.now_font = T.font(T.SIZE_H2, "bold")
        self.now_label = tk.Label(
            inner,
            text="—",
            bg=T.BG_SURFACE,
            fg=T.TEXT,
            font=self.now_font,
            anchor="w",
            justify="left",
            wraplength=self.panel_w - 2 * T.SP_M,
        )
        self.now_label.pack(anchor="w", fill=tk.X, pady=(T.SP_XS, 0))
        self.album_label = tk.Label(
            inner, text="", bg=T.BG_SURFACE, fg=T.ACCENT, font=T.font(T.SIZE_SMALL), anchor="w"
        )
        self.album_label.pack(anchor="w", fill=tk.X, pady=(0, T.SP_S))
        # The playing album is one tap away from the panel.
        bind_tap([self.cover_holder, self.cover], self.open_playing_album)
        bind_tap(self.album_label, self.open_playing_album)

        self.progress = ProgressBar(inner, height=max(4, int(5 * T.SCALE)))
        self.progress.pack(fill=tk.X)

        times = tk.Frame(inner, bg=T.BG_SURFACE)
        times.pack(fill=tk.X, pady=(T.SP_XS, T.SP_S))
        self.elapsed_label = tk.Label(
            times,
            text="0:00",
            bg=T.BG_SURFACE,
            fg=T.TEXT_MUTED,
            font=T.font(T.SIZE_TINY, "bold", T.FAMILY_MONO),
        )
        self.elapsed_label.pack(side=tk.LEFT)
        self.total_label = tk.Label(
            times,
            text="0:00",
            bg=T.BG_SURFACE,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_TINY, "bold", T.FAMILY_MONO),
        )
        self.total_label.pack(side=tk.RIGHT)

        transport = tk.Frame(inner, bg=T.BG_SURFACE)
        transport.pack(fill=tk.X)
        for column in range(4):
            transport.grid_columnconfigure(column, weight=1, uniform="tr")

        Button(transport, T.icon("prev"), command=self.previous_track, size=T.SIZE_BODY).grid(
            row=0, column=0, sticky="ew", padx=1
        )
        self.btn_play = Button(
            transport, T.icon("play"), command=self.toggle_play, variant="primary", size=T.SIZE_BODY
        )
        self.btn_play.grid(row=0, column=1, sticky="ew", padx=1)
        Button(transport, T.icon("stop"), command=self.stop, size=T.SIZE_BODY).grid(
            row=0, column=2, sticky="ew", padx=1
        )
        Button(transport, T.icon("next"), command=self.next_track, size=T.SIZE_BODY).grid(
            row=0, column=3, sticky="ew", padx=1
        )

        seek = tk.Frame(inner, bg=T.BG_SURFACE)
        seek.pack(fill=tk.X, pady=(T.SP_XS, 0))
        step = config.MUSIC_SEEK_STEP_SEC
        for caption, delta in (("-%ds" % step, -step), ("+%ds" % step, step)):
            Button(
                seek,
                caption,
                variant="ghost",
                size=T.SIZE_SMALL,
                pady=T.SP_XS,
                command=lambda delta=delta: self.engine.seek_relative(delta),
            ).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=1)

        modes = tk.Frame(inner, bg=T.BG_SURFACE)
        modes.pack(fill=tk.X)
        modes.grid_columnconfigure(0, weight=1, uniform="mode")
        modes.grid_columnconfigure(1, weight=1, uniform="mode")
        self.btn_shuffle = Button(
            modes, "", command=self._toggle_shuffle, variant="ghost", size=T.SIZE_SMALL,
            pady=T.SP_XS,
        )
        self.btn_shuffle.grid(row=0, column=0, sticky="ew", padx=(0, 1))
        self.btn_repeat = Button(
            modes, "", command=self._cycle_repeat, variant="ghost", size=T.SIZE_SMALL,
            pady=T.SP_XS,
        )
        self.btn_repeat.grid(row=0, column=1, sticky="ew", padx=(1, 0))
        self._paint_modes()

        if self.sleep_timer is not None:
            from dornix_dashboard.ui.widgets.sleep_button import SleepButton

            SleepButton(inner, self.sleep_timer).pack(fill=tk.X, pady=(T.SP_XS, 0))

        actions = tk.Frame(inner, bg=T.BG_SURFACE)
        actions.pack(fill=tk.X, side=tk.BOTTOM)
        self.btn_fav = Button(
            actions,
            _("Favourite"),
            icon=T.icon("star"),
            command=self._toggle_favorite,
            size=T.SIZE_SMALL,
            pady=T.SP_XS,
        )
        self.btn_fav.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 2))
        Button(
            actions, _("Delete"), command=self._delete_selected, variant="danger",
            size=T.SIZE_SMALL, pady=T.SP_XS,
        ).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(2, 0))

    # -- covers -------------------------------------------------------------------

    def _cover_source(self, album):
        """What to take an album's cover from: its picture, else the tags of
        its first track. None for the virtual lists."""
        if album is None or album.get("virtual") or self.covers is None:
            return None
        if album.get("cover"):
            return album["cover"]
        track = album.get("art_track")
        if track and album.get("weak_cover"):
            self.covers.set_fallback(track, album["weak_cover"])
        return track

    def _paint_placeholder(self, label, key, title, glyph=None, colour=None):
        label.image = None
        label.config(
            image="",
            text=T.icon(glyph) if glyph else initials(title),
            bg=colour or placeholder_colour(key),
        )

    def _show_cover_on(self, label, source, size, key, title, glyph=None, colour=None):
        """A cover on `label`, or the coloured placeholder until it is
        ready (or when there is none)."""
        photo = None
        if source and self.covers is not None:
            photo = self.covers.get(
                source, size, size,
                on_ready=lambda: self._cover_arrived(label, source, size),
            )
        label._cover_source = source
        if photo is not None:
            label.image = photo
            label.config(image=photo, text="", bg=T.BG_SURFACE)
        else:
            self._paint_placeholder(label, key, title, glyph, colour)

    def _cover_arrived(self, label, source, size):
        if getattr(label, "_cover_source", None) != source:
            return  # something else is shown there by now
        photo = self.covers.get(source, size, size)
        if photo is not None:
            label.image = photo
            label.config(image=photo, text="", bg=T.BG_SURFACE)

    def _show_panel_cover(self, track):
        if track is None:
            self.cover_holder.pack_forget()
            self._panel_source = None
            return
        album = self.manager.album_of(track.get("relpath"))
        if album is not None:
            source = self._cover_source(album)
            key, title = album["key"], album["title"]
        else:
            source = track.get("path") if self.covers is not None else None
            key, title = track.get("relpath"), track.get("title") or track.get("name")
        if not self.cover_holder.winfo_ismapped():
            self.cover_holder.pack(before=self._now_title, pady=(0, T.SP_S))
        if source == self._panel_source and source is not None:
            return
        self._panel_source = source
        glyph = None if album is not None else "music"
        self._show_cover_on(self.cover, source, self._cover_size, key, title, glyph)

    # -- refreshing -------------------------------------------------------------

    def refresh(self):
        try:
            if not self.manager.scanned:
                # First visit: list the folder in the background, so a
                # slow network share does not freeze the screen.
                self._start_scan()
                return
            if self.mode == MODE_ALBUM:
                self._render_page()
            else:
                self._render_grid()
        except Exception:
            log.exception("Could not refresh the music screen")

    def _grid_items(self):
        albums = self.manager.get_albums(self.sort, self.search or None)
        items = list(albums)
        loose = self.manager.loose_count()
        if loose and not self.search:
            items.append({
                "key": PLAYLIST_UNSORTED,
                "title": _("Unsorted"),
                "virtual": True,
                "count": loose,
                "glyph": T.icon("music"),
                "colour": VIRTUAL_COLOURS[PLAYLIST_UNSORTED],
            })
        return items

    def _render_grid(self, reset_page=False):
        if self.search:
            empty = _("Nothing matches")
        elif not os.path.isdir(self.manager.path):
            empty = _("Music folder not found: {path}").format(path=self.manager.path)
        else:
            empty = _("No music here")
        self.grid.set_items(
            self._grid_items(), empty_text=empty, reset_page=reset_page,
            playing_key=self._playing_album_key(),
        )
        self._paint_header_counts()

    def _paint_header_counts(self):
        count = self.manager.favourite_count()
        self.btn_favourites.set_text(
            "%s (%d)" % (_("Favourites"), count) if count else _("Favourites"), T.icon("star")
        )

    def _playing_album_key(self):
        if self.current_relpath is None:
            return None
        if self.queue_key == PLAYLIST_UNSORTED:
            return PLAYLIST_UNSORTED
        album = self.manager.album_of(self.current_relpath)
        return album["key"] if album else (
            PLAYLIST_UNSORTED if self.queue_key == PLAYLIST_UNSORTED else None)

    def _render_page(self):
        key = self.page_key
        if not self.manager.has_list(key):
            self.show_albums()
            return
        self.page_rows = self.manager.tracks_for(key)
        if self.search:
            self.items = [
                row for row in self.page_rows
                if self.search in safe_text(row.get("display", "")).lower()
                or self.search in safe_text(row.get("name", "")).lower()
            ]
        else:
            self.items = list(self.page_rows)

        album = self.manager.get_album(key) if key not in VIRTUAL_PLAYLISTS else None
        if album is not None:
            title = album["title"]
            parts = [album["artist"], album["year"]]
            self._show_cover_on(self.page_cover, self._cover_source(album),
                                self.page_cover_size, key, title)
        else:
            title = {PLAYLIST_ALL: _("All tracks"), PLAYLIST_FAVOURITES: _("Favourites"),
                     PLAYLIST_UNSORTED: _("Unsorted")}.get(key) or self.manager.list_label(key)
            parts = []
            self._show_cover_on(self.page_cover, None, self.page_cover_size, key, title,
                                glyph=VIRTUAL_GLYPHS.get(key, "music"),
                                colour=VIRTUAL_COLOURS.get(key))
        count = len(self.page_rows)
        parts.append(ngettext("{count} track", "{count} tracks", count).format(count=count))
        text, cut = fit_text(title, self.page_title_font,
                             max(120, T.CONTENT_W - self.panel_w - self.page_cover_size - 6 * T.SP_M))
        self.page_title.config(text=text)
        self.page_title_tip.text = safe_text(title) if cut else ""
        self.page_sub.config(text=" · ".join(safe_text(p) for p in parts if p))
        self.btn_play_page.set_enabled(bool(self.page_rows))

        self.listbox.delete(0, tk.END)
        if not self.items:
            if self.search:
                message = _("Nothing matches")
            elif key == PLAYLIST_FAVOURITES:
                message = _("No favourites yet - star a track to add it")
            else:
                message = _("No music here")
            self.listbox.insert(tk.END, "  " + message)
            self.listbox.itemconfig(tk.END, fg=T.TEXT_DIM)
            return
        self._fill_rows()

    def _row_text(self, number, row):
        playing = row.get("relpath") == self.current_relpath
        mark = T.icon("play") if playing else "%2d" % number
        star = " {}".format(T.icon("star")) if row.get("is_fav") else ""
        return "  {}   {}{}".format(mark, safe_text(row.get("display")), star)

    def _fill_rows(self):
        numbers = dict((row.get("relpath"), index + 1) for index, row in enumerate(self.page_rows))
        for row in self.items:
            self.listbox.insert(tk.END, self._row_text(numbers.get(row.get("relpath"), 0), row))
            if row.get("relpath") == self.current_relpath:
                colour = T.ACCENT
            elif row.get("is_fav"):
                colour = T.GOLD
            else:
                colour = T.TEXT_MUTED
            self.listbox.itemconfig(tk.END, fg=colour)
        index = self._index_in(self.items, self.current_relpath)
        if index >= 0:
            self.listbox.selection_clear(0, tk.END)
            self.listbox.selection_set(index)
            self.listbox.see(index)

    def _on_search(self, _event=None):
        value = self.search_entry.get().strip().lower()
        if value != self.search:
            self.search = value
            if self.mode == MODE_GRID:
                self._render_grid(reset_page=True)
            else:
                self._render_page()

    def _clear_search(self):
        self.search = ""
        self.search_entry.delete(0, tk.END)

    # -- navigation ------------------------------------------------------------

    def show_albums(self):
        if self.mode != MODE_GRID:
            self.album_page.pack_forget()
            self.grid.pack(fill=tk.BOTH, expand=True)
            self.mode = MODE_GRID
            self._clear_search()
        self._render_grid()

    def open_list(self, key):
        """Show an album or a virtual list without starting it."""
        self.page_key = key
        if self.mode != MODE_ALBUM:
            self.grid.pack_forget()
            self.album_page.pack(fill=tk.BOTH, expand=True)
            self.mode = MODE_ALBUM
        self._clear_search()
        self._render_page()
        self.listbox.yview(0)
        index = self._index_in(self.items, self.current_relpath)
        if index >= 0:
            self.listbox.see(index)

    def open_playing_album(self):
        if self.current_relpath is None:
            return
        key = self._playing_album_key() or self.queue_key
        if self.queue_key in VIRTUAL_PLAYLISTS:
            key = self.queue_key
        if key:
            self.open_list(key)

    def _on_album_tap(self, album):
        key = album["key"]
        tap = getattr(config, "MUSIC_ALBUM_TAP", "play")
        already = self.queue_key == key and self._owns_engine()
        self.open_list(key)
        if tap == "play" and not already:
            self.play_page()

    def reload_library(self):
        """Rescan the folder, picking up newly added files and albums."""
        self._start_scan()

    def _start_scan(self):
        if not self.manager.rescan_async(on_done=self._scan_done):
            return  # already scanning
        self.grid.set_items([], empty_text=_("Reading the music folder..."))
        if self.mode == MODE_ALBUM:
            self.listbox.delete(0, tk.END)
            self.listbox.insert(tk.END, "  " + _("Reading the music folder..."))
            self.listbox.itemconfig(tk.END, fg=T.TEXT_DIM)

    def _scan_done(self):
        if self.covers is not None:
            self.covers.clear_memory()
        self._panel_source = None
        if self.resume is None and self.current_relpath is None and getattr(
                config, "MUSIC_RESUME", True):
            self._offer_resume()
        self.refresh()

    # -- continuing where the last session stopped --------------------------

    def _offer_resume(self):
        relpath = self.saved.get("relpath")
        if not relpath:
            return
        key = self.saved.get("playlist") or PLAYLIST_ALL
        if not self.manager.has_list(key):
            key = PLAYLIST_ALL
        queue = self.manager.tracks_for(key)
        row = next((r for r in queue if r.get("relpath") == relpath), None)
        if row is None:
            return
        self.queue, self.queue_key = queue, key
        self.resume = {"relpath": relpath, "position": float(self.saved.get("position") or 0)}
        self.current_relpath = relpath
        position = format_duration(self.resume["position"])
        self._show_now_playing(row)
        self.now_label.config(
            text=_("{track}\n(press play to continue from {time})").format(
                track=safe_text(row.get("title") or row.get("name")), time=position
            )
        )

    def _save_state(self, position=None):
        data = {
            "playlist": self.queue_key,
            "relpath": self.current_relpath,
            "position": round(position or 0, 1),
            "shuffle": self.shuffle,
            "repeat": self.repeat,
            "sort": self.sort,
        }
        self.saved = data
        self._last_save = time.time()
        state.save(STATE_FILE, data)

    # -- now playing --------------------------------------------------------------

    def _show_now_playing(self, row):
        title = safe_text(row.get("title") or row.get("name"))
        text, _cut = fit_text(title, self.now_font, (self.panel_w - 2 * T.SP_M) * 2 - T.SP_L)
        self.now_label.config(text=text)
        album = self.manager.album_of(row.get("relpath"))
        if album is not None:
            line = album["title"]
            if album["artist"]:
                line = "{} · {}".format(album["artist"], album["title"])
        else:
            line = _("Unsorted")
        line, _cut = fit_text(line, T.font(T.SIZE_SMALL), self.panel_w - 2 * T.SP_M)
        self.album_label.config(text=line)
        self._show_panel_cover(row)

    def _clear_now_playing(self):
        self.current_relpath = None
        self.now_label.config(text="—")
        self.album_label.config(text="")
        self.progress.set_fraction(0)
        self.elapsed_label.config(text="0:00")
        self.total_label.config(text="0:00")
        self._show_panel_cover(None)
        self.grid.set_playing(None)
        if self.mode == MODE_ALBUM:
            self._render_page()

    # -- modes ----------------------------------------------------------------

    def _toggle_shuffle(self):
        self.shuffle = not self.shuffle
        self._paint_modes()
        self._save_state(self.engine.get_position()[0] if self._owns_engine() else 0)

    def _cycle_repeat(self):
        index = REPEAT_MODES.index(self.repeat)
        self.repeat = REPEAT_MODES[(index + 1) % len(REPEAT_MODES)]
        self._paint_modes()
        self._save_state(self.engine.get_position()[0] if self._owns_engine() else 0)

    def _cycle_sort(self):
        index = SORT_MODES.index(self.sort)
        self.sort = SORT_MODES[(index + 1) % len(SORT_MODES)]
        self._paint_sort()
        self._save_state(self.engine.get_position()[0] if self._owns_engine() else 0)
        if self.mode == MODE_GRID and self.manager.scanned:
            self._render_grid(reset_page=True)

    def _paint_sort(self):
        self.btn_sort.set_text(_(SORT_CAPTIONS[self.sort]))

    def _paint_modes(self):
        self.btn_shuffle.set_text(_("Shuffle on") if self.shuffle else _("Shuffle off"))
        self.btn_shuffle.set_fg(T.SUCCESS if self.shuffle else T.TEXT_MUTED)
        self.btn_repeat.set_text(_(REPEAT_CAPTIONS[self.repeat]))
        self.btn_repeat.set_fg(T.TEXT_MUTED if self.repeat == "off" else T.SUCCESS)

    # -- playing ------------------------------------------------------------------

    @staticmethod
    def _index_in(rows, relpath):
        if relpath is None:
            return -1
        for index, row in enumerate(rows):
            if row.get("relpath") == relpath:
                return index
        return -1

    def _index_of(self, relpath):
        """Position of a track in the list on screen (-1 if not there)."""
        return self._index_in(self.items, relpath)

    def _selected_item(self):
        if self.mode != MODE_ALBUM:
            return None
        selection = self.listbox.curselection()
        if not selection:
            return None
        index = int(selection[0])
        if 0 <= index < len(self.items):
            return self.items[index]
        return None

    def _play_selected(self):
        item = self._selected_item()
        if item is None:
            return
        if item.get("relpath") == self.current_relpath and self._owns_engine():
            return  # a second tap on the playing song does not restart it
        self.play_index(int(self.listbox.curselection()[0]))

    def _ensure_page_rows(self):
        if not self.page_rows and self.manager.scanned:
            self.page_rows = self.manager.tracks_for(self.page_key)
            self.items = list(self.page_rows)

    def play_index(self, index, start_time=0):
        """Play row `index` of the list on screen; its whole list becomes
        what plays next."""
        self._ensure_page_rows()
        if not self.items:
            return
        row = self.items[index % len(self.items)]
        self._play_row(row, self.page_rows, self.page_key, start_time)

    def play_page(self, shuffle=False):
        """Play the open album or list from the top (or a random track)."""
        self._ensure_page_rows()
        if not self.page_rows:
            return
        if shuffle and not self.shuffle:
            self.shuffle = True
            self._paint_modes()
        row = random.choice(self.page_rows) if shuffle else self.page_rows[0]
        self._play_row(row, self.page_rows, self.page_key)

    def _play_row(self, row, queue, queue_key, start_time=0):
        # Runs on the Tk thread (the engine marshals it).
        title = safe_text(row.get("title") or row.get("name"))
        album = self.manager.album_of(row.get("relpath"))
        if album is not None and album["artist"]:
            title = "{} — {}".format(album["artist"], title)
        if not self.engine.play_music(
            row["path"],
            title=title,
            on_finished=self._track_ended,
            start_time=start_time,
        ):
            self.now_label.config(text=_("Could not play this file"))
            return

        self.resume = None
        self.queue = list(queue)
        self.queue_key = queue_key
        self.current_relpath = row.get("relpath")
        self.current_index = self._index_in(self.queue, self.current_relpath)
        self._show_now_playing(row)
        self.btn_play.set_text(T.icon("pause"))
        self.grid.set_playing(self._playing_album_key())
        if self.mode == MODE_ALBUM:
            self._refresh_rows()
        self._save_state(start_time)

    def _refresh_rows(self):
        """Repaint the rows (the playing mark moved) keeping the scroll."""
        try:
            top = self.listbox.yview()[0]
        except Exception:
            top = 0
        self.listbox.delete(0, tk.END)
        if self.items:
            self._fill_rows()
            try:
                self.listbox.yview_moveto(top)
            except Exception:
                pass
            index = self._index_in(self.items, self.current_relpath)
            if index >= 0:
                self.listbox.see(index)

    def _play_queue_at(self, index, start_time=0):
        if not self.queue:
            self.stop()
            return
        row = self.queue[index % len(self.queue)]
        self._play_row(row, self.queue, self.queue_key, start_time)

    def toggle_play(self):
        if not self._owns_engine():
            # Nothing of ours is playing (perhaps the radio is): continue
            # where the last session stopped, or start what is on screen,
            # which takes the engine over.
            if self.resume is not None:
                index = self._index_in(self.queue, self.resume["relpath"])
                if index >= 0:
                    self._play_queue_at(index, start_time=self.resume["position"])
                    return
            if self.current_relpath is not None and self.queue:
                index = self._index_in(self.queue, self.current_relpath)
                if index >= 0:
                    self._play_queue_at(index)
                    return
            selected = self._selected_item()
            if selected is not None:
                self.play_index(int(self.listbox.curselection()[0]))
            elif self.mode == MODE_ALBUM:
                self.play_page()
            else:
                self.play_index(0)
            return
        paused = self.engine.toggle_pause()
        self.btn_play.set_text(T.icon("play") if paused else T.icon("pause"))

    def stop(self):
        if self._owns_engine():
            self._save_state(self.engine.get_position()[0])
            self.engine.stop()
        self.resume = None
        self.btn_play.set_text(T.icon("play"))
        self._clear_now_playing()

    def _track_ended(self):
        """The engine finished a file: what comes next depends on repeat."""
        current = self._index_in(self.queue, self.current_relpath)
        if self.repeat == "one" and current >= 0:
            self._play_queue_at(current)
            return
        if self.repeat == "off" and not self.shuffle and current >= len(self.queue) - 1:
            self.stop()
            self._save_state(0)
            return
        self.next_track()

    def next_track(self):
        if not self.queue:
            if self.current_relpath is None and (self.items or self.page_rows):
                self.play_index(0)
            else:
                self.stop()
            return
        current = self._index_in(self.queue, self.current_relpath)
        if self.shuffle and len(self.queue) > 1:
            index = current
            for _attempt in range(10):
                index = random.randint(0, len(self.queue) - 1)
                if index != current:
                    break
        else:
            index = current + 1
        self._play_queue_at(index)

    def previous_track(self):
        if not self.queue:
            return
        # Like any player: back to the start of the song first, and only a
        # second press soon after goes to the one before.
        if self._owns_engine():
            try:
                elapsed = self.engine.get_position()[0]
            except Exception:
                elapsed = 0
            if elapsed > 5:
                self.engine.seek_relative(-elapsed)
                return
        current = self._index_in(self.queue, self.current_relpath)
        self._play_queue_at(current - 1 if current >= 0 else 0)

    # -- favourites and deleting ---------------------------------------------

    def _target(self):
        """The tapped row on an album page, else the playing track."""
        item = self._selected_item()
        if item is not None:
            return item
        if self.current_relpath is not None:
            return self.manager._resolve(self.current_relpath)
        return None

    def _toggle_favorite(self):
        item = self._target()
        if item is None:
            return
        try:
            # By path: the row number is a position in the filtered list,
            # which is not the manager's list once a search is typed.
            position = self._index_of(item["relpath"])
            self.manager.toggle_favorite(item["relpath"])
            self._paint_header_counts()
            if self.mode == MODE_ALBUM:
                self._render_page()
                # Unstarring inside the favourites list removes the row, so
                # keep the highlight on whatever moved up into its place.
                if self.listbox.size() and position >= 0:
                    target = min(position, self.listbox.size() - 1)
                    self.listbox.selection_clear(0, tk.END)
                    self.listbox.selection_set(target)
                    self.listbox.see(target)
        except Exception:
            log.exception("Could not toggle favourite")

    def _delete_selected(self):
        item = self._target()
        if item is None:
            return
        name = safe_text(item.get("display") or item.get("relpath"))
        if messagebox.askyesno(
            _("Delete track"),
            _("Delete permanently?\n\n{name}").format(name=name),
        ):
            try:
                if item.get("relpath") == self.current_relpath:
                    self.stop()
                if self.manager.delete_file(item["relpath"]):
                    self.queue = [r for r in self.queue if r.get("relpath") != item["relpath"]]
                    self.page_rows = []
                    self.refresh()
                else:
                    messagebox.showerror(_("Delete track"), _("Could not delete this file."))
            except Exception:
                log.exception("Could not delete track")

    # -- progress -----------------------------------------------------------------

    def _tick_progress(self):
        try:
            owns = self._owns_engine()
            if owns and time.time() - self._last_save >= SAVE_EVERY_SEC:
                self._save_state(self.engine.get_position()[0])
            if owns and self.winfo_ismapped():
                elapsed, total = self.engine.get_position()
                self.elapsed_label.config(text=format_duration(elapsed))
                self.total_label.config(text=format_duration(total))
                self.progress.set_fraction(elapsed / total if total else 0)
        except Exception:
            pass
        self.after(T.TICK_PROGRESS_MS, self._tick_progress)
