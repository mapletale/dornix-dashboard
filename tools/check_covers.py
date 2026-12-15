#!/usr/bin/env python2
# -*- coding: utf-8 -*-
"""Why does an album show no cover? Report what the music screen sees.

    python2 check_covers.py [MUSIC_FOLDER]       default: MUSIC_DIR

For every album: the picture file chosen in its folder, the tag version
of its first tracks and whether a picture is stored in them, and whether
PIL can open the picture. Nothing is written or changed.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for candidate in (HERE, os.path.join(os.path.dirname(HERE), "src")):
    if os.path.isdir(os.path.join(candidate, "dornix_dashboard")):
        sys.path.insert(0, candidate)
        break

from dornix_dashboard import config  # noqa: E402
from dornix_dashboard.core import album_art, music, thumbnails  # noqa: E402
from dornix_dashboard.core.compat import to_fs, to_text  # noqa: E402


def out(text):
    line = to_text(text) + "\n"
    if sys.version_info[0] < 3:
        sys.stdout.write(line.encode("utf-8", "replace"))
    else:
        sys.stdout.write(line)


def tag_info(path):
    try:
        with io.open(to_fs(path), "rb") as handle:
            head = bytearray(handle.read(10))
    except EnvironmentError as exc:
        return "cannot read: %s" % to_text(exc)
    if bytes(head[:3]) == b"ID3":
        flags = []
        if head[5] & 0x80:
            flags.append("unsync")
        if head[5] & 0x40:
            flags.append("ext-header")
        return "ID3v2.%d %s" % (head[3], ",".join(flags))
    if bytes(head[:4]) == b"fLaC":
        return "FLAC"
    if bytes(head[4:8]) == b"ftyp":
        return "MP4"
    return "no tag at the start (%r)" % bytes(head[:4])


def can_open(data_or_path):
    if thumbnails.Image is None:
        return "PIL missing"
    try:
        if isinstance(data_or_path, bytes):
            image = thumbnails.Image.open(io.BytesIO(data_or_path))
        else:
            image = thumbnails.Image.open(to_fs(data_or_path))
        image.load()
        return "ok %s %dx%d" % (image.format, image.size[0], image.size[1])
    except Exception as exc:
        return "PIL cannot open it: %s" % to_text(exc)


def main():
    folder = to_text(sys.argv[1]) if len(sys.argv) > 1 else to_text(config.MUSIC_DIR)
    pil = getattr(thumbnails.Image, "PILLOW_VERSION", None) or getattr(
        thumbnails.Image, "VERSION", "?") if thumbnails.Image else "missing"
    out("Python %s, PIL %s, ImageTk %s, covers %s" % (
        sys.version.split()[0], pil, "yes" if thumbnails.HAS_IMAGETK else "MISSING",
        "on" if getattr(config, "MUSIC_SHOW_COVERS", True) else "OFF (MUSIC_SHOW_COVERS)"))
    out("Music folder: %s" % folder)
    manager = music.MusicManager(folder=folder)
    if not manager.albums:
        out("No albums found.")
    for album in manager.albums:
        out("")
        out("[%s]  %d track(s)" % (album["key"], album["count"]))
        if album.get("cover"):
            out("  folder picture: %s -> %s" % (os.path.basename(album["cover"]),
                                                can_open(album["cover"])))
        else:
            out("  folder picture: none" + (
                " (only a fallback: %s)" % os.path.basename(album["weak_cover"])
                if album.get("weak_cover") else ""))
        tracks = [manager._resolve(relpath) for relpath in album["tracks"][:3]]
        for track in tracks:
            if track is None:
                continue
            data = album_art.embedded_picture(track["path"])
            found = ("picture %d bytes, %s" % (len(data), can_open(data))) if data else "no picture"
            out("  %s: %s; %s" % (track["name"], tag_info(track["path"]), found))
    return 0


if __name__ == "__main__":
    sys.exit(main())
