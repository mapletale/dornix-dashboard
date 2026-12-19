# -*- coding: utf-8 -*-
"""Albums from folders: names, artists, years, discs and covers.

Every folder that holds tracks is an album. Two common layouts are both
understood without any tagging:

    Music/Pink Floyd - The Wall (1979)/01 In the Flesh.mp3
    Music/Pink Floyd/1979 - The Wall/CD1/01 In the Flesh.mp3

A folder called CD1, Disc 2 (or the same in Russian) is a disc of the album around it,
not an album of its own. The artist comes from the parent folder or from
an "Artist - Album" folder name, the year from "(1979)" or "1979 - ".

Everything here is plain string work on what the folder scan already
listed, so building the album list costs no extra disk access.
"""
from __future__ import absolute_import, division, print_function, unicode_literals

import os
import re

from dornix_dashboard.core.compat import to_text

# "CD1", "CD 2", "Disc 1", "disk-2" and the Russian word: a disc of the
# parent album.
DISC_RE = re.compile(r"^\s*(?:cd|disc|disk|диск)\s*[-_.#]?\s*\d{1,2}\b", re.I | re.U)
# Folders that only hold artwork.
ART_FOLDERS = ("covers", "cover", "artwork", "art", "scans", "images",
               "обложка", "обложки", "сканы")

_LEADING_YEAR = re.compile(r"^\s*[\[(]?((?:19|20)\d\d)[\])]?\s*(?:[-–—.]\s*)?(.+)$", re.U)
_TRAILING_YEAR = re.compile(r"^(.*?)\s*[\[(]((?:19|20)\d\d)[^\])]*[\])]\s*$", re.U)
# "[FLAC]", "[MP3 320]", "(24bit 96kHz)" and the like say nothing about
# the music, only about the copy.
_RELEASE_TAG = re.compile(
    r"\s*[\[(][^\])]*(?:flac|mp3|kbps|kbit|\d+\s*bit|khz|lossless|aac|ogg|"
    r"web|vinyl|hi-?res)[^\])]*[\])]", re.I | re.U)
_TRACK_NUMBER = re.compile(r"^\s*(?:\d{1,2}[-.])?\d{1,3}(?:\s*[-._)]\s*|\s+)(?=\S)", re.U)
_WORDS = re.compile(r"[\W_]+", re.U)
_SPLIT = re.compile(r"\s+[-–—]\s+", re.U)

# Picture names, most preferred first. Anything else in the folder is
# still used when nothing better is there.
COVER_NAMES = ("cover", "folder", "front", "album", "albumart",
               "albumartlarge", "обложка")
# Parts of a name that mean "not the front": a back cover, the disc
# label, the booklet.
NOT_FRONT = ("back", "inlay", "inside", "booklet", "tray", "matrix",
             "label", "disc", "cd", "rear", "зад", "диск")


# A picture ranked this or worse is not named like a cover.
WEAK_RANK = 40


def is_disc_folder(name):
    return bool(DISC_RE.match(to_text(name)))


def album_key_for(relpath):
    """The album a track belongs to: its folder, with disc folders merged.

    "Artist/Album/CD1/01.mp3" -> "Artist/Album"; a track directly in the
    music folder has no album (None).
    """
    parts = to_text(relpath).split(u"/")[:-1]
    while parts and len(parts) > 1 and is_disc_folder(parts[-1]):
        parts.pop()
    if len(parts) == 1 and is_disc_folder(parts[0]):
        return parts[0]
    return u"/".join(parts) if parts else None


def disc_of(relpath):
    """"CD2" in "Album/CD2/01.mp3", or None."""
    parts = to_text(relpath).split(u"/")[:-1]
    if len(parts) > 1 and is_disc_folder(parts[-1]):
        return parts[-1]
    return None


def parse_album_folder(key):
    """(title, artist, year) from an album's folder path.

    "Pink Floyd/1979 - The Wall"        -> ("The Wall", "Pink Floyd", "1979")
    "Pink Floyd - The Wall (1979) [FLAC]" -> ("The Wall", "Pink Floyd", "1979")
    "Evening Jazz"                      -> ("Evening Jazz", "", "")
    """
    parts = to_text(key).split(u"/")
    name = _RELEASE_TAG.sub(u"", parts[-1]).strip() or parts[-1].strip()
    artist = u""
    year = u""

    match = _TRAILING_YEAR.match(name)
    if match and match.group(1).strip():
        name, year = match.group(1).strip(), match.group(2)
    match = _LEADING_YEAR.match(name)
    if match and not year and match.group(2).strip():
        year, name = match.group(1), match.group(2).strip()

    if len(parts) > 1:
        artist = _RELEASE_TAG.sub(u"", parts[-2]).strip()
    pieces = _SPLIT.split(name, 1)
    if len(pieces) == 2 and pieces[0].strip() and pieces[1].strip():
        if not artist:
            artist, name = pieces[0].strip(), pieces[1].strip()
        elif pieces[0].strip().lower() == artist.lower():
            name = pieces[1].strip()
        match = _LEADING_YEAR.match(name)
        if match and not year and match.group(2).strip():
            year, name = match.group(1), match.group(2).strip()
    return name or parts[-1], artist, year


