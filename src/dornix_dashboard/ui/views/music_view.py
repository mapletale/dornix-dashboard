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
from dornix_dashboard.core.i18n import N_, _
from dornix_dashboard.core.music import (PLAYLIST_ALL, PLAYLIST_FAVOURITES,
                                         PLAYLIST_UNSORTED, VIRTUAL_PLAYLISTS)
from dornix_dashboard.core.thumbnails import HAS_IMAGING
from dornix_dashboard.core.utils import format_duration, get_logger
from dornix_dashboard.core import fonts
from dornix_dashboard.ui.components import (Button, FlowFrame, ProgressBar, Tooltip, bind_tap,
                                            fit_text, safe_text)
from dornix_dashboard.ui.widgets.album_grid import AlbumGrid, initials, placeholder_colour
from dornix_dashboard.ui.widgets.sleep_button import SleepButton

STATE_FILE = "music.json"
SAVE_EVERY_SEC = 15
# This many files in a row that will not play end the music.
MAX_FAILURES = 5
# A song that ends this long before its end may have broken off.
BROKE_OFF_SEC = 20
REPEAT_MODES = ("off", "all", "one")
REPEAT_CAPTIONS = {"off": N_("Repeat off"), "all": N_("Repeat all"), "one": N_("Repeat one")}
SORT_MODES = ("name", "recent")
SORT_CAPTIONS = {"name": N_("A-Z"), "recent": N_("Newest")}
MODE_GRID = "grid"
MODE_ALBUM = "album"
VIRTUAL_COLOURS = {PLAYLIST_ALL: "#2E4A62", PLAYLIST_FAVOURITES: "#5C4A1E",
                   PLAYLIST_UNSORTED: "#3A3F47"}

log = get_logger("MusicView")


