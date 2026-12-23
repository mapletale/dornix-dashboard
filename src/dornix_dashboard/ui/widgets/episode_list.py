# -*- coding: utf-8 -*-
"""Episode list for a single series.

Episodes are shown as rows rather than poster cards: they rarely have
individual artwork, so a grid of eight identical series posters tells you
nothing, while a row has space for the number, title, length and progress.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk

from dornix_dashboard import config
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.episode_names import format_episode_label
from dornix_dashboard.core.i18n import _
from dornix_dashboard.core.utils import format_duration, format_short_duration
from dornix_dashboard.ui.components import Button, ScrollableFrame, bind_tap, safe_text, truncate


class EpisodeList(tk.Frame):
    def __init__(self, parent, on_select, on_activate, on_back, on_mark_season, **kwargs):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, **kwargs)
        self.on_select = on_select
        self.on_activate = on_activate
        self.on_back = on_back
        self.on_mark_season = on_mark_season

        self.episodes = []
        self.seasons = []
        self.season = None
        self.selected_path = None
        self.rows = {}
        self._pending = None

        self._build()

    def _build(self):
        header = tk.Frame(self, bg=T.BG_DEEP)
        header.pack(side=tk.TOP, fill=tk.X, pady=(0, T.SP_S))

        top = tk.Frame(header, bg=T.BG_DEEP)
        top.pack(fill=tk.X)

        Button(
            top,
            "{} {}".format(T.icon("left"), _("Series")),
            command=self.on_back,
            variant="ghost",
            size=T.SIZE_SMALL,
        ).pack(side=tk.LEFT)

        self.title_label = tk.Label(
            top, text="", bg=T.BG_DEEP, fg=T.TEXT, font=T.font(T.SIZE_H2, "bold")
        )
        self.title_label.pack(side=tk.LEFT, padx=(T.SP_M, 0))

        self.progress_label = tk.Label(
            top, text="", bg=T.BG_DEEP, fg=T.TEXT_MUTED, font=T.font(T.SIZE_SMALL)
        )
        self.progress_label.pack(side=tk.RIGHT)

        controls = tk.Frame(header, bg=T.BG_DEEP)
        controls.pack(fill=tk.X, pady=(T.SP_S, 0))

        self.season_bar = tk.Frame(controls, bg=T.BG_DEEP)
        self.season_bar.pack(side=tk.LEFT)

        self.btn_mark = Button(
            controls,
            _("Mark season watched"),
            command=self._mark_season,
            variant="ghost",
            size=T.SIZE_TINY,
        )
        self.btn_mark.pack(side=tk.RIGHT)

        tk.Frame(self, bg=T.BORDER, height=1).pack(side=tk.TOP, fill=tk.X, pady=(T.SP_S, 0))

        self.scroller = ScrollableFrame(self, bg=T.BG_DEEP)
        self.scroller.pack(side=tk.TOP, fill=tk.BOTH, expand=True, pady=(T.SP_S, 0))

    # -- data --------------------------------------------------------------

    def set_series(self, title, seasons, episodes, season=None, selected_path=None):
        self.title_label.config(text=safe_text(title))
        self.seasons = seasons or []
        self.season = season
        self.selected_path = selected_path
        self.episodes = episodes or []
        self._render_seasons()
        self._render_episodes()
        self.scroller.scroll_to_top()

    def select_path(self, path):
        """Repaint the highlight without rebuilding the rows."""
        previous = self.selected_path
        self.selected_path = path
        for candidate in (previous, path):
            if candidate is not None and candidate in self.rows:
                self._paint(candidate, candidate == path)

    def _paint(self, path, selected):
        row = self.rows.get(path)
        if not row:
            return
        background = T.BG_ACTIVE if selected else T.BG_SURFACE
        try:
            for widget in row["paintable"]:
                widget.config(bg=background)
        except Exception:
            pass

    # -- rendering ---------------------------------------------------------

    def _render_seasons(self):
        for widget in self.season_bar.winfo_children():
            widget.destroy()

        if len(self.seasons) <= 1 and not any(s.get("season") for s in self.seasons):
            return

        for entry in self.seasons:
            number = entry.get("season")
            label = (_("S{n}").format(n=number)) if number is not None else _("Other")
            active = number == self.season

            chip = tk.Label(
                self.season_bar,
                text=label,
                bg=T.ACCENT_DIM if active else T.BG_RAISED,
                fg=T.TEXT if active else T.TEXT_MUTED,
                font=T.font(T.SIZE_TINY, "bold"),
                padx=T.SP_M,
                pady=T.SP_XS,
            )
            chip.pack(side=tk.LEFT, padx=(0, 2))
            chip.bind("<Button-1>", lambda e, s=number: self._select_season(s))

            # A fully watched season gets a tick so you can see at a glance
            # how far through a long series you are.
            if entry.get("total") and entry.get("watched") == entry["total"]:
                chip.config(fg=T.SUCCESS if not active else T.TEXT)

    def _render_episodes(self):
        # Cancel any batch still queued from the previous season.
        if self._pending is not None:
            try:
                self.after_cancel(self._pending)
            except Exception:
                pass
            self._pending = None

        for widget in self.scroller.inner.winfo_children():
            widget.destroy()
        self.rows = {}

        if not self.episodes:
            tk.Label(
                self.scroller.inner,
                text=_("No episodes here"),
                bg=T.BG_DEEP,
                fg=T.TEXT_DIM,
                font=T.font(T.SIZE_BODY),
            ).pack(anchor="w", pady=T.SP_L)
            self._update_progress_label()
            return

        first = min(config.EPISODE_FIRST_BATCH, len(self.episodes))
        for episode in self.episodes[:first]:
            self._build_row(episode)
        self._update_progress_label()

        if first < len(self.episodes):
            self._pending = self.after(
                config.EPISODE_BATCH_DELAY_MS, lambda: self._render_batch(first)
            )

    def _render_batch(self, start):
        """Add the next chunk of rows, keeping the interface responsive."""
        self._pending = None
        if start >= len(self.episodes):
            return

        end = min(start + config.EPISODE_BATCH_SIZE, len(self.episodes))
        for episode in self.episodes[start:end]:
            self._build_row(episode)

        if end < len(self.episodes):
            self._pending = self.after(
                config.EPISODE_BATCH_DELAY_MS, lambda: self._render_batch(end)
            )

    def _build_row(self, episode):
        path = episode.get("path")
        watched = bool(episode.get("watched"))
        resume = episode.get("resume_time", 0) or 0
        duration = (episode.get("meta") or {}).get("duration_sec")
        in_progress = resume >= config.PROGRESS_SEED_THRESHOLD_SEC and not watched

        background = T.BG_ACTIVE if path == self.selected_path else T.BG_SURFACE

        row = tk.Frame(self.scroller.inner, bg=background)
        row.pack(fill=tk.X, pady=1)

        state = tk.Label(row, bg=background, font=T.font(T.SIZE_BODY, "bold"), width=3)
        if watched:
            state.config(text=T.icon("check"), fg=T.SUCCESS)
        elif in_progress:
            state.config(text=T.icon("play"), fg=T.WARNING)
        else:
            state.config(text="", fg=T.TEXT_DIM)
        state.pack(side=tk.LEFT, padx=(T.SP_S, 0), pady=T.SP_S)

        number = tk.Label(
            row,
            text=self._number_text(episode),
            bg=background,
            fg=T.TEXT_DIM if watched else T.ACCENT,
            font=T.font(T.SIZE_SMALL, "bold"),
            width=7,
            anchor="w",
        )
        number.pack(side=tk.LEFT, pady=T.SP_S)

        middle = tk.Frame(row, bg=background)
        middle.pack(side=tk.LEFT, fill=tk.X, expand=True, pady=T.SP_S)

        title = tk.Label(
            middle,
            text=self._title_text(episode),
            bg=background,
            fg=T.TEXT_DIM if watched else T.TEXT,
            font=T.font(T.SIZE_BODY),
            anchor="w",
            justify="left",
        )
        title.pack(anchor="w", fill=tk.X)

        # A thin bar under the title, only while part-way through.
        bar = None
        if in_progress and duration:
            bar = tk.Frame(middle, bg=T.BG_RAISED, height=2)
            bar.pack(fill=tk.X, pady=(2, 0))
            bar.pack_propagate(False)
            fill = tk.Frame(bar, bg=T.WARNING)
            fraction = max(0.02, min(1.0, float(resume) / duration))
            fill.place(relwidth=fraction, relheight=1)

        detail = ""
        if in_progress:
            detail = format_duration(resume)
        elif duration:
            detail = format_short_duration(duration)
        length = tk.Label(
            row,
            text=detail,
            bg=background,
            fg=T.WARNING if in_progress else T.TEXT_DIM,
            font=T.font(T.SIZE_TINY, "bold"),
            width=8,
            anchor="e",
        )
        length.pack(side=tk.RIGHT, padx=(0, T.SP_S), pady=T.SP_S)

        paintable = [row, state, number, middle, title, length]
        if bar is not None:
            paintable.append(bar)
        self.rows[path] = {"paintable": paintable}

        bind_tap(
            (row, state, number, middle, title, length), lambda item=episode: self.on_select(item)
        )
        for widget in (row, state, number, middle, title, length):
            widget.bind("<Double-Button-1>", lambda e, item=episode: self.on_activate(item))

    def _number_text(self, episode):
        season = episode.get("season")
        number = episode.get("episode")
        label = format_episode_label(season, number)
        if label:
            return label
        # Nothing parseable in the name, so fall back to a position.
        try:
            return "#%d" % (self.episodes.index(episode) + 1)
        except ValueError:
            return ""

    def _title_text(self, episode):
        title = episode.get("episode_title")
        if title:
            return truncate(safe_text(title), 46)
        # Without a parsed title the filename is the most useful thing left.
        return truncate(safe_text(episode.get("name")), 46)

    def _update_progress_label(self):
        total = len(self.episodes)
        if not total:
            self.progress_label.config(text="")
            self.btn_mark.set_enabled(False)
            return

        watched = len([e for e in self.episodes if e.get("watched")])
        self.progress_label.config(
            text=_("{watched} of {total} watched").format(watched=watched, total=total)
        )
        self.btn_mark.set_enabled(True)
        self.btn_mark.set_text(
            _("Mark season unwatched") if watched == total else _("Mark season watched")
        )

    # -- interaction -------------------------------------------------------

    def _select_season(self, season):
        if season != self.season and self.on_select is not None:
            self.season = season
            # The view reloads and calls set_series again.
            self.event_generate("<<SeasonChanged>>")

    def _mark_season(self):
        if not self.episodes:
            return
        watched = len([e for e in self.episodes if e.get("watched")])
        self.on_mark_season(self.season, watched != len(self.episodes))