def clean_track_title(filename, artist=u""):
    """A readable title from a file name.

    "01 - Pink Floyd - In the Flesh.mp3" -> "In the Flesh" (artist given)
    "03_Late_Train.flac"                 -> "Late Train"
    """
    name = to_text(filename)
    dot = name.rfind(u".")
    if dot > 0:
        name = name[:dot]
    if u" " not in name and u"_" in name:
        name = name.replace(u"_", u" ")
    stripped = _TRACK_NUMBER.sub(u"", name, count=1).strip()
    if stripped and not stripped.isdigit():
        name = stripped
    if artist:
        pieces = _SPLIT.split(name, 1)
        if len(pieces) == 2 and pieces[0].strip().lower() == artist.lower() and pieces[1].strip():
            name = pieces[1].strip()
    return name.strip() or to_text(filename)


def _cover_rank(name):
    """Lower is better; None for a picture that is plainly not a cover."""
    stem = to_text(name).lower()
    dot = stem.rfind(u".")
    if dot > 0:
        stem = stem[:dot]
    if stem in COVER_NAMES:
        return COVER_NAMES.index(stem)
    if stem.endswith(u"_large") and stem.startswith(u"albumart"):
        return len(COVER_NAMES)  # Windows Media Player's AlbumArt_{..}_Large
    words = _WORDS.split(stem)
    if u"front" in stem or u"cover" in stem or u"обложка" in stem:
        if not any(word in NOT_FRONT for word in words):
            return 20
    if any(word in NOT_FRONT for word in words) or u"back" in stem:
        return 60
    if stem.startswith(u"albumart") and stem.endswith(u"small"):
        return 50
    return 40


def pick_cover(candidates):
    """The best picture of [(priority, relpath)] or None.

    priority 0 is the album folder itself, 1 a disc or artwork folder
    inside it; a good name in a subfolder still beats a random picture
    next to the tracks.
    """
    best = None
    for priority, relpath in candidates:
        rank = _cover_rank(relpath.rsplit(u"/", 1)[-1]) + priority * 5
        key = (rank, relpath.lower())
        if best is None or key < best[0]:
            best = (key, relpath)
    return best[1] if best else None


def build_albums(tracks, top, images=None, mtimes=None):
    """Album dicts from scanned tracks, in folder order.

    tracks: dicts with "relpath" and "name" (as from music.walk_library);
    top: the music folder;
    images: {folder relpath: [picture names]}; mtimes: {folder: mtime}.
    Each track dict gets "album" and "title" keys as a side effect.
    """
    images = images or {}
    mtimes = mtimes or {}
    albums = {}
    order = []
    for track in tracks:
        key = album_key_for(track["relpath"])
        track["album"] = key
        if key is None:
            track["title"] = clean_track_title(track["name"])
            continue
        album = albums.get(key)
        if album is None:
            title, artist, year = parse_album_folder(key)
            album = albums[key] = {
                "key": key,
                "title": title,
                "artist": artist,
                "year": year,
                "tracks": [],
                "cover": None,
                "art_track": track["path"],
                "mtime": 0,
                "folder": os.path.join(top, *key.split(u"/")),
            }
            order.append(key)
        track["title"] = clean_track_title(track["name"], album["artist"])
        album["tracks"].append(track["relpath"])
        folder = track["relpath"].rsplit(u"/", 1)[0]
        album["mtime"] = max(album["mtime"], mtimes.get(folder, 0) or 0)

    for folder, names in images.items():
        owner, priority = _owner_of(folder, albums)
        if owner is None:
            continue
        album = albums[owner]
        album.setdefault("_pictures", [])
        for name in names:
            album["_pictures"].append((priority, folder + u"/" + name))

    result = []
    for key in order:
        album = albums[key]
        pictures = album.pop("_pictures", None)
        chosen = pick_cover(pictures) if pictures else None
        album["weak_cover"] = None
        if chosen is not None:
            path = os.path.join(top, *chosen.split(u"/"))
            if _cover_rank(chosen.rsplit(u"/", 1)[-1]) >= WEAK_RANK:
                # Just some picture (a scan, a photo, AlbumArtSmall.jpg):
                # the cover inside the tracks is usually the better one,
                # so that is tried first and this one is the fallback.
                album["weak_cover"] = path
            else:
                album["cover"] = path
        album["count"] = len(album["tracks"])
        result.append(album)
    return result


def _owner_of(folder, albums):
    """Which album a picture folder belongs to, and how directly."""
    if folder in albums:
        return folder, 0
    if u"/" in folder:
        parent, last = folder.rsplit(u"/", 1)
        if parent in albums and (is_disc_folder(last) or last.lower() in ART_FOLDERS):
            return parent, 1
    return None, None


def sort_albums(albums, mode="name"):
    """"name": by artist, year and title; "recent": newest folder first."""
    if mode == "recent":
        return sorted(albums, key=lambda a: (-(a.get("mtime") or 0), a["title"].lower()))
    return sorted(albums, key=lambda a: ((a["artist"] or a["title"]).lower(),
                                         a["year"] or u"", a["title"].lower()))


def matches(album, query):
    """True when a search for `query` should show this album."""
    query = to_text(query).lower().strip()
    if not query:
        return True
    return (query in album["title"].lower() or query in album["artist"].lower()
            or query in album["key"].lower())