class CompactSleepButton(SleepButton):
    """The sleep timer as an icon, with the minutes left while it runs."""

    def __init__(self, parent, sleep_timer, **kwargs):
        kwargs.setdefault("size", T.SIZE_BODY)
        SleepButton.__init__(self, parent, sleep_timer, **kwargs)
        self.tip = Tooltip(self.label, _("Sleep timer"))

    def _show(self):
        try:
            left = self.sleep_timer.remaining()
            if left is None:
                self.set_text(T.icon("sleep"))
                self.set_fg(T.TEXT_DIM)
            else:
                self.set_text("{} {}".format(T.icon("sleep"), int(left // 60) + 1))
                self.set_fg(T.ACCENT)
        except Exception:
            pass  # destroyed while the listener ran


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
        # Where playback is, for when something else takes the engine over:
        # by the time this screen hears of it the position is gone.
        self._position = 0.0
        self._stopping = False
        # Files in a row that would not play, and where it went wrong.
        self._failures = 0
        self._broke_off = None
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
        if self.current_relpath is not None and self.resume is None and not self._stopping:
            self._taken_over()

    def _taken_over(self):
        """The radio, an alarm, an announcement or the sleep timer ended the
        music: keep the place, so the play button continues from it."""
        self._save_state(self._position)
        self._clear_now_playing()
        if getattr(config, "MUSIC_RESUME", True):
            self._offer_resume()

    # -- building -------------------------------------------------------------------

    def _build(self):
        header = tk.Frame(self, bg=T.BG_DEEP)
        header.pack(side=tk.TOP, fill=tk.X, padx=T.SP_M, pady=(T.SP_M, T.SP_S))

        # "MUSIC" on the wall of albums, the album's name on its page: the
        # page has no header of its own, so the list gets the height.
        self.title_font = T.font(T.SIZE_H1, "bold")
        self.title_label = tk.Label(
            header, text=_("MUSIC"), bg=T.BG_DEEP, fg=T.TEXT, font=self.title_font, anchor="w"
        )
        self.title_label.pack(side=tk.LEFT)
        self.title_tip = Tooltip(self.title_label, "")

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
        # Back to the wall of albums: shown next to "All tracks" on a page.
        self.btn_back = Button(
            header, _("Albums"), icon=T.icon("left"), command=self.show_albums,
            size=T.SIZE_SMALL,
        )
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
        list_holder = tk.Frame(page, bg=T.BG_SURFACE)
        list_holder.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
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
        """The player on the right: a big cover and only what is used all the
        time. Everything else is one tap away under "More"."""
        self.panel = panel
        self.player_box = tk.Frame(panel, bg=T.BG_SURFACE)
        self.more_box = tk.Frame(panel, bg=T.BG_SURFACE)
        self.tags_box = tk.Frame(panel, bg=T.BG_SURFACE)
        self.player_box.pack(fill=tk.BOTH, expand=True, padx=T.SP_M, pady=T.SP_M)
        self._build_player(self.player_box)
        self._build_more(self.more_box)
        self._build_tag_editor(self.tags_box)

    def _line(self, size, weight="normal"):
        return fonts.linespace(T.FAMILY, size, weight) or int(size * 1.7)

    def _build_player(self, box):
        width = self.panel_w - 2 * T.SP_M
        # Controls are packed from the bottom up, so on a screen with
        # bigger fonts than expected it is the cover that gives way, never
        # a button.
        bottom = tk.Frame(box, bg=T.BG_SURFACE)
        bottom.pack(side=tk.BOTTOM, fill=tk.X)
        for column in range(4):
            bottom.grid_columnconfigure(column, weight=1, uniform="bottom")
        self.btn_shuffle = Button(bottom, T.icon("shuffle"), command=self._toggle_shuffle,
                                  variant="ghost", size=T.SIZE_BODY, pady=T.SP_XS)
        self.btn_shuffle.grid(row=0, column=0, sticky="ew", padx=(0, 1))
        self.shuffle_tip = Tooltip(self.btn_shuffle.label, "")
        self.btn_repeat = Button(bottom, T.icon("repeat"), command=self._cycle_repeat,
                                 variant="ghost", size=T.SIZE_BODY, pady=T.SP_XS)
        self.btn_repeat.grid(row=0, column=1, sticky="ew", padx=1)
        self.repeat_tip = Tooltip(self.btn_repeat.label, "")
        if self.sleep_timer is not None:
            self.btn_sleep = CompactSleepButton(bottom, self.sleep_timer, pady=T.SP_XS)
            self.btn_sleep.grid(row=0, column=2, sticky="ew", padx=1)
        self.btn_more = Button(bottom, _("More"), icon="⋯", command=self.show_more,
                               size=T.SIZE_SMALL, pady=T.SP_XS, padx=T.SP_XS)
        self.btn_more.grid(row=0, column=3, sticky="ew", padx=(1, 0))
        self._paint_modes()

        transport = tk.Frame(box, bg=T.BG_SURFACE)
        transport.pack(side=tk.BOTTOM, fill=tk.X, pady=(0, T.SP_S))
        for column in range(3):
            transport.grid_columnconfigure(column, weight=1, uniform="tr")
        Button(transport, T.icon("prev"), command=self.previous_track, size=T.SIZE_H2,
               pady=T.SP_XS).grid(row=0, column=0, sticky="ew", padx=(0, 1))
        self.btn_play = Button(transport, T.icon("play"), command=self.toggle_play,
                               variant="primary", size=T.SIZE_H2, pady=T.SP_XS)
        self.btn_play.grid(row=0, column=1, sticky="ew", padx=1)
        Button(transport, T.icon("next"), command=self.next_track, size=T.SIZE_H2,
               pady=T.SP_XS).grid(row=0, column=2, sticky="ew", padx=(1, 0))

        times = tk.Frame(box, bg=T.BG_SURFACE)
        times.pack(side=tk.BOTTOM, fill=tk.X, pady=(T.SP_XS, T.SP_S))
        time_font = T.font(T.SIZE_TINY, "bold", T.FAMILY_MONO)
        self.elapsed_label = tk.Label(times, text="0:00", bg=T.BG_SURFACE, fg=T.TEXT_MUTED,
                                      font=time_font)
        self.elapsed_label.pack(side=tk.LEFT)
        self.total_label = tk.Label(times, text="0:00", bg=T.BG_SURFACE, fg=T.TEXT_DIM,
                                    font=time_font)
        self.total_label.pack(side=tk.RIGHT)
        # A thicker bar than before: it is also the way to jump in a song.
        self.progress = ProgressBar(box, height=max(8, int(10 * T.SCALE)))
        self.progress.pack(side=tk.BOTTOM, fill=tk.X)
        self.progress.canvas.bind("<Button-1>", self._seek_to_tap)

        # Tags of the playing track: shown, and a tap edits them.
        self.tag_font = T.font(T.SIZE_TINY, "bold")
        self.tags_row = tk.Frame(box, bg=T.BG_SURFACE, height=self._line(T.SIZE_TINY, "bold") + 4)
        self.tags_row.pack(side=tk.BOTTOM, fill=tk.X, pady=(0, T.SP_S))
        self.tags_row.pack_propagate(False)
        self.tags_label = tk.Label(self.tags_row, text="", bg=T.BG_SURFACE, fg=T.TEXT_MUTED,
                                   font=self.tag_font, anchor="w")
        self.tags_label.pack(fill=tk.BOTH, expand=True)
        bind_tap(self.tags_label, self.show_tag_editor)

        self.album_label = tk.Label(box, text="", bg=T.BG_SURFACE, fg=T.ACCENT,
                                    font=T.font(T.SIZE_SMALL), anchor="w")
        self.album_label.pack(side=tk.BOTTOM, fill=tk.X, pady=(0, T.SP_XS))
        bind_tap(self.album_label, self.open_playing_album)
        self.now_font = T.font(T.SIZE_H2, "bold")
        self.now_label = tk.Label(box, text="—", bg=T.BG_SURFACE, fg=T.TEXT,
                                  font=self.now_font, anchor="w")
        self.now_label.pack(side=tk.BOTTOM, fill=tk.X)
        self.now_tip = Tooltip(self.now_label, "")

        # Whatever height is left goes to the cover, up to the panel's width.
        used = (
            self._line(T.SIZE_BODY, "bold") + 2 * T.SP_XS  # bottom row
            + self._line(T.SIZE_H2, "bold") + 2 * T.SP_XS + T.SP_S  # transport
            + self._line(T.SIZE_TINY, "bold") + T.SP_XS + T.SP_S  # times
            + max(8, int(10 * T.SCALE))
            + self._line(T.SIZE_TINY, "bold") + 4 + T.SP_S  # tags
            + self._line(T.SIZE_SMALL) + T.SP_XS
            + self._line(T.SIZE_H2, "bold")
            + T.SP_M  # gap under the cover
        )
        header_h = int(T.SIZE_H1 * 2.2) + T.SP_M + T.SP_S
        inner_h = T.CONTENT_H - header_h - T.SP_M - 2 * T.SP_M
        self._cover_size = max(80, min(width, inner_h - used))
        self.cover_holder = tk.Frame(box, bg=T.BG_SURFACE, width=self._cover_size,
                                     height=self._cover_size)
        self.cover_holder.pack(side=tk.TOP, pady=(0, T.SP_M))
        self.cover_holder.pack_propagate(False)
        self.cover = tk.Label(self.cover_holder, bd=0, bg=T.BG_RAISED, fg="#E8EAED",
                              font=T.font(T.SIZE_DISPLAY, "bold"), text=T.icon("music"))
        self.cover.pack(fill=tk.BOTH, expand=True)
        # The playing album is one tap away from the panel.
        bind_tap([self.cover_holder, self.cover], self.open_playing_album)

    def _seek_to_tap(self, event):
        if not self._owns_engine():
            return
        try:
            width = max(1, self.progress.canvas.winfo_width())
            elapsed, total = self.engine.get_position()
            if total:
                self.engine.seek_relative(total * min(1.0, max(0.0, event.x / float(width)))
                                          - elapsed)
        except Exception:
            log.exception("Could not seek")

    # -- "More": everything that is not needed every minute -----------------

    def _panel_header(self, box, title):
        top = tk.Frame(box, bg=T.BG_SURFACE)
        top.pack(side=tk.TOP, fill=tk.X, pady=(0, T.SP_S))
        Button(top, _("Back"), icon=T.icon("left"), command=self.show_player,
               variant="ghost", size=T.SIZE_SMALL, padx=T.SP_S, pady=T.SP_XS).pack(side=tk.LEFT)
        tk.Label(top, text=title, bg=T.BG_SURFACE, fg=T.TEXT,
                 font=T.font(T.SIZE_BODY, "bold")).pack(side=tk.RIGHT)
        target = tk.Label(box, text="", bg=T.BG_SURFACE, fg=T.TEXT_MUTED,
                          font=T.font(T.SIZE_SMALL), anchor="w")
        target.pack(side=tk.TOP, fill=tk.X, pady=(0, T.SP_S))
        return target

    def _build_more(self, box):
        self.more_target = self._panel_header(box, _("More"))

        def action(text, icon, command, variant="default"):
            button = Button(box, text, icon=icon, command=command, variant=variant,
                            size=T.SIZE_SMALL, pady=T.SP_S)
            button.pack(side=tk.TOP, fill=tk.X, pady=(0, T.SP_XS))
            button.label.config(anchor="w")
            return button

        self.btn_fav = action(_("Add to favourites"), T.icon("star"), self._toggle_favorite)
        action(_("Tags..."), "#", self.show_tag_editor)
        action(_("Open the album"), T.icon("folder"), self._more_open_album)
        seek = tk.Frame(box, bg=T.BG_SURFACE)
        seek.pack(side=tk.TOP, fill=tk.X, pady=(0, T.SP_XS))
        step = config.MUSIC_SEEK_STEP_SEC
        for caption, delta in (("-%ds" % step, -step), ("+%ds" % step, step)):
            Button(seek, caption, size=T.SIZE_SMALL, pady=T.SP_S,
                   command=lambda delta=delta: self.engine.seek_relative(delta)).pack(
                side=tk.LEFT, expand=True, fill=tk.X, padx=1)
        action(_("Stop"), T.icon("stop"), self._more_stop)
        action(_("Delete the track"), T.icon("delete"), self._delete_selected, "danger")

    def _build_tag_editor(self, box):
        self.tags_target = self._panel_header(box, _("Tags"))
        # Album tags are what sorting a library needs ("japanese"); a
        # single track can carry its own too.
        scope = tk.Frame(box, bg=T.BG_SURFACE)
        scope.pack(side=tk.TOP, fill=tk.X, pady=(0, T.SP_S))
        scope.grid_columnconfigure(0, weight=1, uniform="scope")
        scope.grid_columnconfigure(1, weight=1, uniform="scope")
        self.tag_scope = "album"
        self.btn_scope_album = Button(scope, _("Whole album"), size=T.SIZE_SMALL, pady=T.SP_XS,
                                      command=lambda: self._set_tag_scope("album"))
        self.btn_scope_album.grid(row=0, column=0, sticky="ew", padx=(0, 1))
        self.btn_scope_track = Button(scope, _("This track"), size=T.SIZE_SMALL, pady=T.SP_XS,
                                      command=lambda: self._set_tag_scope("track"))
        self.btn_scope_track.grid(row=0, column=1, sticky="ew", padx=(1, 0))

        entry_row = tk.Frame(box, bg=T.BG_SURFACE)
        entry_row.pack(side=tk.BOTTOM, fill=tk.X, pady=(T.SP_S, 0))
        self.tag_entry = tk.Entry(entry_row, bg=T.BG_RAISED, fg=T.TEXT, insertbackground=T.ACCENT,
                                  bd=0, highlightthickness=0, font=T.font(T.SIZE_SMALL), width=10)
        self.tag_entry.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, ipady=T.SP_XS)
        self.tag_entry.bind("<Return>", lambda e: self._add_typed_tag())
        Button(entry_row, _("Add"), command=self._add_typed_tag, variant="primary",
               size=T.SIZE_SMALL, pady=T.SP_XS).pack(side=tk.LEFT, padx=(T.SP_XS, 0))

        hint = tk.Label(box, text=_("Tap a tag to put it on or take it off."),
                        bg=T.BG_SURFACE, fg=T.TEXT_DIM, font=T.font(T.SIZE_TINY),
                        anchor="w", justify="left", wraplength=self.panel_w - 2 * T.SP_M)
        hint.pack(side=tk.TOP, fill=tk.X, pady=(0, T.SP_XS))
        self.tag_chips = FlowFrame(box, bg=T.BG_SURFACE)
        self.tag_chips.pack(side=tk.TOP, fill=tk.X)

    def _swap_panel(self, box):
        for frame in (self.player_box, self.more_box, self.tags_box):
            if frame is not box:
                frame.pack_forget()
        box.pack(fill=tk.BOTH, expand=True, padx=T.SP_M, pady=T.SP_M)

    def show_player(self):
        self._swap_panel(self.player_box)
        self._paint_tags()

    def _target_title(self, item):
        if item is None:
            return _("Pick a track first")
        return safe_text(item.get("title") or item.get("display") or item.get("name"))

    def show_more(self):
        item = self._target()
        text, _cut = fit_text(self._target_title(item), T.font(T.SIZE_SMALL),
                              self.panel_w - 2 * T.SP_M)
        self.more_target.config(text=text)
        starred = item is not None and self.manager.is_favorite(item.get("relpath"))
        self.btn_fav.set_text(_("Remove from favourites") if starred else _("Add to favourites"),
                              T.icon("star"))
        self.btn_fav.set_fg(T.GOLD)
        self._swap_panel(self.more_box)

    def _more_open_album(self):
        item = self._target()
        album = self.manager.album_of(item.get("relpath")) if item else None
        self.show_player()
        if album is not None:
            self.open_list(album["key"])
        elif item is not None:
            self.open_list(PLAYLIST_UNSORTED)

    def _more_stop(self):
        self.stop()
        self.show_player()

    # -- tags -----------------------------------------------------------------

    def _tag_keys(self, item):
        """(album key, track relpath) the tag editor works on."""
        if item is None:
            return None, None
        album = self.manager.album_of(item.get("relpath"))
        return (album["key"] if album else None), item.get("relpath")

    def show_tag_editor(self):
        item = self._target()
        if item is None:
            return
        album_key, _relpath = self._tag_keys(item)
        if album_key is None:
            self.tag_scope = "track"
        self._swap_panel(self.tags_box)
        self._render_tag_editor()

    def _set_tag_scope(self, scope):
        self.tag_scope = scope
        self._render_tag_editor()

    def _render_tag_editor(self):
        item = self._target()
        album_key, relpath = self._tag_keys(item)
        if album_key is None:
            self.tag_scope = "track"
        key = album_key if self.tag_scope == "album" else relpath
        album = self.manager.get_album(album_key) if album_key else None
        name = album["title"] if (self.tag_scope == "album" and album) else self._target_title(item)
        text, _cut = fit_text(name, T.font(T.SIZE_SMALL), self.panel_w - 2 * T.SP_M)
        self.tags_target.config(text=text)
        self.btn_scope_album.set_enabled(album_key is not None)
        if album_key is not None:
            self.btn_scope_album.set_fg(T.ACCENT if self.tag_scope == "album" else T.TEXT_MUTED)
        self.btn_scope_track.set_fg(T.ACCENT if self.tag_scope == "track" else T.TEXT_MUTED)

        self.tag_chips.clear()
        store = self.manager.tags
        known = store.all_tags()
        if not known:
            label = tk.Label(self.tag_chips, text=_("No tags yet: type one below."),
                             bg=T.BG_SURFACE, fg=T.TEXT_DIM, font=T.font(T.SIZE_SMALL))
            self.tag_chips.add(label)
            return
        for tag in known:
            on = store.has(self.tag_scope, key, tag)
            chip = tk.Label(
                self.tag_chips, text=("✓ " if on else "") + tag,
                bg=T.ACCENT_DIM if on else T.BG_RAISED, fg=T.TEXT if on else T.TEXT_MUTED,
                font=self.tag_font, padx=T.SP_S, pady=T.SP_XS,
            )
            bind_tap(chip, lambda tag=tag, key=key: self._toggle_tag(key, tag))
            self.tag_chips.add(chip)

    def _toggle_tag(self, key, tag):
        if key:
            self.manager.tags.toggle(self.tag_scope, key, tag)
        self._render_tag_editor()

    def _add_typed_tag(self):
        item = self._target()
        album_key, relpath = self._tag_keys(item)
        key = album_key if self.tag_scope == "album" else relpath
        text = self.tag_entry.get()
        if key and text.strip():
            self.manager.tags.add(self.tag_scope, key, text)
            self.tag_entry.delete(0, tk.END)
        self._render_tag_editor()

    def _paint_tags(self):
        """The playing track's tags under its title; a hint when none."""
        relpath = self.current_relpath
        if relpath is None:
            self.tags_label.config(text="")
            return
        album = self.manager.album_of(relpath)
        tags = self.manager.tags.tags_of(relpath, album["key"] if album else None)
        if tags:
            text = "  ".join("# " + tag for tag in tags)
            colour = T.TEXT_MUTED
        else:
            text = "# " + _("add a tag")
            colour = T.TEXT_DIM
        text, _cut = fit_text(text, self.tag_font, self.panel_w - 2 * T.SP_M)
        self.tags_label.config(text=text, fg=colour)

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
            self._panel_source = None
            self.cover.image = None
            self.cover.config(image="", text=T.icon("music"), bg=T.BG_RAISED)
            return
        album = self.manager.album_of(track.get("relpath"))
        if album is not None:
            source = self._cover_source(album)
            key, title = album["key"], album["title"]
        else:
            source = track.get("path") if self.covers is not None else None
            key, title = track.get("relpath"), track.get("title") or track.get("name")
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
        else:
            title = {PLAYLIST_ALL: _("All tracks"), PLAYLIST_FAVOURITES: _("Favourites"),
                     PLAYLIST_UNSORTED: _("Unsorted")}.get(key) or self.manager.list_label(key)
        self._set_title(title)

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

    def _set_title(self, title):
        text, cut = fit_text(title, self.title_font, max(100, int(T.CONTENT_W * 0.18)))
        self.title_label.config(text=text)
        self.title_tip.text = safe_text(title) if cut else ""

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
            self.btn_back.pack_forget()
            self.search_entry.config(width=14)
            self.title_label.config(text=_("MUSIC"))
            self.title_tip.text = ""
            self.mode = MODE_GRID
            self._clear_search()
        self._render_grid()

    def open_list(self, key):
        """Show an album or a virtual list without starting it."""
        self.page_key = key
        if self.mode != MODE_ALBUM:
            self.grid.pack_forget()
            self.album_page.pack(fill=tk.BOTH, expand=True)
            self.btn_back.pack(side=tk.RIGHT, padx=(T.SP_S, 0), after=self.btn_all)
            # Room for the button: a long translation must not push the
            # header off a 1024 px screen.
            self.search_entry.config(width=8)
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
        try:
            saved_position = max(0.0, float(self.saved.get("position") or 0))
        except (TypeError, ValueError):
            saved_position = 0.0
        self.resume = {"relpath": relpath, "position": saved_position}
        self.current_relpath = relpath
        position = format_duration(self.resume["position"])
        self._show_now_playing(row)
        self.now_label.config(
            text=_("{track}\n(press play to continue from {time})").format(
                track=safe_text(row.get("title") or row.get("name")), time=position
            )
        )

    def _save_modes(self):
        """Store shuffle, repeat and sort without touching the place."""
        if self._owns_engine():
            self._save_state(self.engine.get_position()[0])
            return
        self.saved = dict(self.saved, shuffle=self.shuffle, repeat=self.repeat, sort=self.sort)
        state.save(STATE_FILE, self.saved)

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
        text, cut = fit_text(title, self.now_font, self.panel_w - 2 * T.SP_M)
        self.now_label.config(text=text)
        self.now_tip.text = title if cut else ""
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
        self._paint_tags()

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
        self._save_modes()

    def _cycle_repeat(self):
        index = REPEAT_MODES.index(self.repeat)
        self.repeat = REPEAT_MODES[(index + 1) % len(REPEAT_MODES)]
        self._paint_modes()
        self._save_modes()

    def _cycle_sort(self):
        index = SORT_MODES.index(self.sort)
        self.sort = SORT_MODES[(index + 1) % len(SORT_MODES)]
        self._paint_sort()
        self._save_modes()
        if self.mode == MODE_GRID and self.manager.scanned:
            self._render_grid(reset_page=True)

    def _paint_sort(self):
        self.btn_sort.set_text(_(SORT_CAPTIONS[self.sort]))

    def _paint_modes(self):
        self.btn_shuffle.set_fg(T.SUCCESS if self.shuffle else T.TEXT_DIM)
        self.btn_repeat.set_text(T.icon("repeat") + ("1" if self.repeat == "one" else ""))
        self.btn_repeat.set_fg(T.TEXT_DIM if self.repeat == "off" else T.SUCCESS)
        self.shuffle_tip.text = _("Shuffle on") if self.shuffle else _("Shuffle off")
        self.repeat_tip.text = _(REPEAT_CAPTIONS[self.repeat])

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
        self._position = float(start_time or 0)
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
            self._stopping = True
            try:
                self.engine.stop()
            finally:
                self._stopping = False
        self.resume = None
        self._failures = 0
        self.btn_play.set_text(T.icon("play"))
        self._clear_now_playing()

    def _track_ended(self):
        """The engine finished a file: what comes next depends on repeat."""
        current = self._index_in(self.queue, self.current_relpath)
        if self.engine.last_failed:
            self._failures += 1
            if (
                self.repeat == "one"
                or self._failures >= min(MAX_FAILURES, len(self.queue))
            ):
                self._give_up()
                return
            if self.repeat != "off" or current < len(self.queue) - 1:
                self.next_track()
                return
        else:
            self._failures = 0
            elapsed, total = self.engine.last_end
            # The song before the failures may have broken off too.
            self._broke_off = (
                (self.current_relpath, elapsed) if total - elapsed > BROKE_OFF_SEC else None
            )
        if self.repeat == "one" and current >= 0:
            self._play_queue_at(current)
            return
        if self.repeat == "off" and not self.shuffle and current >= len(self.queue) - 1:
            self.stop()
            self._save_state(0)
            return
        self.next_track()

    def _give_up(self):
        """Nothing plays (the disk is gone, or files of a kind libVLC does
        not know): stop and say so, rather than race through the queue in
        silence for as long as the program runs."""
        failed = self.current_relpath
        relpath, position = self._broke_off or (failed, 0)
        self._broke_off = None
        self.stop()
        self.current_relpath = relpath
        self._save_state(position)
        self.current_relpath = None
        log.error("Stopped: %r and the files before it would not play", failed)
        if getattr(config, "MUSIC_RESUME", True):
            self._offer_resume()
        self.now_label.config(
            text=_("Could not play the music. Is its disk connected?")
        )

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
            if self.more_box.winfo_ismapped():
                self.show_more()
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
                    self.show_player()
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
            if owns:
                self._position = self.engine.get_position()[0] or self._position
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
