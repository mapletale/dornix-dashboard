# -*- coding: utf-8 -*-
"""Video screen: tabs, filtering and the playback lifecycle."""

from __future__ import absolute_import, division, print_function, unicode_literals

import os
import random
import threading
try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk
try:
    import tkMessageBox as messagebox
except ImportError:
    from tkinter import messagebox

from dornix_dashboard import config
from dornix_dashboard.core import mainthread, streams
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _
from dornix_dashboard.core.compat import to_text
from dornix_dashboard.core.utils import format_duration, get_logger
from dornix_dashboard.ui.components import Button, safe_text
from dornix_dashboard.ui.widgets import key_help
from dornix_dashboard.ui.widgets.episode_list import EpisodeList
from dornix_dashboard.ui.widgets.stream_panel import StreamPanel
from dornix_dashboard.ui.widgets.video_detail import VideoDetail
from dornix_dashboard.ui.widgets.video_grid import VideoGrid

log = get_logger("VideoView")

TAB_CONTINUE = "continue"
TAB_MOVIES = "movies"
TAB_SERIES = "series"
TAB_STREAM = "stream"

SEARCH_DELAY_MS = 300


def same_path(first, second):
    """Paths compared as text, tolerating bytes from old database rows."""
    if not first or not second:
        return False
    return to_text(first) == to_text(second)


