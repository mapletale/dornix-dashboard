# -*- coding: utf-8 -*-
"""Walks the media folders and syncs them into the database."""

from __future__ import absolute_import, division, print_function, unicode_literals

import os

from dornix_dashboard import config
from dornix_dashboard.core.compat import walk
from dornix_dashboard.core.episode_names import parse_episode, season_from_path
from dornix_dashboard.core.utils import get_logger, has_ffprobe, probe_duration
from dornix_dashboard.core.video_common import (
    find_first_video,
    find_image,
    norm_path,
    parse_metadata,
    safe_decode,
    to_native,
    to_utf8,
)

log = get_logger("VideoScanner")

WRITE_BATCH = 50


def _walk(top, follow_links, unreadable):
    """A walk that skips hidden folders and cannot loop on symlinks.

    Hidden folders are pruned from the walk itself; the old code skipped
    only the hidden folder, then walked straight into its children
    (.Trash/..., .@__thumb/...). With follow_links a symlink back up the
    tree used to recurse forever. Folders that cannot be listed are added
    to `unreadable`: their files are unknown, not gone.
    """
    visited = set()
    for root, dirs, files in walk(
        top, followlinks=follow_links, onerror=lambda folder, _exc: unreadable.append(folder)
    ):
        try:
            real = os.path.realpath(root)
        except Exception:
            real = root
        if real in visited:
            dirs[:] = []
            continue
        visited.add(real)
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        yield root, dirs, files


