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
from dornix_dashboard.core import albums as album_tools
from dornix_dashboard.core import mainthread
from dornix_dashboard.core.music_tags import TagStore
from dornix_dashboard.core.compat import text_type, to_text
from dornix_dashboard.core.utils import get_logger

log = get_logger("MusicManager")

PLAYLIST_ALL = "__all__"
PLAYLIST_FAVOURITES = "__favourites__"
PLAYLIST_UNSORTED = "__unsorted__"
VIRTUAL_PLAYLISTS = (PLAYLIST_ALL, PLAYLIST_FAVOURITES, PLAYLIST_UNSORTED)

# Pictures in music folders: album covers. GIF and BMP turn up in old rips.
MUSIC_IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".bmp")

FAVOURITES_VERSION = 2


def walk_tracks(top):
    """Every audio file below `top` as track dicts, sorted."""
    return walk_library(top)["tracks"]


def walk_library(top):
    """Tracks, pictures and folder times below `top`, in one walk.

    Returns {"tracks": [track dicts], "images": {folder relpath: [picture
    names]}, "mtimes": {folder relpath: mtime}}. Pictures and times are
    what the album view needs (covers, "recently added"); collecting
    them here costs nothing extra, the folders are being listed anyway.

    Unicode in, unicode out, so Cyrillic names compare and display
    correctly on Python 2. Hidden entries are skipped and a symlink that
    loops back to a folder already visited is not followed twice.
    """
    top = to_text(top)
    tracks = []
    images = {}
    mtimes = {}
    result = {"tracks": tracks, "images": images, "mtimes": mtimes}
    if not os.path.isdir(top):
        return result

    extensions = tuple(to_text(ext).lower() for ext in config.AUDIO_EXTENSIONS)
    pictures = tuple(to_text(ext).lower() for ext in MUSIC_IMAGE_EXTENSIONS)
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
        folder = os.path.relpath(root, top).replace(os.sep, u"/")
        has_tracks = False
        for name in sorted(files, key=lambda value: to_text(value).lower()):
            if not isinstance(name, text_type):
                # Python 2 hands back undecodable names as bytes; they
                # cannot be shown or matched reliably, so skip them.
                log.warning("Skipping a track with a non-UTF-8 name in %s",
                            root)
                continue
            if name.startswith(u"."):
                continue
            lower = name.lower()
            if lower.endswith(pictures):
                images.setdefault(folder, []).append(name)
                continue
            if not lower.endswith(extensions):
                continue
            has_tracks = True

            full = os.path.join(root, name)
            relative = os.path.relpath(full, top)
            parts = relative.split(os.sep)
            tracks.append({
                "path": full,
                "relpath": relative.replace(os.sep, u"/"),
                "name": name,
                "playlist": parts[0] if len(parts) > 1 else None,
            })
        if has_tracks:
            try:
                mtimes[folder] = os.path.getmtime(root)
            except EnvironmentError:
                pass
    return result