class VideoView(tk.Frame):
    def __init__(
        self,
        parent,
        video_manager,
        video_controller,
        thumbnails,
        on_now_playing=None,
        on_before_play=None,
        **kwargs
    ):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, **kwargs)
        self.manager = video_manager
        self.player = video_controller
        self.thumbnails = thumbnails
        self.on_now_playing = on_now_playing
        # Stops music, radio and announcements, so they do not carry on
        # underneath the film.
        self.on_before_play = on_before_play
        self._search_job = None

        self.tab = TAB_MOVIES
        self.genre = None
        self.search = ""
        self.selected_path = None
        self.scanning = False

        # Series browsing: show_key set means we are inside one series.
        self.show_key = None
        self.season = None

        self.sort = "default"
        self.watch_filter = "all"
        self.stream_history = streams.StreamHistory()

        self._build()
        self.after(100, lambda: self.refresh(reset_page=True))
        # Build thumbnails ahead of the user reaching them; a cold poster
        # costs tens of milliseconds to decode and eight of them is a
        # visible wait.
        self.after(1200, self.warm_thumbnails)

    def _build(self):
        header = tk.Frame(self, bg=T.BG_DEEP)
        header.pack(side=tk.TOP, fill=tk.X, padx=T.SP_M, pady=(T.SP_M, T.SP_S))
        header.grid_columnconfigure(1, weight=1)
        # Tabs and search on the left, list controls on the right; when
        # both do not fit on one line (narrow screen, long translations)
        # the controls move to a second line instead of being cut off.
        left = tk.Frame(header, bg=T.BG_DEEP)
        left.grid(row=0, column=0, sticky="w")
        right = tk.Frame(header, bg=T.BG_DEEP)
        self.header_parts = (header, left, right)
        self._header_wrapped = None
        header.bind("<Configure>", self._layout_header)

        tabs = tk.Frame(left, bg=T.BG_RAISED)
        tabs.pack(side=tk.LEFT)
        self.tab_buttons = {}
        for key, caption in (
            (TAB_CONTINUE, _("CONTINUE")),
            (TAB_MOVIES, _("FILMS")),
            (TAB_SERIES, _("SERIES")),
            (TAB_STREAM, _("STREAM")),
        ):
            button = tk.Label(
                tabs,
                text=caption,
                bg=T.BG_RAISED,
                fg=T.TEXT_MUTED,
                font=T.font(T.SIZE_SMALL, "bold"),
                padx=T.SP_M,
                pady=T.SP_S,
            )
            button.pack(side=tk.LEFT)
            button.bind("<Button-1>", lambda e, k=key: self.switch_tab(k))
            self.tab_buttons[key] = button

        self.search_box = tk.Frame(left, bg=T.BG_RAISED)
        tk.Label(
            self.search_box,
            text=_("Search"),
            bg=T.BG_RAISED,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_TINY, "bold"),
        ).pack(side=tk.LEFT, padx=(T.SP_S, 0))
        self.search_entry = tk.Entry(
            self.search_box,
            bg=T.BG_RAISED,
            fg=T.TEXT,
            insertbackground=T.ACCENT,
            bd=0,
            highlightthickness=0,
            font=T.font(T.SIZE_SMALL),
            width=16,
        )
        self.search_entry.pack(side=tk.LEFT, padx=T.SP_S, pady=T.SP_S)
        self.search_entry.bind("<KeyRelease>", self._on_search)

        self.btn_scan = Button(
            right, _("Scan"), command=self.scan_async, variant="ghost", size=T.SIZE_SMALL
        )
        self.btn_scan.pack(side=tk.RIGHT, padx=(T.SP_S, 0))
        Button(
            right, _("Random"), command=self.play_random, variant="ghost", size=T.SIZE_SMALL
        ).pack(side=tk.RIGHT)
        # How to pause, seek and leave a film: its window covers the screen.
        Button(
            right,
            _("Keys"),
            command=lambda: key_help.show(self),
            variant="ghost",
            size=T.SIZE_SMALL,
        ).pack(side=tk.RIGHT, padx=(0, T.SP_S))

        self.sort_var = tk.StringVar(value=_("Sort"))
        self.btn_sort = self._menu_button(right, self.sort_var)
        self.sort_menu = self._menu(self.btn_sort)
        self.btn_sort.config(menu=self.sort_menu)
        for key, label in (
            ("default", _("Default")),
            ("added", _("Recently added")),
            ("title", _("Title")),
            ("year", _("Year")),
            ("rating", _("Rating")),
        ):
            self.sort_menu.add_command(
                label=label, command=lambda k=key, lbl=label: self.set_sort(k, lbl)
            )
        self.btn_sort.pack(side=tk.RIGHT, padx=(T.SP_S, 0))

        self.filter_var = tk.StringVar(value=_("All"))
        self.btn_watch_filter = self._menu_button(right, self.filter_var)
        self.filter_menu = self._menu(self.btn_watch_filter)
        self.btn_watch_filter.config(menu=self.filter_menu)
        for key, label in (
            ("all", _("All")),
            ("unwatched", _("Unwatched")),
            ("in_progress", _("In progress")),
            ("watched", _("Watched")),
        ):
            self.filter_menu.add_command(
                label=label, command=lambda k=key, lbl=label: self.set_watch_filter(k, lbl)
            )
        self.btn_watch_filter.pack(side=tk.RIGHT, padx=(T.SP_S, 0))

        self.genre_var = tk.StringVar(value=_("All genres"))
        self.btn_genre = self._menu_button(left, self.genre_var)
        self.genre_menu = self._menu(self.btn_genre)
        self.btn_genre.config(menu=self.genre_menu)

        body = tk.Frame(self, bg=T.BG_DEEP)
        body.pack(fill=tk.BOTH, expand=True, padx=T.SP_M, pady=(0, T.SP_M))

        self.grid = VideoGrid(
            body, self.thumbnails, on_select=self._select_item, on_activate=self._activate_item
        )
        self.grid.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Shares the grid's slot; only one of the two is packed at a time.
        self.episode_list = EpisodeList(
            body,
            on_select=self._select_item,
            on_activate=self._activate_item,
            on_back=self.leave_series,
            on_mark_season=self._mark_season,
        )
        self.episode_list.bind("<<SeasonChanged>>", lambda e: self._season_changed())
        self.body = body

        self.detail = VideoDetail(
            body,
            on_play=self._activate_item,
            on_toggle_watched=self._toggle_watched,
            on_restart=self._restart_item,
            on_delete=self._delete_item,
            width=T.DETAIL_W,
        )
        self.detail.pack(side=tk.RIGHT, fill=tk.Y, padx=(T.SP_M, 0))
        self.detail.pack_propagate(False)

        # Takes the place of the grid and the detail card on the STREAM tab.
        self.stream_panel = StreamPanel(body, self.stream_history, on_play=self.play_stream)

        self.switch_tab(TAB_MOVIES)

    def _layout_header(self, event=None):
        header, _left, right = self.header_parts
        if self.tab == TAB_STREAM:
            # Sorting, filters and Scan are about the library.
            right.grid_remove()
            self._header_wrapped = None
            return
        width = header.winfo_width()
        if width <= 1:
            return
        # Decided for the widest tab (Films, with genre and search), so the
        # header and the grid keep one shape on every tab: switching tabs
        # used to wrap and unwrap it, rebuilding the grid twice per switch.
        wrap = self._left_full_width() + right.winfo_reqwidth() + T.SP_M > width
        if wrap == self._header_wrapped:
            if not right.winfo_manager():
                right.grid()
            return
        self._header_wrapped = wrap
        if wrap:
            right.grid(row=1, column=0, columnspan=2, sticky="e", pady=(T.SP_XS, 0))
            extra = right.winfo_reqheight() + T.SP_XS
        else:
            right.grid(row=0, column=1, sticky="e", pady=0)
            extra = 0
        # The second line comes out of the poster grid's height; fewer
        # rows rather than a pager pushed off the bottom of the screen.
        if T.set_video_header_extra(extra):
            self.refresh()

    def _left_full_width(self):
        """Width of the left part of the header with genre and search shown."""
        _header, left, _right = self.header_parts
        width = left.winfo_reqwidth()
        for widget, padding in ((self.btn_genre, T.SP_M), (self.search_box, T.SP_S)):
            if not widget.winfo_manager():
                width += widget.winfo_reqwidth() + padding
        return width

    def _menu_button(self, parent, variable):
        return tk.Menubutton(
            parent,
            textvariable=variable,
            bg=T.BG_RAISED,
            fg=T.ACCENT,
            font=T.font(T.SIZE_SMALL, "bold"),
            bd=0,
            highlightthickness=0,
            padx=T.SP_M,
            pady=T.SP_S,
            activebackground=T.BG_HOVER,
            activeforeground=T.ACCENT,
        )

    def _menu(self, parent):
        return tk.Menu(
            parent,
            tearoff=0,
            bg=T.BG_RAISED,
            fg=T.TEXT,
            activebackground=T.ACCENT_DIM,
            activeforeground=T.TEXT,
            bd=0,
        )

    def set_sort(self, key, label):
        self.sort = key
        self.sort_var.set(label)
        self.refresh(reset_page=True)

    def set_watch_filter(self, key, label):
        self.watch_filter = key
        self.filter_var.set(label)
        self.refresh(reset_page=True)

    def enter_series(self, show_key):
        self.show_key = show_key
        seasons = self.manager.get_seasons(show_key)
        # Open on the first season with anything left to watch, which is
        # nearly always the one you want.
        self.season = None
        for entry in seasons:
            if (entry.get("watched") or 0) < (entry.get("total") or 0):
                self.season = entry.get("season")
                break
        if self.season is None and seasons:
            self.season = seasons[0].get("season")
        self.selected_path = None
        self.refresh()

    def leave_series(self):
        self.show_key = None
        self.season = None
        self.selected_path = None
        self.refresh(reset_page=True)

    def _season_changed(self):
        self.season = self.episode_list.season
        self.selected_path = None
        self.refresh()

    def _mark_season(self, season, watched):
        if not self.show_key:
            return
        changed = self.manager.mark_season(self.show_key, season, watched)
        log.info("Marked %d episode(s) as %s", changed, "watched" if watched else "unwatched")
        self.refresh()

    def switch_tab(self, tab):
        self.tab = tab
        self.genre = None
        self.genre_var.set(_("All genres"))
        self.search = ""
        self.search_entry.delete(0, tk.END)
        self.selected_path = None
        self.show_key = None
        self.season = None

        for key, button in self.tab_buttons.items():
            active = key == tab
            button.config(
                bg=T.ACCENT_DIM if active else T.BG_RAISED, fg=T.TEXT if active else T.TEXT_MUTED
            )

        if tab == TAB_MOVIES:
            self.btn_genre.pack(side=tk.LEFT, padx=(T.SP_M, 0))
            self.search_box.pack(side=tk.LEFT, padx=(T.SP_S, 0))
        else:
            self.btn_genre.pack_forget()
            self.search_box.pack_forget()
        self.after_idle(self._layout_header)

        if tab == TAB_STREAM:
            self.grid.pack_forget()
            self.episode_list.pack_forget()
            self.detail.pack_forget()
            self.stream_panel.pack(fill=tk.BOTH, expand=True)
            self.stream_panel.refresh()
        elif self.stream_panel.winfo_ismapped():
            self.stream_panel.pack_forget()
            self.detail.pack(side=tk.RIGHT, fill=tk.Y, padx=(T.SP_M, 0))

        self.refresh(reset_page=True)

    def _on_search(self, _event=None):
        # Wait for a pause in typing: each refresh queries the database
        # and rebuilds the grid; on a big library that lags behind every key.
        if self._search_job is not None:
            self.after_cancel(self._search_job)
        self._search_job = self.after(SEARCH_DELAY_MS, self._apply_search)

    def _apply_search(self):
        self._search_job = None
        value = to_text(self.search_entry.get()).strip().lower()
        if value != self.search:
            self.search = value
            self.refresh(reset_page=True)

    def _set_genre(self, genre):
        self.genre = genre
        self.genre_var.set(genre or _("All genres"))
        self.refresh(reset_page=True)

    def _rebuild_genre_menu(self):
        self.genre_menu.delete(0, tk.END)
        self.genre_menu.add_command(label=_("All genres"), command=lambda: self._set_genre(None))
        try:
            for genre in self.manager.get_genres("Movies"):
                self.genre_menu.add_command(
                    label=safe_text(genre), command=lambda g=genre: self._set_genre(g)
                )
        except Exception:
            log.exception("Could not build genre menu")

    def refresh(self, reset_page=False):
        try:
            continue_items = self.manager.get_continue_watching()
        except Exception:
            log.exception("Could not load continue-watching list")
            continue_items = []

        count = len(continue_items)
        self.tab_buttons[TAB_CONTINUE].config(
            text=("%s  %d" % (_("CONTINUE"), count)) if count else _("CONTINUE")
        )
        if self.tab == TAB_STREAM:
            return

        if self.tab == TAB_MOVIES:
            items = self.manager.list_category(
                "Movies", self.genre, sort=self.sort, watch_filter=self.watch_filter
            )
            if self.genre_menu.index("end") is None:
                self._rebuild_genre_menu()
            if self.search:
                items = [i for i in items if self.search in safe_text(i.get("name", "")).lower()]
            if self.search:
                empty = _("Nothing matches")
            elif self.watch_filter != "all":
                empty = _("No films match this filter")
            elif not os.path.isdir(self.manager.path_movies):
                empty = _(
                    "Films folder not found:\n{path}\n\nSet the video folder in Settings"
                ).format(path=to_text(self.manager.path_movies))
            else:
                empty = _("Library is empty\nPress Scan")
        elif self.tab == TAB_SERIES:
            if self.show_key:
                self._show_episode_list()
                return
            items = self.manager.list_series(sort=self.sort, watch_filter=self.watch_filter)
            if self.watch_filter != "all":
                empty = _("No series match this filter")
            elif not os.path.isdir(self.manager.path_series):
                empty = _(
                    "Series folder not found:\n{path}\n\nSet the video folder in Settings"
                ).format(path=to_text(self.manager.path_series))
            else:
                empty = _("No series found\nPress Scan")
        else:
            items = []
            for raw in continue_items:
                item = dict(raw)
                if item.get("subtitle"):
                    item["display_name"] = "{} {} {}".format(
                        safe_text(item["subtitle"]), T.icon("dot"), safe_text(item.get("name", ""))
                    )
                if item.get("category") == "Soap" and not (item.get("resume_time") or 0) > 0:
                    item["_badge"] = "{} {}".format(T.icon("play"), _("next"))
                items.append(item)
            empty = _("Nothing in progress yet\nStart watching something")

        self.episode_list.pack_forget()
        if not self.grid.winfo_ismapped():
            self.grid.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        if self.tab == TAB_MOVIES:
            alphabetical = self.sort == "title"
        elif self.tab == TAB_SERIES:
            alphabetical = self.sort in ("title", "year", "rating")
        else:
            alphabetical = False
        self.grid.set_items(
            items,
            selected_path=self.selected_path,
            empty_text=empty,
            reset_page=reset_page,
            alphabetical=alphabetical,
        )

        match = None
        for item in items:
            if same_path(item.get("path"), self.selected_path):
                match = item
                break
        if match and match.get("type") == "series":
            self.detail.show_series(match)
        elif match:
            self.detail.show_item(match)
        else:
            self.detail.clear()
            self.selected_path = None

    def _show_episode_list(self):
        """Swap the poster grid for the episode rows of one series."""
        seasons = self.manager.get_seasons(self.show_key)
        episodes = self.manager.list_episodes(self.show_key, self.season)

        self.grid.pack_forget()
        if not self.episode_list.winfo_ismapped():
            self.episode_list.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.episode_list.set_series(
            self.show_key, seasons, episodes, season=self.season, selected_path=self.selected_path
        )

        match = None
        for episode in episodes:
            if same_path(episode.get("path"), self.selected_path):
                match = episode
                break
        if match:
            self.detail.show_item(match)
        else:
            self.detail.clear()
            self.selected_path = None

    def _select_item(self, item):
        self.selected_path = item.get("path")
        if item.get("type") == "series":
            # A series card has nothing to play; opening it is the action.
            self.detail.show_series(item)
            self.grid.select_path(self.selected_path)
            return
        if self.show_key:
            self.episode_list.select_path(self.selected_path)
        else:
            self.grid.select_path(self.selected_path)
        self.detail.show_item(item)

    def _activate_item(self, item, force_restart=False):
        if item.get("type") == "series":
            self.enter_series(item["show_key"])
            return

        if item.get("type") in ("back_btn", "dir"):
            # Folder browsing is gone; series now open into an episode list.
            self.leave_series()
            return

        path = item.get("play_path") or item.get("path")

        # Read progress fresh: the dictionary the UI holds may predate the
        # last stop and would resume from a stale position.
        watched, resume = self.manager.get_current_progress(path)
        item["watched"] = watched
        item["resume_time"] = resume

        effective = 0 if (watched or force_restart) else resume
        start = max(0, effective - config.RESUME_REWIND_SEC) if effective > 0 else 0

        log.info(
            "Play %s (saved %ss, starting %ss%s)",
            path,
            resume,
            start,
            ", from start" if force_restart else "",
        )

        def on_checkpoint(elapsed, current=item):
            self._handle_checkpoint(current, elapsed)

        def on_finished(elapsed, natural_end, duration=None, current=item):
            self._handle_finished(current, elapsed, natural_end, duration)

        if self.on_before_play:
            try:
                self.on_before_play()
            except Exception:
                log.exception("Could not stop audio before the video")

        def on_track_change(kind, name, current=item):
            self.manager.remember_track(current, kind, name)

        if not self.player.play(
            path,
            start_time=start,
            on_checkpoint=on_checkpoint,
            on_finished=on_finished,
            track_prefs=self.manager.get_track_prefs(item),
            on_track_change=on_track_change,
        ):
            log.error("Could not start playback: %s", path)
            if not self.player.is_available():
                self.detail.show_problem(
                    _("Video playback is off: VLC was not found (see the System screen)")
                )
            return

        try:
            self.manager.mark_started(item, start)
        except Exception:
            log.exception("mark_started failed")

        if self.on_now_playing:
            if item.get("category") == "Soap":
                label = self.manager.episode_display_name(item)
            else:
                label = safe_text(item.get("name"))
            self.on_now_playing(label)
        self.refresh()

    # -- network streams -------------------------------------------------------

    def play_stream(self, url, name=None):
        """Play a network address. Returns an error text, or None once started.

        A stream has no place in the library: nothing is resumed or marked
        watched, and its address goes to the recent list instead.
        """
        try:
            url = streams.normalize_url(url)
        except streams.StreamError as error:
            return to_text(error)
        if not self.player.is_available():
            return _("Video playback is off: VLC was not found (see the System screen)")
        label = name or streams.default_name(url)
        log.info("Play stream %s", streams.display_url(url))

        if self.on_before_play:
            try:
                self.on_before_play()
            except Exception:
                log.exception("Could not stop audio before the stream")

        known = any(item["url"] == url for item in self.stream_history.recent())

        def on_finished(elapsed, natural_end, duration=None):
            self._stream_finished(url, elapsed, natural_end, known)

        if not self.player.play(
            url, on_finished=on_finished, media_options=streams.media_options(url)
        ):
            return _("Could not start the player")
        # Only addresses typed or picked here: a saved one is listed anyway.
        if not any(saved_url == url for _name, saved_url in streams.saved_streams()):
            self.stream_history.remember(url, name)
        if self.on_now_playing:
            self.on_now_playing(label)
        return None

    def _stream_finished(self, url, elapsed, natural_end, known=True):
        if self.on_now_playing:
            self.on_now_playing(None)
        address = streams.display_url(url)
        if getattr(self.player, "last_failed", False):
            log.warning("Stream failed: %s", address)
            # A mistyped address never played: keep it out of the list, but
            # leave one that worked before (the other PC may just be off).
            if not known:
                self.stream_history.forget(url)
            self.stream_panel.show_status(
                _(
                    "Could not play {address}. Check that the other computer is "
                    "streaming and that the address and port are right."
                ).format(address=address),
                error=True,
            )
        elif natural_end:
            self.stream_panel.show_status(_("The stream has ended"))
        else:
            self.stream_panel.show_status("")
        self.stream_panel.refresh()

    def _handle_checkpoint(self, item, elapsed):
        # Only the save: the video covers the screen, and rebuilding the
        # grid underneath it every checkpoint cost CPU the decoder needed.
        # The screen is refreshed when playback ends.
        try:
            self.manager.save_progress(item["path"], elapsed)
        except Exception:
            log.exception("Checkpoint save failed")

    def _handle_finished(self, item, elapsed, natural_end, duration=None):
        log.info(
            "Finished %s after %.1fs (natural end: %r)", item.get("path"), elapsed or 0, natural_end
        )
        if self.on_now_playing:
            self.on_now_playing(None)

        try:
            if natural_end:
                # libvlc confirmed the file ended, so no heuristics needed.
                self.manager.mark_watched_directly(item["path"])
                watched, resume = True, 0
            else:
                watched, resume = self.manager.finish_playback(
                    item, elapsed, player_duration=duration
                )

            item["watched"] = watched
            item["resume_time"] = resume

            # Only a file that really ended moves on. Stopping during the
            # end credits marks the episode watched, but the viewer asked
            # to stop, not to start the next one.
            if (
                natural_end
                and watched
                and item.get("category") == "Soap"
                and getattr(config, "SERIES_AUTO_ADVANCE", True)
            ):
                self._advance_to_next_episode(item)
                return
        except Exception:
            log.exception("Could not finalise playback")

        self.refresh()
        self._report_problem(item, elapsed)

    def _report_problem(self, item, elapsed):
        """Say why a film closed by itself: with nothing on screen a file
        that does not play looks like a button that does not work."""
        name = safe_text(self.manager.episode_display_name(item) or item.get("name"))
        if getattr(self.player, "last_failed", False):
            self.detail.show_problem(
                _("Could not play {name}. The file may be damaged or its disk unavailable.").format(
                    name=name
                )
            )
        elif getattr(self.player, "interrupted", False):
            self.detail.show_problem(
                _("{name} broke off at {position}. The file may be damaged or its disk unavailable.").format(
                    name=name, position=format_duration(elapsed)
                )
            )

    def _advance_to_next_episode(self, item):
        following = self.manager.get_next_episode(item)
        if following:
            log.info("Auto-advancing to %s", following.get("name"))
            self._activate_item(following)
        else:
            self.refresh()

    def _restart_item(self, item):
        # Leaves the stored resume point alone in case the viewer changes
        # their mind and quits again.
        self._activate_item(item, force_restart=True)

    def _delete_item(self, item):
        name = safe_text(item.get("name") or item.get("path"))
        if not messagebox.askyesno(
            _("Delete file"),
            _(
                "Delete permanently?\n\n{name}\n\n"
                "The file and its watch history will be removed from disk.\n"
                "This cannot be undone."
            ).format(name=name),
        ):
            return

        try:
            # Only when it is this very file that is open (playing or
            # paused); deleting something else must not stop the film.
            if (
                self.player
                and self.player.is_active()
                and same_path(self.player.current_path, item["path"])
            ):
                self.player.stop()
        except Exception:
            log.exception("Could not stop playback before deleting")

        ok, error = self.manager.delete_video(item["path"])
        if ok:
            self.selected_path = None
            self.thumbnails.clear_memory()
            self.refresh()
        else:
            messagebox.showerror(_("Could not delete"), error or _("Unknown error"))

    def _toggle_watched(self, item):
        """Mark watched or unwatched. Nothing else.

        This used to start the next episode as well, from a time when
        auto-advance depended on ffprobe being installed. It no longer
        does - reaching the end of a file raises its own event - and
        pressing a bookkeeping button should never begin playback.
        """
        new_state = self.manager.toggle_watched(item["path"], item["watched"])
        item["watched"] = new_state
        self.refresh()

    def play_random(self):
        films = [
            i
            for i in self.manager.list_category("Movies", None)
            if i.get("type") == "file" and not i.get("watched")
        ]
        if not films:
            films = [
                i for i in self.manager.list_category("Movies", None) if i.get("type") == "file"
            ]
        if not films:
            return
        self._activate_item(random.choice(films))

    def scan_async(self):
        if self.scanning:
            return
        self.scanning = True
        self.btn_scan.set_text(_("Scanning..."))
        self.btn_scan.set_enabled(False)
        thread = threading.Thread(target=self._scan_worker)
        thread.daemon = True
        thread.start()

    def _scan_worker(self):
        result = None
        try:
            result = self.manager.scan_library()
        except Exception:
            log.exception("Library scan failed")
        # Never touch Tk from this thread, not even through after():
        # Tkinter is not thread-safe and that occasionally hung the app.
        mainthread.post(self._scan_done, result)

    def _scan_done(self, result=None):
        self.scanning = False
        self.btn_scan.set_enabled(True)
        if result is None:
            self.btn_scan.set_text(_("Scan failed"))
        else:
            try:
                written, removed = result
                self.btn_scan.set_text("+%d / -%d" % (written, removed))
            except (TypeError, ValueError):
                self.btn_scan.set_text(_("Scan"))
        self.after(4000, lambda: self.btn_scan.set_text(_("Scan")) if not self.scanning else None)
        self.thumbnails.clear_memory()
        self._rebuild_genre_menu()
        self.refresh()
        self.warm_thumbnails()

    def warm_thumbnails(self):
        """Pre-build every poster in the background."""
        try:
            sources = []
            for item in self.manager.list_category("Movies"):
                if item.get("image"):
                    sources.append(item["image"])
            for item in self.manager.list_series():
                if item.get("image"):
                    sources.append(item["image"])
            if sources:
                self.thumbnails.warm(sources, T.POSTER_W, T.POSTER_H)
        except Exception:
            log.exception("Could not pre-build thumbnails")

    def stop(self):
        if self.player:
            # stop_by_user saves the position; plain stop() would lose it.
            self.player.stop_by_user()