class VideoScanner(object):
    def __init__(self, db, path_movies, path_series):
        self.db = db
        self.path_movies = path_movies
        self.path_series = path_series
        # Folders the current scan could not list.
        self.unreadable = []

    def scan(self):
        log.info("Scanning library")

        # Rows written by older versions predate some columns and their
        # files have not changed, so an incremental scan never revisits
        # them. These passes fill the gaps.
        for backfill in (
            self.backfill_show_keys,
            self.backfill_durations,
            self.backfill_episode_info,
            self.backfill_added_at,
        ):
            try:
                backfill()
            except Exception:
                log.exception("Backfill failed")

        known = self.db.get_existing_paths()
        self.unreadable = []

        # Walking the folders and running ffprobe happens with no database
        # transaction open. The old scan held one write transaction for the
        # whole walk, so any click in the interface (Watched, play, the
        # progress checkpoint) waited and then failed with "database is
        # locked", and the watch position was lost.
        movie_rows, seen_movies = self._scan_movies(known)
        series_rows, seen_series = self._scan_series(known)

        removed = 0
        written = 0
        conn = self.db.get_conn()
        try:
            rows = movie_rows + series_rows
            for start in range(0, len(rows), WRITE_BATCH):
                with conn:
                    for meta in rows[start : start + WRITE_BATCH]:
                        self.db.upsert_video(meta, conn=conn)
                        written += 1
            with conn:
                removed += self._remove_missing(conn, "Movies", self.path_movies, seen_movies)
                removed += self._remove_missing(conn, "Soap", self.path_series, seen_series)
        except Exception:
            log.exception("Scan failed")
        finally:
            conn.close()

        log.info(
            "Scan complete: %d film(s), %d episode(s) updated, %d removed",
            len(movie_rows),
            len(series_rows),
            removed,
        )
        return written, removed

    def backfill_show_keys(self):
        conn = self.db.get_conn()
        fixed = 0
        try:
            rows = conn.execute("""
                SELECT path FROM videos
                WHERE category='Soap' AND (show_key IS NULL OR show_key = '')
            """).fetchall()
            if not rows:
                return 0
            with conn:
                for row in rows:
                    show_key = self._derive_show_key(row["path"])
                    if show_key:
                        conn.execute(
                            "UPDATE videos SET show_key=? WHERE path=?", (show_key, row["path"])
                        )
                        fixed += 1
        finally:
            conn.close()
        if fixed:
            log.info("Backfilled show_key for %d episode(s)", fixed)
        return fixed

    def backfill_durations(self):
        """Fill in missing durations via ffprobe.

        A file ffprobe cannot read is stored with duration 0, so it is not
        probed again on every scan (that used to cost one slow subprocess
        per broken file, forever). Nothing happens without ffprobe.
        """
        if not has_ffprobe():
            return 0
        conn = self.db.get_conn()
        fixed = 0
        try:
            rows = conn.execute("""
                SELECT path FROM videos
                WHERE duration_sec IS NULL AND category IN ('Movies', 'Soap')
            """).fetchall()
            conn.close()
            conn = None
            # A file that is not there now (a share not mounted yet) is
            # left for the next scan rather than marked unreadable.
            results = [
                (probe_duration(row["path"]) or 0, row["path"])
                for row in rows
                if os.path.isfile(row["path"])
            ]
            if results:
                conn = self.db.get_conn()
                with conn:
                    conn.executemany("UPDATE videos SET duration_sec=? WHERE path=?", results)
                fixed = len([r for r in results if r[0]])
        finally:
            if conn is not None:
                conn.close()
        if fixed:
            log.info("Backfilled duration for %d file(s)", fixed)
        return fixed

    def backfill_episode_info(self):
        """Fill season, episode and title for rows scanned before these
        columns existed. Their files have not changed, so an incremental
        scan would never revisit them."""
        conn = self.db.get_conn()
        fixed = 0
        try:
            rows = conn.execute("""
                SELECT path, filename FROM videos
                WHERE category = 'Soap' AND season IS NULL AND episode IS NULL
            """).fetchall()
            if not rows:
                return 0
            with conn:
                for row in rows:
                    info = parse_episode(safe_decode(row["filename"] or ""))
                    season = info["season"]
                    if season is None:
                        season = season_from_path(row["path"], self.path_series)
                    if season is None and info["episode"] is None:
                        continue
                    conn.execute(
                        "UPDATE videos SET season=?, episode=?, episode_title=? WHERE path=?",
                        (
                            season,
                            info["episode"],
                            to_utf8(info["title"]) if info["title"] else None,
                            row["path"],
                        ),
                    )
                    fixed += 1
        finally:
            conn.close()
        if fixed:
            log.info("Backfilled episode details for %d file(s)", fixed)
        return fixed

    def backfill_added_at(self):
        """Seed added_at from mtime for rows predating the column."""
        conn = self.db.get_conn()
        try:
            with conn:
                cursor = conn.execute("UPDATE videos SET added_at = mtime WHERE added_at IS NULL")
                return cursor.rowcount
        finally:
            conn.close()

    def _derive_show_key(self, path):
        try:
            relative = os.path.relpath(path, self.path_series)
            parts = relative.split(os.sep)
            if len(parts) > 1 and parts[0]:
                return to_utf8(safe_decode(parts[0]))
        except Exception:
            pass
        return None

    @staticmethod
    def _folder_mtime(*folders):
        """The latest change of any of the folders: a file added to one."""
        latest = 0
        for folder in folders:
            try:
                latest = max(latest, os.path.getmtime(folder))
            except EnvironmentError:
                pass
        return latest

    @staticmethod
    def _duration(path, mtime, before):
        """The stored duration of an unchanged file, else ask ffprobe."""
        if before and before[0] == mtime and before[2] is not None:
            return before[2]
        return probe_duration(path)

    def _scan_movies(self, known):
        """Return (rows to write, paths seen). Touches no database."""
        rows = []
        seen = set()
        if not os.path.exists(self.path_movies):
            return rows, seen

        top = os.path.abspath(self.path_movies)
        for root, _dirs, files in _walk(self.path_movies, True, self.unreadable):
            if os.path.abspath(root) == top:
                continue

            video = find_first_video(root, files)
            if not video:
                continue
            video = norm_path(video)
            # Record before the mtime check: an unchanged file is still
            # present and must not be counted as deleted.
            seen.add(video)

            try:
                mtime = os.path.getmtime(video)
            except Exception:
                continue
            folder_mtime = self._folder_mtime(root)
            before = known.get(video)
            if before and before[:2] == (mtime, folder_mtime):
                continue

            meta = parse_metadata(root, files)
            folder_name = safe_decode(os.path.basename(root))
            image = find_image(root, files)
            rows.append(
                {
                    "path": to_utf8(video),
                    "filename": to_utf8(folder_name),
                    "category": "Movies",
                    "title": to_utf8(meta["title"] or folder_name),
                    "overview": to_utf8(meta["overview"]),
                    "year": to_utf8(meta["year"]),
                    "runtime": meta["runtime"],
                    "genres": to_utf8(meta["genres"]),
                    "rating": meta["rating"],
                    "director": to_utf8(meta["director"]),
                    "actors": to_utf8(meta["actors"]),
                    "image_path": to_utf8(image) if image else None,
                    "show_key": None,
                    "duration_sec": self._duration(video, mtime, before),
                    "added_at": mtime,
                    "folder_mtime": folder_mtime,
                    "mtime": mtime,
                }
            )
        return rows, seen

    def _scan_series(self, known):
        """Return (rows to write, paths seen). Touches no database."""
        rows = []
        seen = set()
        if not os.path.exists(self.path_series):
            return rows, seen

        folder_cache = {}
        for root, _dirs, files in _walk(self.path_series, False, self.unreadable):
            folder_mtime = None
            for name in sorted(files):
                if name.startswith("."):
                    continue
                if not name.lower().endswith(config.VIDEO_EXTENSIONS):
                    continue
                full = norm_path(os.path.join(root, name))
                seen.add(full)

                try:
                    mtime = os.path.getmtime(full)
                except Exception:
                    continue
                if folder_mtime is None:
                    folder_mtime = self._folder_mtime(root, self._show_folder(root))
                before = known.get(full)
                if before and before[:2] == (mtime, folder_mtime):
                    continue

                folder = os.path.dirname(full)
                if folder not in folder_cache:
                    folder_cache[folder] = (parse_metadata(folder), find_image(folder))
                meta, image = folder_cache[folder]
                display = safe_decode(name)

                # Episode metadata comes from the filename, with the season
                # falling back to the folder for "Series/Season 2/ep.mkv".
                episode_info = parse_episode(display)
                season = episode_info["season"]
                if season is None:
                    season = season_from_path(full, self.path_series)

                show_key = None
                try:
                    parts = os.path.relpath(full, self.path_series).split(os.sep)
                    if len(parts) > 1 and parts[0]:
                        show_key = safe_decode(parts[0])
                except Exception:
                    pass

                if not image and show_key:
                    image = find_image(os.path.join(self.path_series, to_native(show_key)))

                rows.append(
                    {
                        "path": to_utf8(full),
                        "filename": to_utf8(display),
                        "category": "Soap",
                        "title": to_utf8(meta["title"] or display),
                        "overview": to_utf8(meta["overview"]),
                        "year": to_utf8(meta["year"]),
                        "runtime": meta["runtime"],
                        "genres": to_utf8(meta["genres"]),
                        "rating": meta["rating"],
                        "director": to_utf8(meta["director"]),
                        "actors": to_utf8(meta["actors"]),
                        "image_path": to_utf8(image) if image else None,
                        "show_key": to_utf8(show_key) if show_key else None,
                        "duration_sec": self._duration(full, mtime, before),
                        "season": season,
                        "episode": episode_info["episode"],
                        "episode_title": (
                            to_utf8(episode_info["title"]) if episode_info["title"] else None
                        ),
                        "added_at": mtime,
                        "folder_mtime": folder_mtime,
                        "mtime": mtime,
                    }
                )
        return rows, seen

    def _show_folder(self, folder):
        """The series' own folder (it holds the poster) for one inside it."""
        first = os.path.relpath(folder, self.path_series).split(os.sep)[0]
        return self.path_series if first in ("", ".", "..") else os.path.join(self.path_series, first)

    def _remove_missing(self, conn, category, root_path, seen):
        """Drop rows whose files are gone, with guards against false alarms.

        A disconnected network share looks identical to "everything was
        deleted", so we refuse to act when the root is unreachable, when the
        scan found nothing at all, or when the missing share exceeds
        SCAN_MAX_MISSING_FRACTION.
        """
        if not os.path.exists(root_path):
            log.warning("%s is unreachable; skipping cleanup for %s", root_path, category)
            return 0

        db_paths = [
            row["path"]
            for row in conn.execute(
                "SELECT path FROM videos WHERE category=?", (category,)
            ).fetchall()
        ]
        if not db_paths:
            return 0

        # One folder with a read error is not a deletion either.
        unknown = tuple(os.path.join(norm_path(folder), "") for folder in self.unreadable)
        if unknown:
            log.warning("Could not read %s; keeping what is on record", ", ".join(unknown))
        missing = [p for p in db_paths if p not in seen and not p.startswith(unknown)]
        if not missing:
            return 0

        if not seen:
            log.warning(
                "Scan of %s found no files at all while %d are on "
                "record; refusing to delete anything",
                category,
                len(db_paths),
            )
            return 0

        fraction = float(len(missing)) / len(db_paths)
        if fraction > config.SCAN_MAX_MISSING_FRACTION:
            log.warning(
                "%d of %d %s entries (%.0f%%) appear gone in one "
                "scan; that looks like a storage problem rather than "
                "a deletion, so nothing was removed",
                len(missing),
                len(db_paths),
                category,
                fraction * 100,
            )
            return 0

        for path in missing:
            conn.execute("DELETE FROM videos WHERE path=?", (path,))
            log.info("Removed missing file from library: %s", path)
        return len(missing)
