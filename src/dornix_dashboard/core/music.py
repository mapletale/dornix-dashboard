# -*- coding: utf-8 -*-
"""Music library.

First-level subfolders of the music directory act as playlists, so sorting
tracks on disk is all it takes to organise them. Favourites appear as a
virtual playlist alongside the real ones.

Tracks are identified by their path relative to the music folder
("Rock/intro.mp3"), never by their position in a list: the list on screen
can be filtered by a search, and acting on "row 3" of a filtered list once
starred or deleted a different file from the one the user had selected.
"""
import io
import json
import os
import threading

from dornix_dashboard import config
from dornix_dashboard.core import mainthread
from dornix_dashboard.core.compat import text_type, to_text
from dornix_dashboard.core.utils import get_logger

log = get_logger("MusicManager")

PLAYLIST_ALL = "__all__"
PLAYLIST_FAVOURITES = "__favourites__"
PLAYLIST_UNSORTED = "__unsorted__"

FAVOURITES_VERSION = 2


def walk_tracks(top):
    """Every audio file below `top` as track dicts, sorted.

    Unicode in, unicode out, so Cyrillic names compare and display
    correctly on Python 2. Hidden entries are skipped and a symlink that
    loops back to a folder already visited is not followed twice.
    """
    top = to_text(top)
    tracks = []
    if not os.path.isdir(top):
        return tracks

    extensions = tuple(to_text(ext).lower() for ext in config.AUDIO_EXTENSIONS)
    seen = set()
    for root, dirs, files in os.walk(top, followlinks=True):
        try:
            real = os.path.realpath(root)
        except Exception:
            real = root
        if real in seen:
            dirs[:] = []
            continue
        seen.add(real)

        dirs[:] = sorted(d for d in dirs
                         if isinstance(d, text_type) and not d.startswith(u"."))
        for name in sorted(files, key=lambda value: to_text(value).lower()):
            if not isinstance(name, text_type):
                # Python 2 hands back undecodable names as bytes; they
                # cannot be shown or matched reliably, so skip them.
                log.warning("Skipping a track with a non-UTF-8 name in %s",
                            root)
                continue
            if name.startswith(u"."):
                continue
            if not name.lower().endswith(extensions):
                continue

            full = os.path.join(root, name)
            relative = os.path.relpath(full, top)
            parts = relative.split(os.sep)
            tracks.append({
                "path": full,
                "relpath": relative.replace(os.sep, u"/"),
                "name": name,
                "playlist": parts[0] if len(parts) > 1 else None,
            })
    return tracks