class MusicManager(object):
    def __init__(self, folder=None, scan=True):
        self.path = to_text(os.path.abspath(folder or config.MUSIC_DIR))
        self.fav_file = os.path.join(config.DATA_DIR, "favorites.json")
        self.tags = TagStore()

        self.files = []
        self.favorites = set()
        self.playlist = PLAYLIST_ALL

        self._all_tracks = []
        self._by_relpath = {}
        self.albums = []
        self._albums_by_key = {}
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
            scan = walk_library(self.path)
        except Exception:
            log.exception("Could not scan music folder")
            scan = None
        self._apply_scan(scan)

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
                scan = walk_library(self.path)
                # Albums are plain string work, but a big library is
                # thousands of tracks: keep that off the Tk thread too.
                scan["albums"] = album_tools.build_albums(
                    scan["tracks"], self.path, scan["images"], scan["mtimes"])
            except Exception:
                log.exception("Could not scan music folder")
                scan = None
            mainthread.post(finish, scan)

        def finish(scan):
            self._scanning = False
            if scan is not None:
                self._apply_scan(scan)
            if on_done:
                on_done()

        thread = threading.Thread(target=work, name="MusicScan")
        thread.daemon = True
        thread.start()
        return True

    def is_scanning(self):
        return self._scanning

    def _apply_scan(self, scan):
        """Take a finished scan: a walk_library() result (or a bare list
        of tracks, as older callers pass)."""
        if scan is None:
            scan = {"tracks": [], "images": {}, "mtimes": {}}
        elif isinstance(scan, list):
            scan = {"tracks": scan, "images": {}, "mtimes": {}}
        tracks = scan["tracks"]
        albums = scan.get("albums")
        if albums is None:
            albums = album_tools.build_albums(
                tracks, self.path, scan.get("images"), scan.get("mtimes"))
        self._all_tracks = tracks
        self._by_relpath = dict((track["relpath"], track) for track in tracks)
        self.albums = albums
        self._albums_by_key = dict((album["key"], album) for album in albums)
        self.scanned = True
        self._migrate_legacy_favorites()
        self.refresh_list()

    # -- albums ------------------------------------------------------------

    def get_albums(self, sort="name", query=None):
        """Albums for the album grid, sorted and optionally filtered.

        A search also finds an album by the name of one of its tracks.
        """
        albums = album_tools.sort_albums(self.albums, sort)
        if not query:
            return albums
        query = to_text(query).lower().strip()
        found = []
        for album in albums:
            if album_tools.matches(album, query) or any(
                    query in self._by_relpath[relpath]["title"].lower()
                    or self.tags.matches(query, relpath, album["key"])
                    for relpath in album["tracks"] if relpath in self._by_relpath):
                found.append(album)
        return found

    def get_album(self, key):
        return self._albums_by_key.get(key)

    def album_of(self, relpath):
        """The album dict a track belongs to, or None."""
        track = self._by_relpath.get(to_text(relpath)) if relpath else None
        if track is None:
            return None
        return self._albums_by_key.get(track.get("album"))

    def loose_count(self):
        """Tracks directly in the music folder, outside any album."""
        return sum(1 for track in self._all_tracks if track["playlist"] is None)

    def favourite_count(self):
        return len(self.favorites & set(self._by_relpath))

    def _keeps(self, key, track):
        if key == PLAYLIST_ALL:
            return True
        if key == PLAYLIST_FAVOURITES:
            return track["relpath"] in self.favorites
        if key == PLAYLIST_UNSORTED:
            return track["playlist"] is None
        # An album, or any folder above albums ("Rock" holds every album
        # under Rock/), which is also what a playlist saved by an older
        # version names.
        album = track.get("album") or u""
        return album == key or album.startswith(key + u"/") or (
            track["playlist"] == key)

    def has_list(self, key):
        """True if `key` still names something to play."""
        if key in VIRTUAL_PLAYLISTS:
            return True
        return any(self._keeps(key, track) for track in self._all_tracks)

    def tracks_for(self, key):
        """The tracks of an album, folder or virtual list, as display rows.

        Unlike refresh_list() this changes nothing, so the screen can show
        one album while another keeps playing.
        """
        rows = []
        in_album = key not in VIRTUAL_PLAYLISTS and key in self._albums_by_key
        for track in self._all_tracks:
            if not self._keeps(key, track):
                continue
            entry = dict(track)
            entry["is_fav"] = track["relpath"] in self.favorites
            entry["filename"] = track["relpath"]
            title = track.get("title") or track["name"]
            if in_album:
                entry["display"] = title
            else:
                album = self._albums_by_key.get(track.get("album"))
                entry["display"] = (u"%s \u2014 %s" % (album["title"], title)
                                    if album else title)
            rows.append(entry)
        return rows

    def list_label(self, key):
        if key == PLAYLIST_ALL:
            return u"All tracks"
        if key == PLAYLIST_FAVOURITES:
            return u"Favourites"
        if key == PLAYLIST_UNSORTED:
            return u"Unsorted"
        album = self._albums_by_key.get(key)
        if album is not None:
            return album["title"]
        return key.rsplit(u"/", 1)[-1] if key else u""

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

        if self.scanned and not self.has_list(self.playlist):
            # The folder was removed or renamed since the last scan.
            self.playlist = PLAYLIST_ALL

        selected = []
        for track in self._all_tracks:
            if not self._keeps(self.playlist, track):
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
        return self._by_relpath.get(key)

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
        self._by_relpath.pop(track["relpath"], None)
        album = self._albums_by_key.get(track.get("album"))
        if album is not None and track["relpath"] in album["tracks"]:
            album["tracks"].remove(track["relpath"])
            album["count"] = len(album["tracks"])
            if not album["tracks"]:
                self.albums = [a for a in self.albums if a is not album]
                self._albums_by_key.pop(album["key"], None)
        self.refresh_list()
        return True

    def get_files(self):
        return self.files
