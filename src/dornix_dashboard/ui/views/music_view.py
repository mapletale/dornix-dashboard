"""Music player: track list plus transport with position and seeking."""

import os
import random
import threading
import time
import tkinter as tk
from tkinter import messagebox

from dornix_dashboard import config
from dornix_dashboard.core import mainthread, state
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import N_, _
from dornix_dashboard.core.music import PLAYLIST_FAVOURITES
from dornix_dashboard.core.thumbnails import HAS_PIL, Image, ImageTk
from dornix_dashboard.core.utils import format_duration, get_logger
from dornix_dashboard.ui.components import Button, ProgressBar, SectionTitle, safe_text, truncate

STATE_FILE = "music.json"
SAVE_EVERY_SEC = 15
# This many files in a row that will not play end the music.
MAX_FAILURES = 5
# A song that ends this long before its end may have broken off.
BROKE_OFF_SEC = 20
REPEAT_MODES = ("off", "all", "one")
REPEAT_CAPTIONS = {"off": N_("Repeat off"), "all": N_("Repeat all"), "one": N_("Repeat one")}
COVER_NAMES = ("cover", "folder", "front", "album", "albumart")
COVER_EXTENSIONS = (".jpg", ".jpeg", ".png")


def find_cover(track_path):
    """cover.jpg / folder.png ... next to a track, or None."""
    folder = os.path.dirname(track_path or "")
    try:
        names = os.listdir(folder)
    except OSError:
        return None
    for name in sorted(names, key=str.lower):
        stem, extension = os.path.splitext(name.lower())
        if stem in COVER_NAMES and extension in COVER_EXTENSIONS:
            return os.path.join(folder, name)
    return None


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

        self.items = []
        self.current_index = -1
        # The playing track by path: positions shift whenever the list is
        # filtered or a file is deleted, a path does not.
        self.current_relpath = None
        saved = state.load(STATE_FILE, {}) or {}
        self.saved = saved if isinstance(saved, dict) else {}
        self.shuffle = bool(self.saved.get("shuffle", False))
        repeat = self.saved.get("repeat") or getattr(config, "MUSIC_REPEAT", "all")
        self.repeat = repeat if repeat in REPEAT_MODES else "all"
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
        self._cover_path = None
        self._cover_image = None

        self._build()
        self.refresh()
        self._tick_progress()
        self.engine.add_listener(self._on_engine_change)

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

    def _clear_now_playing(self):
        self.current_relpath = None
        self.now_label.config(text="\u2014")
        self.progress.set_fraction(0)
        self.elapsed_label.config(text="0:00")
        self.total_label.config(text="0:00")

    def _build(self):
        header = tk.Frame(self, bg=T.BG_DEEP)
        header.pack(side=tk.TOP, fill=tk.X, padx=T.SP_M, pady=(T.SP_M, T.SP_S))

        tk.Label(
            header, text=_("MUSIC"), bg=T.BG_DEEP, fg=T.TEXT, font=T.font(T.SIZE_H1, "bold")
        ).pack(side=tk.LEFT)

        search_box = tk.Frame(header, bg=T.BG_RAISED)
        search_box.pack(side=tk.LEFT, padx=T.SP_L)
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
            width=18,
        )
        self.search_entry.pack(side=tk.LEFT, padx=T.SP_S, pady=T.SP_S)
        self.search_entry.bind("<KeyRelease>", self._on_search)

        Button(
            header, _("Reload"), command=self.reload_library, variant="ghost", size=T.SIZE_SMALL
        ).pack(side=tk.RIGHT)

        # One control instead of two: real folders and the favourites list
        # live in the same menu, so there is nothing to hunt for.
        self.playlist_var = tk.StringVar(value=_("All tracks"))
        self.btn_playlist = tk.Menubutton(
            header,
            textvariable=self.playlist_var,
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
        self.playlist_menu = tk.Menu(
            self.btn_playlist,
            tearoff=0,
            bg=T.BG_RAISED,
            fg=T.TEXT,
            activebackground=T.ACCENT_DIM,
            activeforeground=T.TEXT,
            bd=0,
        )
        self.btn_playlist.config(menu=self.playlist_menu)
        self.btn_playlist.pack(side=tk.RIGHT, padx=T.SP_S)

        body = tk.Frame(self, bg=T.BG_DEEP)
        body.pack(fill=tk.BOTH, expand=True, padx=T.SP_M, pady=(0, T.SP_M))

        list_holder = tk.Frame(body, bg=T.BG_SURFACE)
        list_holder.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.listbox = tk.Listbox(
            list_holder,
            bg=T.BG_SURFACE,
            fg=T.TEXT_MUTED,
            selectbackground=T.ACCENT_DIM,
            selectforeground=T.TEXT,
            bd=0,
            highlightthickness=0,
            activestyle="none",
            font=T.font(T.SIZE_BODY),
            exportselection=False,
        )
        self.listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=T.SP_S, pady=T.SP_S)
        self.listbox.bind("<Double-Button-1>", lambda e: self._play_selected())
        self.listbox.bind("<Return>", lambda e: self._play_selected())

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

        panel = tk.Frame(body, bg=T.BG_SURFACE, width=max(280, int(320 * T.SCALE)))
        panel.pack(side=tk.RIGHT, fill=tk.Y, padx=(T.SP_M, 0))
        panel.pack_propagate(False)
        self._build_panel(panel)

    def _build_panel(self, panel):
        inner = tk.Frame(panel, bg=T.BG_SURFACE)
        inner.pack(fill=tk.BOTH, expand=True, padx=T.SP_M, pady=T.SP_M)

        self.cover = tk.Label(inner, bg=T.BG_SURFACE)
        self._cover_size = max(80, min(int(200 * T.SCALE), int(T.CONTENT_H * 0.28)))

        self._now_title = SectionTitle(inner, _("Now playing"))
        self._now_title.pack(anchor="w")
        self.now_label = tk.Label(
            inner,
            text="\u2014",
            bg=T.BG_SURFACE,
            fg=T.TEXT,
            font=T.font(T.SIZE_H2, "bold"),
            anchor="w",
            justify="left",
            wraplength=max(240, int(280 * T.SCALE)),
        )
        self.now_label.pack(anchor="w", fill=tk.X, pady=(T.SP_XS, T.SP_M))

        self.progress = ProgressBar(inner, height=max(4, int(5 * T.SCALE)))
        self.progress.pack(fill=tk.X)

        times = tk.Frame(inner, bg=T.BG_SURFACE)
        times.pack(fill=tk.X, pady=(T.SP_XS, T.SP_M))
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
        seek.pack(fill=tk.X, pady=(T.SP_S, T.SP_M))
        step = config.MUSIC_SEEK_STEP_SEC
        Button(
            seek,
            "-%ds" % step,
            variant="ghost",
            size=T.SIZE_SMALL,
            command=lambda: self.engine.seek_relative(-step),
        ).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=1)
        Button(
            seek,
            "+%ds" % step,
            variant="ghost",
            size=T.SIZE_SMALL,
            command=lambda: self.engine.seek_relative(step),
        ).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=1)

        modes = tk.Frame(inner, bg=T.BG_SURFACE)
        modes.pack(fill=tk.X)
        modes.grid_columnconfigure(0, weight=1, uniform="mode")
        modes.grid_columnconfigure(1, weight=1, uniform="mode")
        self.btn_shuffle = Button(
            modes, "", command=self._toggle_shuffle, variant="ghost", size=T.SIZE_SMALL
        )
        self.btn_shuffle.grid(row=0, column=0, sticky="ew", padx=(0, 1))
        self.btn_repeat = Button(
            modes, "", command=self._cycle_repeat, variant="ghost", size=T.SIZE_SMALL
        )
        self.btn_repeat.grid(row=0, column=1, sticky="ew", padx=(1, 0))
        self._paint_modes()

        if self.sleep_timer is not None:
            from dornix_dashboard.ui.widgets.sleep_button import SleepButton

            SleepButton(inner, self.sleep_timer).pack(fill=tk.X, pady=(T.SP_XS, 0))

        SectionTitle(inner, _("File")).pack(anchor="w", pady=(T.SP_L, T.SP_XS))
        actions = tk.Frame(inner, bg=T.BG_SURFACE)
        actions.pack(fill=tk.X)
        Button(
            actions,
            "{} {}".format(T.icon("star"), _("Favourite")),
            command=self._toggle_favorite,
            size=T.SIZE_SMALL,
        ).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 2))
        Button(
            actions, _("Delete"), command=self._delete_selected, variant="danger", size=T.SIZE_SMALL
        ).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(2, 0))

    def refresh(self):
        try:
            if not self.manager.scanned:
                # First visit: list the folder in the background, so a
                # slow network share does not freeze the screen.
                self._start_scan()
                return

            if self.playlist_menu.index("end") is None:
                self._rebuild_playlist_menu()

            self.manager.refresh_list()
            everything = self.manager.get_files()
            if self.search:
                self.items = [
                    item
                    for item in everything
                    if self.search in safe_text(item.get("display", "")).lower()
                ]
            else:
                self.items = everything

            self.listbox.delete(0, tk.END)
            if not self.items:
                if self.search:
                    message = _("Nothing matches")
                elif self.manager.playlist == PLAYLIST_FAVOURITES:
                    message = _("No favourites yet - star a track to add it")
                elif not os.path.isdir(self.manager.path):
                    message = _("Music folder not found: {path}").format(path=self.manager.path)
                else:
                    message = _("No music here")
                self.listbox.insert(tk.END, "  " + message)
                self.listbox.itemconfig(tk.END, fg=T.TEXT_DIM)
                self._update_playlist_label()
                return

            for item in self.items:
                prefix = "  {}  ".format(T.icon("star")) if item.get("is_fav") else "      "
                self.listbox.insert(tk.END, prefix + truncate(item.get("display", ""), 44))
                self.listbox.itemconfig(tk.END, fg=T.GOLD if item.get("is_fav") else T.TEXT_MUTED)

            self.current_index = self._index_of(self.current_relpath)
            if 0 <= self.current_index < self.listbox.size():
                self.listbox.selection_clear(0, tk.END)
                self.listbox.selection_set(self.current_index)
                self.listbox.see(self.current_index)

            self._update_playlist_label()
        except Exception:
            log.exception("Could not refresh track list")

    def _on_search(self, _event=None):
        value = self.search_entry.get().strip().lower()
        if value != self.search:
            self.search = value
            self.refresh()

    def reload_library(self):
        """Rescan the folder, picking up newly added files and playlists."""
        self._start_scan()

    def _start_scan(self):
        if not self.manager.rescan_async(on_done=self._scan_done):
            return  # already scanning
        self.listbox.delete(0, tk.END)
        self.listbox.insert(tk.END, "  " + _("Reading the music folder..."))
        self.listbox.itemconfig(tk.END, fg=T.TEXT_DIM)
        self.playlist_var.set(_("Scanning..."))

    def _scan_done(self):
        try:
            self._rebuild_playlist_menu()
        except Exception:
            log.exception("Could not rebuild the playlist menu")
        if self.resume is None and getattr(config, "MUSIC_RESUME", True):
            self._offer_resume()
        self.refresh()

    # -- continuing where the last session stopped --------------------------

    def _offer_resume(self):
        relpath = self.saved.get("relpath")
        if not relpath:
            return
        playlist = self.saved.get("playlist")
        if playlist:
            self.manager.set_playlist(playlist)
            self.manager.refresh_list()
        if not any(item.get("relpath") == relpath for item in self.manager.get_files()):
            return
        try:
            saved_position = max(0.0, float(self.saved.get("position") or 0))
        except (TypeError, ValueError):
            saved_position = 0.0
        self.resume = {"relpath": relpath, "position": saved_position}
        self.current_relpath = relpath
        item = next(i for i in self.manager.get_files() if i.get("relpath") == relpath)
        position = format_duration(self.resume["position"])
        self.now_label.config(
            text=_("{track}\n(press play to continue from {time})").format(
                track=safe_text(item.get("display") or item.get("name")), time=position
            )
        )
        self._show_cover(item.get("path"))

    def _save_modes(self):
        """Store shuffle, repeat and sort without touching the place."""
        if self._owns_engine():
            self._save_state(self.engine.get_position()[0])
            return
        self.saved = dict(self.saved, shuffle=self.shuffle, repeat=self.repeat, sort=self.sort)
        state.save(STATE_FILE, self.saved)

    def _save_state(self, position=None):
        data = {
            "playlist": self.manager.playlist,
            "relpath": self.current_relpath,
            "position": round(position or 0, 1),
            "shuffle": self.shuffle,
            "repeat": self.repeat,
        }
        self.saved = data
        self._last_save = time.time()
        state.save(STATE_FILE, data)

    # -- cover -------------------------------------------------------------------

    def _show_cover(self, track_path):
        if not (HAS_PIL and getattr(config, "MUSIC_SHOW_COVERS", True)):
            return
        cover = find_cover(track_path)
        if cover == self._cover_path:
            return
        self._cover_path = cover
        if not cover:
            self.cover.pack_forget()
            self._cover_image = None
            return
        size = self._cover_size

        def work():
            try:
                image = Image.open(cover)
                image.draft("RGB", (size, size))
                image = image.convert("RGB")
                image.thumbnail((size, size))
            except Exception as exc:
                log.info("No cover from %s: %s", cover, exc)
                image = None
            mainthread.post(self._cover_ready, cover, image)

        threading.Thread(target=work, name="Cover", daemon=True).start()

    def _cover_ready(self, path, image):
        if path != self._cover_path or image is None:
            return
        try:
            self._cover_image = ImageTk.PhotoImage(image)
        except Exception:
            log.exception("Could not show the cover")
            return
        self.cover.config(image=self._cover_image)
        if not self.cover.winfo_ismapped():
            self.cover.pack(before=self._now_title, pady=(0, T.SP_S))

    def _index_of(self, relpath):
        if relpath is None:
            return -1
        for index, item in enumerate(self.items):
            if item.get("relpath") == relpath:
                return index
        return -1

    def _selected_item(self):
        selection = self.listbox.curselection()
        if not selection:
            return None
        index = int(selection[0])
        if 0 <= index < len(self.items):
            return self.items[index]
        return None

    def _rebuild_playlist_menu(self):
        self.playlist_menu.delete(0, tk.END)
        separator_pending = False

        for entry in self.manager.get_playlists():
            if not entry["virtual"] and not separator_pending:
                self.playlist_menu.add_separator()
                separator_pending = True

            label = "%s  (%d)" % (entry["label"], entry["count"])
            if entry["key"] == PLAYLIST_FAVOURITES:
                label = "{} {}".format(T.icon("star"), label)

            self.playlist_menu.add_command(
                label=label, command=lambda key=entry["key"]: self.select_playlist(key)
            )

    def select_playlist(self, key):
        self.manager.set_playlist(key)
        self.current_index = -1
        self.search = ""
        self.search_entry.delete(0, tk.END)
        self.refresh()

    def _update_playlist_label(self):
        label = self.manager.get_playlist_label()
        count = len(self.items)
        if self.manager.playlist == PLAYLIST_FAVOURITES:
            self.playlist_var.set("%s %s  (%d)" % (T.icon("star"), label, count))
            self.btn_playlist.config(fg=T.GOLD)
        else:
            self.playlist_var.set("%s  (%d)" % (label, count))
            self.btn_playlist.config(fg=T.ACCENT)

    def _toggle_shuffle(self):
        self.shuffle = not self.shuffle
        self._paint_modes()
        self._save_modes()

    def _cycle_repeat(self):
        index = REPEAT_MODES.index(self.repeat)
        self.repeat = REPEAT_MODES[(index + 1) % len(REPEAT_MODES)]
        self._paint_modes()
        self._save_modes()

    def _paint_modes(self):
        self.btn_shuffle.set_text(_("Shuffle on") if self.shuffle else _("Shuffle off"))
        self.btn_shuffle.set_fg(T.SUCCESS if self.shuffle else T.TEXT_MUTED)
        self.btn_repeat.set_text(_(REPEAT_CAPTIONS[self.repeat]))
        self.btn_repeat.set_fg(T.TEXT_MUTED if self.repeat == "off" else T.SUCCESS)

    def _play_selected(self):
        selection = self.listbox.curselection()
        if selection:
            self.play_index(int(selection[0]))

    def play_index(self, index, start_time=0):
        if not self.items:
            return
        index %= len(self.items)
        item = self.items[index]

        # Runs on the Tk thread (the engine marshals it).
        if not self.engine.play_music(
            item["path"],
            title=safe_text(item.get("name")),
            on_finished=self._track_ended,
            start_time=start_time,
        ):
            self.now_label.config(text=_("Could not play this file"))
            return

        self.resume = None
        self._show_cover(item.get("path"))

        self.current_index = index
        self.current_relpath = item.get("relpath")
        self.listbox.selection_clear(0, tk.END)
        self.listbox.selection_set(index)
        self.listbox.see(index)
        self.now_label.config(text=safe_text(item.get("display") or item.get("name")))
        self._position = float(start_time or 0)
        self.btn_play.set_text(T.icon("pause"))
        self._save_state(start_time)

    def toggle_play(self):
        if not self._owns_engine():
            # Nothing of ours is playing (perhaps the radio is): continue
            # where the last session stopped, or start the selected track,
            # which takes the engine over.
            if self.resume is not None:
                index = self._index_of(self.resume["relpath"])
                if index >= 0:
                    self.play_index(index, start_time=self.resume["position"])
                    return
            if self.items:
                selection = self.listbox.curselection()
                self.play_index(int(selection[0]) if selection else 0)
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
        if self.engine.last_failed:
            position = self._index_of(self.current_relpath)
            self._failures += 1
            if self.repeat == "one" or self._failures >= min(MAX_FAILURES, len(self.items)):
                self._give_up()
                return
            if self.repeat != "off" or position < len(self.items) - 1:
                self.next_track()
                return
        else:
            self._failures = 0
            elapsed, total = self.engine.last_end
            # The song before the failures may have broken off too.
            self._broke_off = (
                (self.current_relpath, elapsed) if total - elapsed > BROKE_OFF_SEC else None
            )
        if self.repeat == "one" and self.current_relpath:
            index = self._index_of(self.current_relpath)
            if index >= 0:
                self.play_index(index)
                return
        current = self._index_of(self.current_relpath)
        if self.repeat == "off" and not self.shuffle and current >= len(self.items) - 1:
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
        self.now_label.config(text=_("Could not play the music. Is its disk connected?"))

    def next_track(self):
        if not self.items:
            self.stop()
            return
        self.current_index = self._index_of(self.current_relpath)
        if self.shuffle and len(self.items) > 1:
            index = self.current_index
            for _attempt in range(10):
                index = random.randint(0, len(self.items) - 1)
                if index != self.current_index:
                    break
        else:
            index = self.current_index + 1
        self.play_index(index)

    def previous_track(self):
        if self.items:
            current = self._index_of(self.current_relpath)
            self.play_index(current - 1 if current >= 0 else 0)

    def _toggle_favorite(self):
        item = self._selected_item()
        if item is None:
            return
        position = int(self.listbox.curselection()[0])
        try:
            # By path: the row number is a position in the filtered list,
            # which is not the manager's list once a search is typed.
            self.manager.toggle_favorite(item["relpath"])
            self._rebuild_playlist_menu()
            self.refresh()
            # Unstarring inside the favourites list removes the row, so keep
            # the highlight on whatever moved up into its place.
            if self.listbox.size():
                target = min(position, self.listbox.size() - 1)
                self.listbox.selection_clear(0, tk.END)
                self.listbox.selection_set(target)
                self.listbox.see(target)
        except Exception:
            log.exception("Could not toggle favourite")

    def _delete_selected(self):
        item = self._selected_item()
        if item is None:
            return
        if messagebox.askyesno(
            _("Delete track"),
            _("Delete permanently?\n\n{name}").format(name=safe_text(item.get("display"))),
        ):
            try:
                if item.get("relpath") == self.current_relpath:
                    self.stop()
                if self.manager.delete_file(item["relpath"]):
                    self._rebuild_playlist_menu()
                    self.refresh()
                else:
                    messagebox.showerror(_("Delete track"), _("Could not delete this file."))
            except Exception:
                log.exception("Could not delete track")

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