class MusicManager(object):
    def __init__(self, folder=None, scan=True):
        self.path = to_text(os.path.abspath(folder or config.MUSIC_DIR))
        self.fav_file = os.path.join(config.DATA_DIR, "favorites.json")

        self.files = []
        self.favorites = set()
        self.playlist = PLAYLIST_ALL

        self._all_tracks = []
        self._loaded_legacy = None
        self._scanning = False
        self.scanned = False

        self.load_favorites()
        if scan:
            self.rescan()

    # -- favourites --------------------------------------------------------

    def load_favorites(self):
        """Load favourites, upgrading the old bare-filename format.

        Favourites used to be a plain list of file names, which cannot
        tell Rock/intro.mp3 from Jazz/intro.mp3. The current file is
        {"version": 2, "favorites": [relative paths]}. Only the old list
        format goes through migration: a track at the top of the music
        folder legitimately has no "/" in its path, and treating those as
        legacy entries re-migrated them on every start.
        """
        self.favorites = set()
        self._loaded_legacy = None

        if not os.path.exists(self.fav_file):
            return
        try:
            with io.open(self.fav_file, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception:
            log.exception("Could not load favourites")
            return

        if isinstance(data, dict):
            entries = data.get("favorites") or []
            self.favorites = set(to_text(entry) for entry in entries
                                 if entry)
            return

        if isinstance(data, list):
            entries = [to_text(entry) for entry in data if entry]
            self.favorites = set(entry for entry in entries if u"/" in entry)
            legacy = [entry for entry in entries if u"/" not in entry]
            if legacy:
                self._loaded_legacy = legacy

    def _migrate_legacy_favorites(self):
        """Resolve bare file names from the old format against the library."""
        if not self._loaded_legacy:
            return

        top_level = set(track["relpath"] for track in self._all_tracks
                        if track["playlist"] is None)
        by_name = {}
        for track in self._all_tracks:
            by_name.setdefault(track["name"], []).append(track["relpath"])

        resolved = 0
        for name in self._loaded_legacy:
            if name in top_level:
                # Already a valid path: a track in the music folder itself.
                self.favorites.add(name)
                resolved += 1
                continue
            matches = by_name.get(name)
            if not matches:
                continue
            self.favorites.add(matches[0])
            resolved += 1
            if len(matches) > 1:
                log.warning("Favourite %r matches %d files; kept %r. Star the "
                            "other copy again if that was the wrong one.",
                            name, len(matches), matches[0])

        log.info("Upgraded %d of %d favourites to path-based entries",
                 resolved, len(self._loaded_legacy))
        self._loaded_legacy = None
        self.save_favorites()

    def save_favorites(self):
        """Write through a temp file so an interrupted write cannot corrupt it."""
        directory = os.path.dirname(self.fav_file)
        if directory and not os.path.exists(directory):
            try:
                os.makedirs(directory)
            except Exception:
                pass

        payload = {"version": FAVOURITES_VERSION,
                   "favorites": sorted(self.favorites)}
        tmp = self.fav_file + ".tmp"
        try:
            with io.open(tmp, "w", encoding="utf-8") as handle:
                handle.write(to_text(json.dumps(payload, ensure_ascii=False,
                                                indent=2)))
                handle.flush()
                os.fsync(handle.fileno())
            # rename() replaces atomically; no window without the file.
            os.rename(tmp, self.fav_file)
        except Exception:
            log.exception("Could not save favourites")
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except Exception:
                    pass

    # -- scanning ----------------------------------------------------------

    def rescan(self):
        """Walk the music folder now, on the calling thread."""
        try:
            tracks = walk_tracks(self.path)
        except Exception:
            log.exception("Could not scan music folder")
            tracks = []
        self._apply_scan(tracks)

    def rescan_async(self, on_done=None):
        """Walk the folder on a worker thread; on_done() runs on the Tk thread.

        A music folder on a network share can take many seconds to list,
        which used to freeze the whole screen.
        """
        if self._scanning:
            return False
        self._scanning = True

        def work():
            try:
                tracks = walk_tracks(self.path)
            except Exception:
                log.exception("Could not scan music folder")
                tracks = None
            mainthread.post(finish, tracks)

        def finish(tracks):
            self._scanning = False
            if tracks is not None:
                self._apply_scan(tracks)
            if on_done:
                on_done()

        thread = threading.Thread(target=work, name="MusicScan")
        thread.daemon = True
        thread.start()
        return True

    def is_scanning(self):
        return self._scanning

    def _apply_scan(self, tracks):
        self._all_tracks = tracks
        self.scanned = True
        self._migrate_legacy_favorites()
        self.refresh_list()

    # -- playlists ---------------------------------------------------------

    def get_playlists(self):
        """Virtual entries first, then folders, then loose files."""
        folders = {}
        loose = 0
        present = set()
        for track in self._all_tracks:
            present.add(track["relpath"])
            if track["playlist"]:
                folders[track["playlist"]] = folders.get(track["playlist"], 0) + 1
            else:
                loose += 1

        playlists = [
            {"key": PLAYLIST_ALL, "label": u"All tracks",
             "count": len(self._all_tracks), "virtual": True},
            {"key": PLAYLIST_FAVOURITES, "label": u"Favourites",
             # Only favourites that still exist, so the count matches the
             # list that opens.
             "count": len(self.favorites & present), "virtual": True},
        ]
        for name in sorted(folders, key=lambda value: value.lower()):
            playlists.append({"key": name, "label": name,
                              "count": folders[name], "virtual": False})
        if loose:
            playlists.append({"key": PLAYLIST_UNSORTED, "label": u"Unsorted",
                              "count": loose, "virtual": True})
        return playlists

    def set_playlist(self, key):
        self.playlist = key
        self.refresh_list()

    def get_playlist_label(self):
        for entry in self.get_playlists():
            if entry["key"] == self.playlist:
                return entry["label"]
        return u"All tracks"

    def refresh_list(self, favorites_only=False):
        """Populate self.files from the current playlist selection."""
        if favorites_only:
            self.playlist = PLAYLIST_FAVOURITES

        known = (PLAYLIST_ALL, PLAYLIST_FAVOURITES, PLAYLIST_UNSORTED)
        if self.scanned and self.playlist not in known and not any(
                track["playlist"] == self.playlist
                for track in self._all_tracks):
            # The folder was removed or renamed since the last scan.
            self.playlist = PLAYLIST_ALL

        selected = []
        for track in self._all_tracks:
            if self.playlist == PLAYLIST_ALL:
                keep = True
            elif self.playlist == PLAYLIST_FAVOURITES:
                keep = track["relpath"] in self.favorites
            elif self.playlist == PLAYLIST_UNSORTED:
                keep = track["playlist"] is None
            else:
                keep = track["playlist"] == self.playlist

            if not keep:
                continue

            entry = dict(track)
            entry["is_fav"] = track["relpath"] in self.favorites
            entry["filename"] = track["relpath"]
            # Favourites mix folders, so show where each track came from.
            if self.playlist in (PLAYLIST_ALL, PLAYLIST_FAVOURITES):
                entry["display"] = track["relpath"]
            else:
                entry["display"] = track["name"]
            selected.append(entry)

        self.files = selected

    # -- actions -----------------------------------------------------------

    def _resolve(self, key):
        """A track by relative path. An int is still accepted as an index
        into self.files for old callers."""
        if isinstance(key, int):
            if 0 <= key < len(self.files):
                return self.files[key]
            return None
        key = to_text(key)
        for track in self._all_tracks:
            if track["relpath"] == key:
                return track
        return None

    def is_favorite(self, relpath):
        return to_text(relpath) in self.favorites

    def toggle_favorite(self, key):
        """Star or unstar a track. Returns the new state, or None."""
        track = self._resolve(key)
        if track is None:
            return None
        relpath = track["relpath"]
        if relpath in self.favorites:
            self.favorites.discard(relpath)
            starred = False
        else:
            self.favorites.add(relpath)
            starred = True
        self.save_favorites()
        self.refresh_list()
        return starred

    def delete_file(self, key):
        """Delete a track, refusing anything outside the music folder."""
        track = self._resolve(key)
        if track is None:
            return False
        try:
            root = os.path.join(os.path.realpath(self.path), u"")
            target = os.path.realpath(track["path"])
            if not target.startswith(root):
                log.error("Refusing to delete %s: outside the music folder",
                          track["path"])
                return False

            os.remove(track["path"])
        except Exception:
            log.exception("Could not delete track")
            return False

        if track["relpath"] in self.favorites:
            self.favorites.discard(track["relpath"])
            self.save_favorites()
        # Drop it from the cached library instead of walking the whole
        # folder again.
        self._all_tracks = [entry for entry in self._all_tracks
                            if entry["relpath"] != track["relpath"]]
        self.refresh_list()
        return True

    def get_files(self):
        return self.files
