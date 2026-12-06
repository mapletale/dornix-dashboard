# -*- coding: utf-8 -*-
"""Library listing, watch progress and continue-watching logic."""

from __future__ import absolute_import, division, print_function, unicode_literals

import os

from dornix_dashboard import config
from dornix_dashboard.core import database
from dornix_dashboard.core.database import ALL_SEASONS, DatabaseManager
from dornix_dashboard.core.episode_names import format_episode_label
from dornix_dashboard.core.compat import to_text
from dornix_dashboard.core.utils import get_logger, probe_duration
from dornix_dashboard.core.video_common import find_image, norm_path, to_native
from dornix_dashboard.core.video_scanner import VideoScanner

log = get_logger("VideoManager")


class VideoManager(object):
    def __init__(self):
        root = to_native(config.VIDEO_DIR)
        self.path_movies = to_native(
            getattr(config, "MOVIES_DIR", None) or os.path.join(root, config.MOVIES_SUBDIR)
        )
        self.path_series = to_native(
            getattr(config, "SERIES_DIR", None) or os.path.join(root, config.SERIES_SUBDIR)
        )

        # Media folders are never created here: on a network share that is
        # not mounted yet, that would make empty folders on the local disk.
        for path in (self.path_movies, self.path_series):
            if not os.path.isdir(path):
                log.warning(
                    "Media folder not found: %s (set VIDEO_DIR, "
                    "MOVIES_DIR or SERIES_DIR in your settings)",
                    path,
                )

        self.db = DatabaseManager()
        # Series poster lookups list a folder on the media share. Cached,
        # because they used to run for every series on every refresh, on
        # the interface thread.
        self._poster_cache = {}
        # Film and series lists by query, with the database revision they
        # were read at: switching tabs no longer re-reads the whole library.
        self._lists = {}
        self.scanner = VideoScanner(self.db, self.path_movies, self.path_series)

        try:
            self.scanner.backfill_show_keys()
        except Exception:
            log.exception("show_key backfill failed at startup")

    def scan_library(self):
        result = self.scanner.scan()
        self._poster_cache = {}
        self._lists = {}
        return result

    # -- progress ----------------------------------------------------------

    def toggle_watched(self, path, current_state):
        return self.db.toggle_watched(norm_path(path), current_state)

    def mark_watched_directly(self, path):
        """Used when libvlc confirms the file reached its end."""
        self.db.set_watched(norm_path(path), True)

    def get_current_progress(self, path):
        """Read progress straight from the database.

        Called immediately before playback because the dictionary held by
        the UI may predate the last stop and would resume from the wrong
        position.
        """
        path = norm_path(path)
        conn = self.db.get_conn()
        try:
            row = conn.execute(
                "SELECT watched, resume_time FROM videos WHERE path=?", (path,)
            ).fetchone()
        finally:
            conn.close()
        if not row:
            log.warning("No database row for %r", path)
            return False, 0
        return bool(row["watched"]), row["resume_time"] or 0

    def mark_started(self, item, start_time=0):
        """Record playback immediately, not on stop.

        If the player dies unexpectedly nothing else would ever write, and
        the title would never appear in Continue Watching.
        """
        if item.get("type") != "file" or item.get("watched"):
            return
        self.db.mark_started(norm_path(item["path"]))

    # -- audio and subtitle choice -------------------------------------------

    @staticmethod
    def track_key(item):
        """Episodes of one series share their choice; a film keeps its own."""
        if item.get("category") == "Soap" and item.get("show_key"):
            return "show:" + to_text(item["show_key"])
        return "file:" + to_text(norm_path(item.get("path") or ""))

    def get_track_prefs(self, item):
        if not getattr(config, "VIDEO_REMEMBER_TRACKS", True):
            return None
        try:
            return self.db.get_track_prefs(self.track_key(item))
        except Exception:
            log.exception("Could not read the track choice")
            return None

    def remember_track(self, item, kind, name):
        if not getattr(config, "VIDEO_REMEMBER_TRACKS", True):
            return
        try:
            self.db.set_track_pref(self.track_key(item), kind, name)
        except Exception:
            log.exception("Could not save the track choice")

    def save_progress(self, path, seconds):
        self.db.update_progress(norm_path(path), seconds)

    def finish_playback(self, item, elapsed_sec, player_duration=None):
        """Decide between 'watched' and 'resume here'. Returns (watched, resume)."""
        path = norm_path(item["path"])
        previous = (item.get("watched", False), item.get("resume_time", 0))

        if elapsed_sec is None:
            return previous
        if elapsed_sec < config.MIN_MEANINGFUL_WATCH_SEC:
            return previous

        total = self._duration_for(item, path, player_duration)
        if total:
            remaining = total - elapsed_sec
            if remaining <= config.AUTO_WATCHED_REMAINING_SEC:
                self.db.set_watched(path, True)
                return True, 0
        else:
            log.warning(
                "Duration unknown for %s. Without ffprobe the app "
                "cannot detect a finished file, so auto-marking and "
                "series auto-advance will not trigger. Install "
                "ffmpeg, or use the Watched button.",
                path,
            )

        self.db.update_progress(path, elapsed_sec)
        return False, int(elapsed_sec)

    def _duration_for(self, item, path, player_duration=None):
        cached = (item.get("meta") or {}).get("duration_sec")
        if cached:
            return cached

        # libvlc already knows the length of what it just played; asking it
        # avoids an ffprobe on the interface thread.
        if player_duration:
            try:
                self.db.set_duration(path, player_duration)
            except Exception:
                log.exception("Could not cache duration for %s", path)
            return player_duration

        probed = probe_duration(path)
        if probed:
            try:
                self.db.set_duration(path, probed)
            except Exception:
                log.exception("Could not cache duration for %s", path)
            return probed

        try:
            runtime = int((item.get("meta") or {}).get("runtime") or 0)
            if runtime > 0:
                return runtime * 60
        except (TypeError, ValueError):
            pass
        return None

    def get_next_episode(self, item):
        if item.get("category") != "Soap":
            return None
        path = norm_path(item["path"])
        show_key = item.get("subtitle") or self.db.get_show_key_for_path(path)
        if not show_key:
            log.warning("No show_key for %s; cannot auto-advance", path)
            return None
        row = self.db.get_next_episode(show_key, path)
        return self._row_to_item(row) if row else None

    # -- deletion ----------------------------------------------------------

    def delete_video(self, path):
        """Delete a file and its row. Returns (ok, error_message).

        The containment check is what keeps a bad path from deleting
        something outside the library; paths are compared after resolving
        symlinks, and the trailing separator stops '/Videos_backup' from
        matching '/Videos'.
        """
        path = norm_path(path)
        if not path:
            return False, "Empty path"

        try:
            real_file = os.path.realpath(path)
            roots = [
                os.path.join(os.path.realpath(self.path_movies), ""),
                os.path.join(os.path.realpath(self.path_series), ""),
            ]

            if not any(real_file.startswith(root) for root in roots):
                log.error("Refusing to delete %s: outside the media library", path)
                return False, "File is outside the media library"

            if not os.path.exists(real_file):
                self.db.delete_by_path(path)
                return True, None

            os.remove(real_file)
            self.db.delete_by_path(path)
            log.info("Deleted %s", path)
            self._cleanup_empty_folder(os.path.dirname(real_file))
            return True, None
        except EnvironmentError as exc:
            log.exception("Delete failed for %s", path)
            return False, 'Could not delete: {}'.format(exc)
        except Exception as exc:
            log.exception("Unexpected delete failure for %s", path)
            return False, 'Error: {}'.format(exc)

    def _cleanup_empty_folder(self, folder):
        """Remove a film folder left holding only artwork and metadata."""
        try:
            real = os.path.realpath(folder)
            protected = [os.path.realpath(self.path_movies), os.path.realpath(self.path_series)]
            if real in protected:
                return
            if not any(real.startswith(os.path.join(p, "")) for p in protected):
                return

            leftovers = os.listdir(real)
            for name in leftovers:
                if name.lower().endswith(config.VIDEO_EXTENSIONS):
                    return

            disposable = tuple(list(config.IMAGE_EXTENSIONS) + ['.json', '.nfo', '.txt', '.srt'])
            for name in leftovers:
                if not name.lower().endswith(disposable):
                    return

            for name in leftovers:
                os.remove(os.path.join(real, name))
            os.rmdir(real)
            log.info("Removed empty folder %s", real)
        except Exception:
            log.debug("Could not tidy folder %s", folder)

    # -- listing -----------------------------------------------------------

    def _cached(self, key, load):
        """load() once per database revision; callers get their own copies."""
        current = database.revision()
        entry = self._lists.get(key)
        if entry is None or entry[0] != current:
            entry = (current, load())
            self._lists[key] = entry
        return [dict(item) for item in entry[1]]

    def list_category(self, category, genre=None, sort="default", watch_filter="all"):
        if category == "Movies":
            return self._cached(
                ("Movies", genre, sort, watch_filter),
                lambda: [
                    self._row_to_item(row)
                    for row in self.db.get_videos(
                        "Movies", genre, sort=sort, watch_filter=watch_filter
                    )
                ],
            )
        return self.list_series(sort=sort, watch_filter=watch_filter)

    def list_series(self, sort="default", watch_filter="all"):
        """One card per series, standing in for its episodes in the grid."""
        return self._cached(
            ("Series", sort, watch_filter), lambda: self._load_series(sort, watch_filter)
        )

    def _load_series(self, sort, watch_filter):
        items = []
        for row in self.db.get_series():
            total = row["total"] or 0
            watched = row["watched"] or 0
            started = row.get("started") or 0

            if watch_filter == "unwatched" and watched >= total:
                continue
            if watch_filter == "watched" and watched < total:
                continue
            # Begun but not finished: some episodes watched, or one
            # part-way through (the first episode counts too).
            if watch_filter == "in_progress" and not (
                watched < total and (watched > 0 or started > 0)
            ):
                continue

            name = to_text(row["show_key"])

            # The series folder's own artwork wins over anything found
            # beside the episodes: a season poster is not the series cover.
            image = self._show_poster(name) or row["image_path"]
            items.append(
                {
                    "name": name,
                    "path": 'series:{}'.format(name),
                    "play_path": None,
                    "type": "series",
                    "title": name,
                    "subtitle": "",
                    "category": "Soap",
                    "image": image,
                    "watched": total > 0 and watched >= total,
                    "resume_time": 0,
                    "show_key": name,
                    "episode_total": total,
                    "episode_watched": watched,
                    "last_played": row["last_played"] or 0,
                    "added_at": row["added_at"] or 0,
                    "_badge": "%d/%d" % (watched, total),
                    "meta": {},
                }
            )

        if sort in ("title", "year", "rating"):
            items.sort(key=lambda item: item["name"].lower())
        elif sort == "added":
            items.sort(key=lambda item: item["added_at"], reverse=True)
        else:
            # Series with something in flight first, then most recent.
            items.sort(
                key=lambda item: (item["watched"], -item["last_played"], item["name"].lower())
            )
        return items

    def list_episodes(self, show_key, season=ALL_SEASONS):
        return [self._row_to_item(row) for row in self.db.get_episodes(show_key, season)]

    def get_seasons(self, show_key):
        return self.db.get_seasons(show_key)

    def list_episodes_all(self, show_key):
        return self.list_episodes(show_key, ALL_SEASONS)

    def mark_season(self, show_key, season, watched):
        paths = [row["path"] for row in self.db.get_episodes(show_key, season)]
        return self.db.set_watched_bulk(paths, watched)

    def episode_display_name(self, item):
        """'S01E02 - Title' for the detail panel and now-playing chip."""
        label = format_episode_label(item.get("season"), item.get("episode"))
        title = item.get("episode_title")
        if label and title:
            return '{} - {}'.format(label, title)
        return label or title or item.get("name") or ""

    def _row_to_item(self, row):
        row = dict(row)

        def text(value):
            return to_text(value) if value else ""

        display = text(row.get("title")) or text(row.get("filename")) or "Unknown"
        show_key = text(row.get("show_key")) if row.get("show_key") else ""

        image = row.get("image_path")
        if not image and row.get("category") == "Soap":
            image = self._show_poster(show_key)

        return {
            "name": display,
            "path": row["path"],
            "play_path": row["path"],
            "type": "file",
            "title": display,
            "subtitle": show_key,
            "category": row.get("category"),
            "image": image,
            "watched": bool(row.get("watched")),
            "resume_time": row.get("resume_time") or 0,
            # Episode details travel with every item, so "Continue" and
            # auto-advance can say "S01E02 - Title" instead of a file name.
            "season": row.get("season"),
            "episode": row.get("episode"),
            "episode_title": text(row.get("episode_title")) or None,
            "meta": {
                "title": display,
                "overview": text(row.get("overview")),
                "year": text(row.get("year")),
                "runtime": row.get("runtime"),
                "rating": row.get("rating"),
                "genres": text(row.get("genres")),
                "director": text(row.get("director")),
                "actors": text(row.get("actors")),
                "duration_sec": row.get("duration_sec"),
            },
        }

    def _show_poster(self, show_key):
        if not show_key:
            return None
        if show_key in self._poster_cache:
            return self._poster_cache[show_key]
        try:
            image = find_image(os.path.join(self.path_series, to_native(show_key)))
        except Exception:
            image = None
        self._poster_cache[show_key] = image
        return image

    def get_continue_watching(self, limit=None):
        limit = limit or config.CONTINUE_WATCHING_LIMIT
        return [self._row_to_item(r) for r in self.db.get_continue_watching(limit=limit)]

    def get_genres(self, category):
        return self.db.get_all_genres(category)
