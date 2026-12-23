# -*- coding: utf-8 -*-
"""Stateless filesystem and metadata helpers shared by scanner and manager."""

from __future__ import absolute_import, division, print_function, unicode_literals

import json
import os

from dornix_dashboard import config
from dornix_dashboard.core.compat import list_names, string_types, to_text
from dornix_dashboard.core.utils import get_logger

log = get_logger("VideoCommon")


def to_native(path):
    """Kept for call sites written before the Python 3 port: paths are str."""
    return to_text(path)


def to_utf8(text):
    return to_text(text)


def safe_decode(text):
    return to_text(text)


def norm_path(path):
    """Normalise a path before it is used as a database key.

    os.walk and os.listdir can produce slightly different spellings of the
    same path. When those disagree, UPDATE ... WHERE path=? matches nothing
    and progress is silently lost, so every write goes through here.
    """
    if path is None:
        return None
    return os.path.normpath(path)


def _names(folder, files=None):
    """The visible file names of a folder (macOS leaves "._film.mkv" next
    to every film on a network share)."""
    if files is None:
        files = list_names(folder)
    return sorted(name for name in files if not name.startswith("."))


def find_image(folder, files=None):
    """Artwork for a folder: preferred names first, then any image.

    files: the folder's listing, when the caller has it already.

    The final catch-all matters: it means an image named after the film or
    series is found without having to list every possible name.
    """
    try:
        files = _names(folder, files)
        images = [name for name in files if name.lower().endswith(config.IMAGE_EXTENSIONS)]
        if not images:
            return None

        folder_name = os.path.basename(folder.rstrip(os.sep)).lower()

        for wanted in config.ARTWORK_NAMES:
            for name in images:
                stem = os.path.splitext(name.lower())[0]
                if stem == wanted:
                    return os.path.join(folder, name)

        # An image named after its own folder, e.g. "Breaking Bad.jpg".
        for name in images:
            if os.path.splitext(name.lower())[0] == folder_name:
                return os.path.join(folder, name)

        return os.path.join(folder, images[0])
    except Exception:
        pass
    return None


def find_first_video(folder, files=None):
    try:
        for name in _names(folder, files):
            if name.lower().endswith(config.VIDEO_EXTENSIONS):
                return os.path.join(folder, name)
    except Exception:
        pass
    return None


def parse_metadata(folder, files=None):
    """Read TMDB-style JSON sidecar metadata if present."""
    meta = {
        "title": "",
        "overview": "",
        "year": "",
        "runtime": 0,
        "genres": "",
        "rating": 0.0,
        "director": "",
        "actors": "",
    }
    try:
        files = _names(folder, files)
        json_file = None

        for name in files:
            if name.lower() in ("movie.json", "tmdb.json", "info.json"):
                json_file = os.path.join(folder, name)
                break

        if not json_file:
            folder_name = os.path.basename(folder).lower()
            for name in files:
                if name.lower() == folder_name + ".json":
                    json_file = os.path.join(folder, name)
                    break

        if not json_file:
            for name in files:
                if name.lower().endswith(".json"):
                    json_file = os.path.join(folder, name)
                    break

        if not json_file:
            return meta

        with open(json_file, "rb") as handle:
            data = json.loads(handle.read().decode("utf-8-sig", "replace"))

        if not isinstance(data, dict):
            return meta

        # Every field may be missing or null in hand-made files; null used
        # to be stored as the text "None", and a null cast list threw away
        # the director as well.
        def text(key):
            value = data.get(key)
            return value if isinstance(value, string_types) else ""

        meta["title"] = text("title") or text("original_title")
        meta["overview"] = text("overview")
        meta["year"] = (text("release_date") or text("first_air_date"))[:4]
        try:
            meta["rating"] = float(data.get("vote_average") or 0)
        except (TypeError, ValueError):
            pass
        try:
            meta["runtime"] = int(data.get("runtime") or 0)
        except (TypeError, ValueError):
            pass

        genres = data.get("genres") or []
        if isinstance(genres, list):
            meta["genres"] = ", ".join(
                g["name"] for g in genres if isinstance(g, dict) and g.get("name")
            )

        credits = data.get("credits") or {}
        if isinstance(credits, dict):
            crew = credits.get("crew") or []
            cast = credits.get("cast") or []
            directors = [
                p["name"]
                for p in crew
                if isinstance(p, dict) and p.get("job") == "Director" and p.get("name")
            ]
            meta["director"] = ", ".join(directors[:2])
            meta["actors"] = ", ".join(
                p["name"] for p in cast[:4] if isinstance(p, dict) and p.get("name")
            )
    except Exception as exc:
        log.warning("Metadata parse failed in %s: %s", folder, exc)
    return meta
