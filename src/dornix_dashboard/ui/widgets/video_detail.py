# -*- coding: utf-8 -*-
"""Detail panel for the selected title, with the playback actions."""

from __future__ import absolute_import, division, print_function, unicode_literals

try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk

from dornix_dashboard import config
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _, ngettext
from dornix_dashboard.core.utils import format_duration, format_short_duration
from dornix_dashboard.ui.components import Button, IconButton, ProgressBar, ScrollableFrame, safe_text


class VideoDetail(tk.Frame):
    def __init__(
        self, parent, on_play, on_toggle_watched, on_restart=None, on_delete=None, **kwargs
    ):
        tk.Frame.__init__(self, parent, bg=T.BG_SURFACE, **kwargs)
        self.on_play = on_play
        self.on_toggle_watched = on_toggle_watched
        self.on_restart = on_restart
        self.on_delete = on_delete
        self.item = None
        self._build()
        self.clear()

    def _build(self):
        actions = tk.Frame(self, bg=T.BG_SURFACE)
        actions.pack(side=tk.BOTTOM, fill=tk.X, padx=T.SP_M, pady=(T.SP_S, T.SP_M))

        # One prominent button for the thing you came here to do, then a
        # row of equal icon buttons for the rest. Previously these were
        # three full-width buttons in three different type sizes, which
        # took nearly a quarter of the panel from the synopsis.
        self.btn_play = Button(
            actions,
            _("PLAY"),
            command=self._play,
            variant="primary",
            size=T.SIZE_H2,
            pady=max(2, int(config.DETAIL_PLAY_PADDING * T.SCALE)),
        )
        self.btn_play.pack(fill=tk.X)

        secondary = tk.Frame(actions, bg=T.BG_SURFACE)
        secondary.pack(fill=tk.X, pady=(T.SP_XS, 0))
        for column in range(3):
            secondary.grid_columnconfigure(column, weight=1, uniform="act")

        self.btn_restart = IconButton(
            secondary, T.icon("restart"), _("RESET"), command=self._restart
        )
        self.btn_restart.grid(row=0, column=0, sticky="ew", padx=(0, 2))

        self.btn_watched = IconButton(
            secondary,
            T.icon("check"),
            _("WATCHED"),
            command=self._toggle_watched,
            variant="success",
        )
        self.btn_watched.grid(row=0, column=1, sticky="ew", padx=2)

        self.btn_delete = IconButton(
            secondary, T.icon("delete"), _("DELETE"), command=self._delete, variant="danger"
        )
        self.btn_delete.grid(row=0, column=2, sticky="ew", padx=(2, 0))

        self.progress = ProgressBar(self, height=3, colour=T.WARNING)
        self.progress.pack(side=tk.BOTTOM, fill=tk.X, padx=T.SP_M)

        self.scroller = ScrollableFrame(self, bg=T.BG_SURFACE)
        self.scroller.pack(
            side=tk.TOP, fill=tk.BOTH, expand=True, padx=T.SP_M, pady=(T.SP_M, T.SP_S)
        )
        body = self.scroller.inner

        self.show_label = tk.Label(
            body,
            text="",
            bg=T.BG_SURFACE,
            fg=T.ACCENT,
            font=T.font(T.SIZE_SMALL, "bold"),
            anchor="w",
            justify="left",
        )
        self.show_label.pack(anchor="w", fill=tk.X)

        self.title_label = tk.Label(
            body,
            text="",
            bg=T.BG_SURFACE,
            fg=T.TEXT,
            font=T.font(T.SIZE_H1, "bold"),
            anchor="w",
            justify="left",
        )
        self.title_label.pack(anchor="w", fill=tk.X, pady=(2, T.SP_S))

        self.status_label = tk.Label(
            body,
            text="",
            bg=T.BG_SURFACE,
            fg=T.SUCCESS,
            font=T.font(T.SIZE_SMALL, "bold"),
            anchor="w",
            justify="left",
        )
        self.status_label.pack(anchor="w", fill=tk.X)

        self.meta_label = tk.Label(
            body,
            text="",
            bg=T.BG_SURFACE,
            fg=T.TEXT_MUTED,
            font=T.font(T.SIZE_SMALL),
            anchor="w",
            justify="left",
        )
        self.meta_label.pack(anchor="w", fill=tk.X, pady=(T.SP_XS, T.SP_M))

        self.overview_label = tk.Label(
            body,
            text="",
            bg=T.BG_SURFACE,
            fg=T.TEXT_MUTED,
            font=T.font(T.SIZE_BODY),
            anchor="w",
            justify="left",
        )
        self.overview_label.pack(anchor="w", fill=tk.X)

        self.credits_label = tk.Label(
            body,
            text="",
            bg=T.BG_SURFACE,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_SMALL),
            anchor="w",
            justify="left",
        )
        self.credits_label.pack(anchor="w", fill=tk.X, pady=(T.SP_M, 0))

        self.bind("<Configure>", self._on_resize)

    def _on_resize(self, event):
        wrap = max(120, event.width - T.SP_M * 3)
        for label in (
            self.title_label,
            self.status_label,
            self.overview_label,
            self.meta_label,
            self.credits_label,
            self.show_label,
        ):
            label.config(wraplength=wrap)

    def clear(self):
        self.item = None
        self.show_label.config(text="")
        self.title_label.config(text=_("Nothing selected"))
        self.status_label.config(text="")
        self.meta_label.config(text="")
        self.overview_label.config(text=_("Pick a title from the grid."))
        self.credits_label.config(text="")
        self.progress.set_fraction(0)
        self.btn_play.set_text(_("PLAY"))
        self.btn_watched.set_caption(_("WATCHED"))
        for button in (self.btn_play, self.btn_restart, self.btn_watched, self.btn_delete):
            button.set_enabled(False)

    def show_series(self, item):
        """Series cards have no playable file: the action is to open them."""
        self.item = item
        self.scroller.scroll_to_top()

        total = item.get("episode_total") or 0
        watched = item.get("episode_watched") or 0

        self.show_label.config(text=_("SERIES"))
        self.title_label.config(text=safe_text(item.get("name")))

        if total and watched >= total:
            self.status_label.config(
                text="{} {}".format(T.icon("check"), _("ALL WATCHED")), fg=T.SUCCESS
            )
        elif watched:
            self.status_label.config(
                text=_("{watched} OF {total} WATCHED").format(watched=watched, total=total),
                fg=T.WARNING,
            )
        else:
            self.status_label.config(text=_("NOT STARTED"), fg=T.TEXT_MUTED)

        self.meta_label.config(text=ngettext("{n} episode", "{n} episodes", total).format(n=total))
        self.overview_label.config(text=_("Open to pick an episode."))
        self.credits_label.config(text="")
        self.progress.set_fraction(float(watched) / total if total else 0)

        self.btn_play.set_enabled(True)
        self.btn_play.set_text(_("OPEN SERIES"))
        self.btn_watched.set_caption(_("WATCHED"))
        for button in (self.btn_restart, self.btn_watched, self.btn_delete):
            button.set_enabled(False)

    def show_item(self, item):
        if item.get("type") == "series":
            # A series card reached through a refresh: same panel as a tap.
            self.show_series(item)
            return
        self.item = item
        self.scroller.scroll_to_top()

        if item.get("type") == "back_btn":
            self.show_label.config(text="")
            self.title_label.config(text=_("Back"))
            self.status_label.config(text="")
            self.meta_label.config(text="")
            self.overview_label.config(text=_("Return to the parent folder."))
            self.credits_label.config(text="")
            self.progress.set_fraction(0)
            self.btn_play.set_enabled(True)
            self.btn_play.set_text(_("GO BACK"))
            for button in (self.btn_restart, self.btn_watched, self.btn_delete):
                button.set_enabled(False)
            return

        meta = item.get("meta") or {}
        watched = bool(item.get("watched"))
        resume = item.get("resume_time", 0) or 0
        duration = meta.get("duration_sec")

        if item.get("category") == "Soap" and item.get("episode") is not None:
            from dornix_dashboard.core.episode_names import format_episode_label

            label = format_episode_label(item.get("season"), item.get("episode"))
            self.show_label.config(
                text=("{}   {}".format(safe_text(item.get("subtitle") or ""), label)).strip()
            )
            self.title_label.config(
                text=safe_text(item.get("episode_title") or item.get("name") or "")
            )
        else:
            self.show_label.config(text=safe_text(item.get("subtitle") or ""))
            self.title_label.config(text=safe_text(meta.get("title") or item.get("name") or ""))

        if watched:
            self.status_label.config(
                text="{} {}".format(T.icon("check"), _("WATCHED")), fg=T.SUCCESS
            )
        elif resume >= config.PROGRESS_SEED_THRESHOLD_SEC:
            if duration:
                text = _("STOPPED AT {position} OF {duration}").format(
                    position=format_duration(resume), duration=format_duration(duration)
                )
            else:
                text = _("STOPPED AT {position}").format(position=format_duration(resume))
            self.status_label.config(text=text, fg=T.WARNING)
        else:
            self.status_label.config(text="")

        parts = []
        if meta.get("year"):
            parts.append(safe_text(meta["year"]))
        if duration:
            parts.append(format_short_duration(duration))
        elif meta.get("runtime"):
            parts.append(_("{n} min").format(n=meta["runtime"]))
        try:
            if meta.get("rating") and float(meta["rating"]) > 0:
                parts.append("{} {:.1f}".format(T.icon("star"), float(meta["rating"])))
        except (TypeError, ValueError):
            pass
        if meta.get("genres"):
            parts.append(safe_text(meta["genres"]))
        self.meta_label.config(text="   \u00b7   ".join(parts))

        self.overview_label.config(text=safe_text(meta.get("overview") or ""))

        credits = []
        if meta.get("director"):
            credits.append(_("Director: {name}").format(name=safe_text(meta["director"])))
        if meta.get("actors"):
            credits.append(_("Cast: {names}").format(names=safe_text(meta["actors"])))
        self.credits_label.config(text="\n".join(credits))

        # Same threshold as the RESUME button, so the bar and the button
        # never disagree about whether there is a position to return to.
        has_resume = resume >= config.PROGRESS_SEED_THRESHOLD_SEC and not watched
        self.progress.set_fraction(float(resume) / duration if has_resume and duration else 0)

        self.btn_play.set_enabled(True)
        if item.get("type") == "dir":
            self.btn_play.set_text(_("OPEN FOLDER"))
            for button in (self.btn_restart, self.btn_watched, self.btn_delete):
                button.set_enabled(False)
            return

        if watched:
            self.btn_play.set_text(_("WATCH AGAIN"))
        elif has_resume:
            self.btn_play.set_text(_("RESUME  {position}").format(position=format_duration(resume)))
        else:
            self.btn_play.set_text(_("PLAY"))

        # Only meaningful when the main button would resume from a point.
        self.btn_restart.set_enabled(has_resume)
        self.btn_watched.set_enabled(True)
        self.btn_watched.set_caption(_("UNWATCH") if watched else _("WATCHED"))
        self.btn_delete.set_enabled(True)

    def show_problem(self, text):
        """A message in place of the status line, until the next choice."""
        self.scroller.scroll_to_top()
        self.status_label.config(text=text, fg=T.DANGER)

    def _play(self):
        if self.item:
            self.on_play(self.item)

    def _restart(self):
        if self.item and self.item.get("type") == "file" and self.on_restart:
            self.on_restart(self.item)

    def _delete(self):
        if self.item and self.item.get("type") == "file" and self.on_delete:
            self.on_delete(self.item)

    def _toggle_watched(self):
        if self.item and self.item.get("type") == "file":
            self.on_toggle_watched(self.item)
