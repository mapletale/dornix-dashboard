# -*- coding: utf-8 -*-
"""Tags you give albums and tracks by hand ("japanese", "for cooking").

Kept in DATA_DIR/music_tags.json, by the album's folder and the track's
path relative to the music folder, so they survive a rescan:

    {"version": 1,
     "albums": {"Kino - Gruppa krovi (1988)": ["russian rock"]},
     "tracks": {"Mix/01 Song.mp3": ["dance"]}}

A track has its own tags plus those of its album. Tags are compared
without case, and the spelling used first is kept.
"""
from __future__ import absolute_import, division, print_function, unicode_literals

import io
import json
import os

from dornix_dashboard import config
from dornix_dashboard.core.compat import to_text
from dornix_dashboard.core.utils import get_logger

log = get_logger("MusicTags")

FILE_NAME = "music_tags.json"
MAX_TAG_LENGTH = 40


def clean_tag(text):
    """A tag as stored: one line, single spaces, not too long."""
    tag = u" ".join(to_text(text).split())
    return tag[:MAX_TAG_LENGTH].strip()


class TagStore(object):
    def __init__(self, path=None):
        self.path = path or os.path.join(config.DATA_DIR, FILE_NAME)
        self.albums = {}
        self.tracks = {}
        self.load()

    # -- file ------------------------------------------------------------------

    def load(self):
        self.albums, self.tracks = {}, {}
        if not os.path.exists(self.path):
            return
        try:
            with io.open(self.path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception:
            log.exception("Could not read %s", self.path)
            return
        for name, target in (("albums", self.albums), ("tracks", self.tracks)):
            for key, tags in (data.get(name) or {}).items():
                cleaned = self._unique(tags or [])
                if cleaned:
                    target[to_text(key)] = cleaned

    def save(self):
        """Through a temporary file, so a power cut cannot leave half a file."""
        folder = os.path.dirname(self.path)
        try:
            if folder and not os.path.isdir(folder):
                os.makedirs(folder)
            payload = {"version": 1, "albums": self.albums, "tracks": self.tracks}
            temporary = self.path + ".tmp"
            with io.open(temporary, "w", encoding="utf-8") as handle:
                handle.write(to_text(json.dumps(payload, ensure_ascii=False, indent=1,
                                                sort_keys=True)))
            os.rename(temporary, self.path)
            return True
        except Exception:
            log.exception("Could not save %s", self.path)
            return False

    @staticmethod
    def _unique(tags):
        seen, result = set(), []
        for tag in tags:
            tag = clean_tag(tag)
            if tag and tag.lower() not in seen:
                seen.add(tag.lower())
                result.append(tag)
        return result

    # -- reading -------------------------------------------------------------------

    def album_tags(self, key):
        return list(self.albums.get(key, [])) if key else []

    def track_tags(self, relpath):
        return list(self.tracks.get(relpath, [])) if relpath else []

    def tags_of(self, relpath, album_key=None):
        """A track's own tags and its album's, without repeats."""
        return self._unique(self.track_tags(relpath) + self.album_tags(album_key))

    def all_tags(self):
        """Every tag in use, the most used first, then A-Z."""
        counts, spelling = {}, {}
        for tags in list(self.albums.values()) + list(self.tracks.values()):
            for tag in tags:
                lower = tag.lower()
                counts[lower] = counts.get(lower, 0) + 1
                spelling.setdefault(lower, tag)
        return [spelling[key] for key in sorted(counts, key=lambda t: (-counts[t], t))]

    def matches(self, query, relpath=None, album_key=None):
        query = to_text(query).lower().strip()
        if not query:
            return False
        return any(query in tag.lower() for tag in self.tags_of(relpath, album_key))

    # -- changing ------------------------------------------------------------------

    def _target(self, scope):
        return self.albums if scope == "album" else self.tracks

    def has(self, scope, key, tag):
        tag = clean_tag(tag).lower()
        return any(t.lower() == tag for t in self._target(scope).get(key, []))

    def add(self, scope, key, tag):
        tag = clean_tag(tag)
        if not key or not tag or self.has(scope, key, tag):
            return False
        # Reuse the spelling already in use elsewhere ("Japan" not "japan").
        for known in self.all_tags():
            if known.lower() == tag.lower():
                tag = known
                break
        self._target(scope).setdefault(key, []).append(tag)
        self.save()
        return True

    def remove(self, scope, key, tag):
        target = self._target(scope)
        lower = clean_tag(tag).lower()
        tags = [t for t in target.get(key, []) if t.lower() != lower]
        if len(tags) == len(target.get(key, [])):
            return False
        if tags:
            target[key] = tags
        else:
            target.pop(key, None)
        self.save()
        return True

    def toggle(self, scope, key, tag):
        """Add the tag, or take it off if it is there. Returns True if on."""
        if self.has(scope, key, tag):
            self.remove(scope, key, tag)
            return False
        return self.add(scope, key, tag)
