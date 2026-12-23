# -*- coding: utf-8 -*-
"""SQLite layer. The single source of truth for library and watch state."""

from __future__ import absolute_import, division, print_function, unicode_literals

import os
import sqlite3
import tempfile
import time

from dornix_dashboard import config
from dornix_dashboard.core.utils import get_logger
from dornix_dashboard.core.compat import replace_file, to_text, string_types

log = get_logger("DB")

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT UNIQUE,
    filename TEXT,
    category TEXT,
    title TEXT,
    overview TEXT,
    year TEXT,
    runtime INTEGER,
    genres TEXT,
    rating REAL,
    image_path TEXT,
    watched BOOLEAN DEFAULT 0,
    mtime REAL DEFAULT 0
);
"""

MIGRATIONS = [
    ("director", "TEXT"),
    ("actors", "TEXT"),
    ("resume_time", "INTEGER DEFAULT 0"),
    ("last_played", "REAL DEFAULT 0"),
    ("show_key", "TEXT"),
    ("duration_sec", "REAL"),
    ("season", "INTEGER"),
    ("episode", "INTEGER"),
    ("episode_title", "TEXT"),
    ("added_at", "REAL"),
    # When the folder last changed (a poster or a description was added),
    # as seen by the scan that wrote the row.
    ("folder_mtime", "REAL"),
]

INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_cat ON videos (category);",
    "CREATE INDEX IF NOT EXISTS idx_watched ON videos (watched);",
    "CREATE INDEX IF NOT EXISTS idx_last_played ON videos (last_played);",
    "CREATE INDEX IF NOT EXISTS idx_show_key ON videos (show_key);",
    "CREATE INDEX IF NOT EXISTS idx_season ON videos (show_key, season, episode);",
]


# The audio and subtitle track chosen for a series (key "show:<show_key>")
# or a film ("file:<path>"), by name, so the next episode opens with the
# same dubbing and subtitles. An empty subtitle means "off" was chosen;
# NULL means no choice was made.
TRACK_PREFS_SCHEMA = """
CREATE TABLE IF NOT EXISTS track_prefs (
    key TEXT PRIMARY KEY,
    audio TEXT,
    subtitle TEXT,
    updated REAL
);
"""

# Passed as `season` to mean "every season". None is a real value: the
# episodes whose season could not be worked out ("Other").
ALL_SEASONS = "__all__"

# Episode order everywhere: season, then episode number, then path. The old
# auto-advance used plain path order, where "Episode 10" sorts before
# "Episode 2" and "Season 10" before "Season 2".
EPISODE_ORDER = "season IS NULL, season ASC, episode IS NULL, episode ASC, path ASC"


# Bumped by every commit, from any thread: lists read from the database
# can be kept until it changes (see VideoManager.list_category).
_REVISION = [0]


def revision():
    return _REVISION[0]


def _changed():
    _REVISION[0] += 1


class _TrackedConnection(object):
    """An sqlite3 connection that bumps the revision when it writes.

    Bumped when a write statement runs and again when it is committed, so
    a list read in between (another thread) is never kept as current.
    """

    _READS = ("SELECT", "PRAGMA", "WITH", "EXPLAIN")

    def __init__(self, conn):
        object.__setattr__(self, "_conn", conn)

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def __setattr__(self, name, value):
        setattr(self._conn, name, value)

    def execute(self, sql, *args):
        if not sql.lstrip().upper().startswith(self._READS):
            _changed()
        return self._conn.execute(sql, *args)

    def executemany(self, sql, *args):
        _changed()
        return self._conn.executemany(sql, *args)

    def commit(self):
        self._conn.commit()
        _changed()

    def __enter__(self):
        self._conn.__enter__()
        return self

    def __exit__(self, *exc):
        try:
            return self._conn.__exit__(*exc)
        finally:
            _changed()


def _seed_threshold():
    return int(getattr(config, "PROGRESS_SEED_THRESHOLD_SEC", 15))


class Row(tuple):
    """sqlite3.Row that also takes unicode column names.

    Python 2's sqlite3.Row only accepts byte strings as keys, and every
    literal in this code base is unicode.
    """

    def __new__(cls, cursor, values):
        row = tuple.__new__(cls, values)
        row._names = [to_text(column[0]) for column in cursor.description]
        return row

    def __getitem__(self, key):
        if isinstance(key, string_types):
            try:
                return tuple.__getitem__(self, self._names.index(to_text(key)))
            except ValueError:
                raise IndexError("No item with that key")
        return tuple.__getitem__(self, key)

    def keys(self):
        return list(self._names)


class DatabaseManager(object):
    def __init__(self, db_path=None):
        self.db_path = db_path or config.DATABASE_FILE
        self._open()

    def _open(self):
        """Prepare the library file, whatever state it is in.

        Radio, timers and recipes do not need the library: a damaged file
        (a power cut, a dying disk) is set aside and a new one started, and
        where no file can be written at all a temporary one is used.
        """
        try:
            self._init_db()
            return
        except sqlite3.DatabaseError as exc:
            # OperationalError: locked, read-only, disk full - the file is
            # fine. Except this one, about a header full of rubbish.
            damaged = not isinstance(exc, sqlite3.OperationalError) or (
                "unsupported file format" in to_text(exc)
            )
            log.error("Cannot use the library %s: %s", self.db_path, to_text(exc))
            if damaged and self._set_aside():
                try:
                    self._init_db()
                    return
                except sqlite3.DatabaseError as again:
                    log.error("Cannot start a new library: %s", to_text(again))
        folder = to_text(tempfile.mkdtemp(prefix=str("dornix-dashboard-")))
        self.db_path = os.path.join(folder, "library.db")
        log.error("Watch progress will not be kept: using %s", self.db_path)
        self._init_db()

    def _set_aside(self):
        """Rename the damaged file (and SQLite's side files) to .broken."""
        try:
            for suffix in ("-wal", "-shm", ""):
                name = self.db_path + suffix
                if os.path.exists(name):
                    replace_file(name, self.db_path + ".broken" + suffix)
            log.warning("Kept the damaged library as %s.broken", self.db_path)
            return True
        except EnvironmentError as exc:
            log.error("Could not set the damaged library aside: %s", to_text(exc))
            return False

    def get_conn(self):
        # A scan in the background and a click in the interface can write at
        # the same moment; wait for the other writer instead of failing at
        # once with "database is locked".
        conn = sqlite3.connect(self.db_path, timeout=20)
        # Text comes back as unicode; a stray non-UTF-8 byte in an old row
        # becomes U+FFFD instead of failing the whole query.
        conn.text_factory = lambda data: data.decode("utf-8", "replace")
        conn.row_factory = Row
        return _TrackedConnection(conn)

    def _init_db(self):
        conn = self.get_conn()
        try:
            self._prepare(conn)
        finally:
            conn.close()

    def _prepare(self, conn):
        result = conn.execute("PRAGMA quick_check(1)").fetchone()
        if result and to_text(result[0]).lower() != "ok":
            raise sqlite3.DatabaseError(result[0])
        try:
            # WAL lets the interface read while a scan writes. Needs SQLite
            # 3.7 (2010); older libraries just keep the default journal.
            conn.execute("PRAGMA journal_mode=WAL")
        except sqlite3.DatabaseError:
            log.info("SQLite without WAL support; using the default journal")
        with conn:
            conn.execute(SCHEMA)
            for column, coltype in MIGRATIONS:
                try:
                    conn.execute('ALTER TABLE videos ADD COLUMN {} {}'.format(column, coltype))
                except sqlite3.OperationalError:
                    pass  # already present
            for statement in INDEXES:
                conn.execute(statement)
            conn.execute(TRACK_PREFS_SCHEMA)

    def get_existing_paths(self):
        """{path: (file mtime, folder mtime, duration)} as last scanned."""
        conn = self.get_conn()
        try:
            rows = conn.execute("SELECT path, mtime, folder_mtime, duration_sec FROM videos")
            return dict(
                (row["path"], (row["mtime"], row["folder_mtime"], row["duration_sec"]))
                for row in rows
            )
        finally:
            conn.close()

    def upsert_video(self, meta, conn=None):
        should_close = conn is None
        if should_close:
            conn = self.get_conn()

        meta = dict(meta)
        for field in ("show_key", "duration_sec", "season", "episode", "episode_title", "added_at", "folder_mtime"):
            meta.setdefault(field, None)

        try:
            cursor = conn.execute(
                """
                UPDATE videos SET
                    filename=:filename, category=:category, title=:title,
                    overview=:overview, year=:year, runtime=:runtime,
                    genres=:genres, rating=:rating, image_path=:image_path,
                    director=:director, actors=:actors, show_key=:show_key,
                    duration_sec=:duration_sec, season=:season,
                    episode=:episode, episode_title=:episode_title,
                    folder_mtime=:folder_mtime, mtime=:mtime
                WHERE path=:path
            """,
                meta,
            )

            if cursor.rowcount == 0:
                conn.execute(
                    """
                    INSERT INTO videos (
                        path, filename, category, title, overview, year,
                        runtime, genres, rating, image_path, director, actors,
                        show_key, duration_sec, season, episode,
                        episode_title, added_at, watched, resume_time,
                        last_played, folder_mtime, mtime
                    ) VALUES (
                        :path, :filename, :category, :title, :overview, :year,
                        :runtime, :genres, :rating, :image_path, :director,
                        :actors, :show_key, :duration_sec, :season, :episode,
                        :episode_title, :added_at, 0, 0, 0, :folder_mtime, :mtime
                    )
                """,
                    meta,
                )

            if should_close:
                conn.commit()
        except Exception:
            log.exception("Upsert failed for %s", meta.get("path"))
            if should_close:
                conn.rollback()
        finally:
            if should_close:
                conn.close()

    def delete_by_path(self, path):
        conn = self.get_conn()
        with conn:
            conn.execute("DELETE FROM videos WHERE path = ?", (path,))
        conn.close()

    SORT_ORDERS = {
        # Unwatched first, in-progress ahead of untouched, then most recent.
        "default": "watched ASC, (resume_time > 0) DESC, last_played DESC, title ASC",
        "added": "added_at DESC, mtime DESC, title ASC",
        "title": "title ASC",
        "year": "year DESC, title ASC",
        "rating": "rating DESC, title ASC",
    }

    def get_videos(self, category, genre_filter=None, sort="default", watch_filter="all"):
        conn = self.get_conn()
        sql = "SELECT * FROM videos WHERE category = ?"
        params = [category]

        if genre_filter:
            # Genres are stored as "Drama, Comedy"; pad both sides so that
            # "Drama" does not also match "Melodrama".
            sql += " AND (', ' || genres || ',') LIKE ?"
            params.append("%, " + genre_filter + ",%")

        if watch_filter == "unwatched":
            sql += " AND watched = 0"
        elif watch_filter == "in_progress":
            sql += " AND watched = 0 AND resume_time > 0"
        elif watch_filter == "watched":
            sql += " AND watched = 1"

        sql += " ORDER BY " + self.SORT_ORDERS.get(sort, self.SORT_ORDERS["default"])

        rows = [dict(row) for row in conn.execute(sql, params)]
        conn.close()
        return rows

    def get_series(self):
        """One row per series, with episode counts and progress."""
        conn = self.get_conn()
        rows = conn.execute(
            """
            SELECT show_key,
                   COUNT(*) AS total,
                   SUM(CASE WHEN watched = 1 THEN 1 ELSE 0 END) AS watched,
                   SUM(CASE WHEN watched = 0 AND resume_time > ?
                            THEN 1 ELSE 0 END) AS started,
                   MAX(last_played) AS last_played,
                   MAX(added_at) AS added_at,
                   MIN(image_path) AS image_path
            FROM videos
            WHERE category = 'Soap' AND show_key IS NOT NULL AND show_key != ''
            GROUP BY show_key
            ORDER BY show_key COLLATE NOCASE ASC
        """,
            (_seed_threshold(),),
        ).fetchall()
        conn.close()
        return [dict(row) for row in rows]

    def get_episodes(self, show_key, season=ALL_SEASONS):
        """Episodes of one series in viewing order.

        season=ALL_SEASONS returns every episode; season=None returns only
        those without a season number. They used to be the same thing, so
        "Mark season watched" on the "Other" tab marked the whole series.
        """
        conn = self.get_conn()
        try:
            if season == ALL_SEASONS:
                rows = conn.execute(
                    "SELECT * FROM videos WHERE category = 'Soap' "
                    "AND show_key = ? ORDER BY " + EPISODE_ORDER,
                    (show_key,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM videos WHERE category = 'Soap' "
                    "AND show_key = ? AND season IS ? ORDER BY " + EPISODE_ORDER,
                    (show_key, season),
                ).fetchall()
        finally:
            conn.close()
        return [dict(row) for row in rows]

    def get_seasons(self, show_key):
        conn = self.get_conn()
        rows = conn.execute(
            """
            SELECT season,
                   COUNT(*) AS total,
                   SUM(CASE WHEN watched = 1 THEN 1 ELSE 0 END) AS watched
            FROM videos
            WHERE category = 'Soap' AND show_key = ?
            GROUP BY season
            ORDER BY season IS NULL, season ASC
        """,
            (show_key,),
        ).fetchall()
        conn.close()
        return [dict(row) for row in rows]

    def set_watched_bulk(self, paths, watched):
        """Mark many episodes at once, for a whole season or series."""
        if not paths:
            return 0
        conn = self.get_conn()
        with conn:
            for path in paths:
                conn.execute(
                    "UPDATE videos SET watched = ?, resume_time = 0 WHERE path = ?",
                    (1 if watched else 0, path),
                )
        conn.close()
        return len(paths)

    def get_status_map(self, category):
        conn = self.get_conn()
        rows = conn.execute(
            "SELECT path, watched, resume_time, last_played, duration_sec "
            "FROM videos WHERE category=?",
            (category,),
        )
        result = {}
        for row in rows:
            result[row["path"]] = {
                "watched": bool(row["watched"]),
                "resume_time": row["resume_time"] or 0,
                "last_played": row["last_played"] or 0,
                "duration_sec": row["duration_sec"] or None,
            }
        conn.close()
        return result

    def get_all_genres(self, category):
        conn = self.get_conn()
        rows = conn.execute("SELECT DISTINCT genres FROM videos WHERE category = ?", (category,))
        genres = set()
        for row in rows:
            if row["genres"]:
                for part in row["genres"].split(","):
                    part = part.strip()
                    if part:
                        genres.add(part)
        conn.close()
        return sorted(genres)

    def update_progress(self, path, seconds):
        conn = self.get_conn()
        with conn:
            cursor = conn.execute(
                "UPDATE videos SET resume_time=?, last_played=? WHERE path=?",
                (int(seconds), time.time(), path),
            )
            self._warn_if_unmatched(cursor, "update_progress", path)
        conn.close()

    def set_watched(self, path, watched):
        conn = self.get_conn()
        with conn:
            cursor = conn.execute(
                "UPDATE videos SET watched=?, resume_time=0 WHERE path=?",
                (1 if watched else 0, path),
            )
            self._warn_if_unmatched(cursor, "set_watched", path)
        conn.close()

    def toggle_watched(self, path, current_status):
        conn = self.get_conn()
        new_status = not current_status
        with conn:
            cursor = conn.execute(
                "UPDATE videos SET watched=?, resume_time=0 WHERE path=?", (new_status, path)
            )
            self._warn_if_unmatched(cursor, "toggle_watched", path)
        conn.close()
        return new_status

    def _warn_if_unmatched(self, cursor, operation, path):
        """A no-op UPDATE is silent in SQLite, so say something.

        It almost always means the path in the database differs from the one
        the UI is using - normally an encoding or normalisation mismatch.
        """
        if cursor.rowcount == 0:
            log.warning(
                "%s matched no rows for path=%r. The stored path "
                "probably differs from this one; try rescanning the "
                "library.",
                operation,
                path,
            )

    def get_duration(self, path):
        conn = self.get_conn()
        row = conn.execute("SELECT duration_sec FROM videos WHERE path=?", (path,)).fetchone()
        conn.close()
        return row["duration_sec"] if row and row["duration_sec"] else None

    def set_duration(self, path, seconds):
        conn = self.get_conn()
        with conn:
            conn.execute("UPDATE videos SET duration_sec=? WHERE path=?", (seconds, path))
        conn.close()

    def get_show_key_for_path(self, path):
        conn = self.get_conn()
        row = conn.execute(
            "SELECT show_key FROM videos WHERE path=? AND category='Soap'", (path,)
        ).fetchone()
        conn.close()
        return row["show_key"] if row else None

    def get_next_episode(self, show_key, after_path):
        """The episode after `after_path` in season/episode order."""
        episodes = self.get_episodes(show_key)
        for index, row in enumerate(episodes):
            if row["path"] == after_path:
                if index + 1 < len(episodes):
                    return episodes[index + 1]
                return None
        log.warning("get_next_episode: %r not found in %r", after_path, show_key)
        return None

    def mark_started(self, path):
        """Record that playback began, without disturbing a saved position.

        A row that has never been played gets resume_time=1: it survives a
        crash but stays below the threshold for "Continue watching", so a
        mis-click does not put a film there. A saved position is kept, so
        "Start over" no longer throws it away and a short look does not
        move it back.
        """
        conn = self.get_conn()
        try:
            with conn:
                cursor = conn.execute(
                    "UPDATE videos SET last_played = ?, resume_time = "
                    "CASE WHEN resume_time > 0 THEN resume_time ELSE 1 END "
                    "WHERE path = ?",
                    (time.time(), path),
                )
                self._warn_if_unmatched(cursor, "mark_started", path)
        finally:
            conn.close()

    def get_continue_watching(self, limit=8):
        """Films you started, plus the next episode of recent series.

        For a series we first look for an episode actually in progress
        rather than the first unwatched one: if you skip around, the
        alphabetically-first unwatched episode is not what you were
        watching, and it looks like progress was lost.
        """
        conn = self.get_conn()
        results = []
        try:
            rows = conn.execute(
                """
                SELECT * FROM videos
                WHERE category='Movies' AND watched=0 AND resume_time>?
                ORDER BY last_played DESC LIMIT ?
            """,
                (_seed_threshold(), limit),
            )
            for row in rows:
                item = dict(row)
                item["_sort_key"] = item["last_played"] or 0
                results.append(item)

            shows = conn.execute(
                """
                SELECT show_key, MAX(last_played) AS lp FROM videos
                WHERE category='Soap' AND show_key IS NOT NULL
                      AND show_key != '' AND last_played > 0
                GROUP BY show_key ORDER BY lp DESC LIMIT ?
            """,
                (limit,),
            ).fetchall()

            for show in shows:
                episode = conn.execute(
                    """
                    SELECT * FROM videos
                    WHERE category='Soap' AND show_key=? AND watched=0
                          AND resume_time>?
                    ORDER BY last_played DESC LIMIT 1
                """,
                    (show["show_key"], _seed_threshold()),
                ).fetchone()

                if not episode:
                    episode = conn.execute(
                        "SELECT * FROM videos WHERE category='Soap' "
                        "AND show_key=? AND watched=0 ORDER BY " + EPISODE_ORDER + " LIMIT 1",
                        (show["show_key"],),
                    ).fetchone()

                if episode:
                    item = dict(episode)
                    item["_sort_key"] = show["lp"] or 0
                    results.append(item)
        finally:
            conn.close()

        results.sort(key=lambda x: x.get("_sort_key", 0), reverse=True)
        return results[:limit]

    # -- track preferences ---------------------------------------------------

    def get_track_prefs(self, key):
        """{"audio": name or None, "subtitle": name, "" (off) or None}."""
        conn = self.get_conn()
        try:
            row = conn.execute(
                "SELECT audio, subtitle FROM track_prefs WHERE key=?", (key,)
            ).fetchone()
        finally:
            conn.close()
        if not row:
            return {"audio": None, "subtitle": None}
        return {"audio": row["audio"], "subtitle": row["subtitle"]}

    def set_track_pref(self, key, kind, name):
        """kind is "audio" or "subtitle"."""
        if kind not in ("audio", "subtitle"):
            raise ValueError(kind)
        conn = self.get_conn()
        try:
            with conn:
                conn.execute(
                    "INSERT OR IGNORE INTO track_prefs (key, updated) VALUES (?, ?)",
                    (key, time.time()),
                )
                conn.execute(
                    'UPDATE track_prefs SET {}=?, updated=? WHERE key=?'.format(kind),
                    (name, time.time(), key),
                )
        finally:
            conn.close()
