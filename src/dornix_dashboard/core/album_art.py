# -*- coding: utf-8 -*-
"""Album covers: pictures from the folder or from inside the audio files.

A folder picture (cover.jpg, folder.png, front.jpg ...) is chosen by
core.albums. An album without one often still carries its cover inside
the files: an ID3 APIC frame in MP3, a PICTURE block in FLAC, a "covr"
atom in M4A. Those are read here with nothing but the standard library
(no mutagen on an old system), written once to the cache and from then on
treated like any other picture.

Every cover is cut to a square from its centre and scaled with a proper
filter, so a 3000 px scan, a 500x520 rip and a tiny 100 px thumbnail all
look the same size on screen. The result is cached as PNG per size, like
the video posters.
"""
from __future__ import absolute_import, division, print_function, unicode_literals

import hashlib
import io
import os

from dornix_dashboard.core.compat import list_names, replace_file, text_type, to_fs, to_text
from dornix_dashboard.core.thumbnails import (HAS_IMAGING, Image, ThumbnailCache,
                                              resampling_filter)
from dornix_dashboard.core.utils import get_logger

log = get_logger("AlbumArt")

# Tags bigger than this are not read: a sane cover is well under it, and a
# broken size field must not make us read a whole file into memory.
MAX_TAG_BYTES = 16 * 1024 * 1024
EMBEDDED_EXTENSIONS = (".mp3", ".flac", ".m4a", ".m4b", ".mp4", ".aac", ".wav")
FRONT_COVER = 3
# Other tracks of the folder tried when the first one has no picture.
SIBLINGS_TRIED = 4  # picture type "Cover (front)" in ID3 and FLAC

_LANCZOS = resampling_filter(Image, "LANCZOS", "ANTIALIAS")


# -- reading pictures out of audio files ---------------------------------------
#
# bytearray indexing gives ints on Python 2 and 3 alike, and the numbers are
# put together by hand: struct.unpack() refuses a bytearray on Python 2.7.3.

def _u32(data, pos):
    return (data[pos] << 24) | (data[pos + 1] << 16) | (data[pos + 2] << 8) | data[pos + 3]


def _u24(data, pos):
    return (data[pos] << 16) | (data[pos + 1] << 8) | data[pos + 2]


def _syncsafe(data, pos):
    return ((data[pos] & 0x7F) << 21) | ((data[pos + 1] & 0x7F) << 14) | (
        (data[pos + 2] & 0x7F) << 7) | (data[pos + 3] & 0x7F)


def _unsync(data):
    """Undo ID3 unsynchronisation: every FF 00 was written for FF."""
    return bytearray(bytes(data).replace(b"\xff\x00", b"\xff"))


def _skip_text(data, pos, encoding):
    """Position after a NUL-terminated string in the given ID3 encoding."""
    if encoding in (1, 2):  # UTF-16: a two-byte NUL on an even offset
        while pos + 1 < len(data):
            if data[pos] == 0 and data[pos + 1] == 0:
                return pos + 2
            pos += 2
        return len(data)
    end = bytes(data).find(b"\x00", pos)
    return len(data) if end < 0 else end + 1


def _id3_tag_size(header):
    if len(header) < 10 or bytes(header[:3]) != b"ID3":
        return None
    return _syncsafe(header, 6) + 10 + (10 if header[5] & 0x10 else 0)


_FRAME_ID_BYTES = bytearray(b"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")


def _is_frame_id(frame):
    """Frame names are capital letters and digits: "APIC", "TIT2"."""
    return bool(frame) and all(byte in _FRAME_ID_BYTES for byte in bytearray(frame))


def _frame_start_ok(data, pos, id_len):
    """Whether a frame (or the padding, or the end) starts at `pos`."""
    if pos >= len(data) - id_len:
        return True
    frame = bytes(data[pos:pos + id_len])
    return _is_frame_id(frame) or not frame.strip(b"\x00")


def _id3_frames(data, pos, major, flags, syncsafe_sizes):
    """([(picture type, bytes)], whether every frame size made sense)
    from the frames of one ID3v2 tag body."""
    pictures = []
    id_len = 3 if major == 2 else 4
    head = 6 if major == 2 else 10
    while pos + head <= len(data):
        if major == 2:
            frame = bytes(data[pos:pos + 3])
            length = _u24(data, pos + 3)
            frame_flags = 0
        else:
            frame = bytes(data[pos:pos + 4])
            length = _syncsafe(data, pos + 4) if syncsafe_sizes else _u32(data, pos + 4)
            frame_flags = data[pos + 9]
        if not frame.strip(b"\x00") or length <= 0:
            break  # padding
        if not _is_frame_id(frame) or not _frame_start_ok(data, pos + head + length, id_len):
            return pictures, False  # lost: the sizes are not what the version says
        body = data[pos + head:pos + head + length]
        pos += head + length
        if frame not in (b"APIC", b"PIC"):
            continue
        if major == 4:
            if frame_flags & 0x01:  # a data length indicator comes first
                body = body[4:]
            if frame_flags & 0x02 or flags & 0x80:
                body = _unsync(body)
        if len(body) < 4:
            continue
        encoding = body[0]
        if frame == b"PIC":
            at = 4  # encoding, three letters of format
        else:
            at = _skip_text(body, 1, 0)  # MIME type, always Latin-1
        if at >= len(body):
            continue
        kind = body[at]
        at = _skip_text(body, at + 1, encoding)
        picture = bytes(body[at:])
        if picture and picture_extension(picture) is None:
            # A description that was not terminated as the encoding says:
            # look for the picture itself.
            found = _find_picture(body)
            picture = found or picture
        if picture:
            pictures.append((kind, picture))
    return pictures, True


def _find_picture(data):
    """The first JPEG or PNG inside `data`, by its signature, or None."""
    raw = bytes(data)
    starts = [raw.find(magic) for magic in (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")]
    starts = [start for start in starts if start >= 0]
    return raw[min(starts):] if starts else None


def _id3_tag(handle):
    """Pictures of the ID3v2 tag at the handle's position, and whether
    there was a tag at all."""
    start = handle.tell()
    header = bytearray(handle.read(10))
    if len(header) < 10 or bytes(header[:3]) != b"ID3":
        handle.seek(start)
        return [], False
    major = header[3]
    flags = header[5]
    size = _syncsafe(header, 6)
    if major not in (2, 3, 4) or size > MAX_TAG_BYTES:
        return [], True
    data = bytearray(handle.read(size))
    if flags & 0x10:
        handle.read(10)  # footer
    if flags & 0x80 and major < 4:
        data = _unsync(data)

    pos = 0
    if flags & 0x40 and major >= 3 and len(data) >= 4:
        # Extended header: v2.4 counts itself, v2.3 does not.
        pos = _syncsafe(data, 0) if major == 4 else _u32(data, 0) + 4

    # Frame sizes are syncsafe in v2.4 and plain in v2.3, but plenty of
    # taggers (old iTunes among them) wrote them the other way round.
    pictures, clean = _id3_frames(data, pos, major, flags, syncsafe_sizes=(major == 4))
    if not clean and major >= 3:
        other, other_clean = _id3_frames(data, pos, major, flags, syncsafe_sizes=(major != 4))
        if other_clean or not pictures:
            pictures = other
    if not pictures and (b"APIC" in bytes(data) or b"PIC" in bytes(data)):
        # Still nothing, yet a picture frame is in there: take the picture
        # by its signature, as a last resort.
        found = _find_picture(data)
        if found:
            pictures = [(FRONT_COVER, found)]
    return pictures, True


def _id3_pictures(handle):
    """[(picture type, bytes)] from ID3v2 tags at the start of a file.

    Some files carry two tags one after another (a tagger added its own
    instead of updating the old one), so up to three are read.
    """
    pictures = []
    for _attempt in range(3):
        found, was_tag = _id3_tag(handle)
        pictures.extend(found)
        if not was_tag or pictures:
            break
        # Padding may sit between two tags.
        position = handle.tell()
        chunk = handle.read(4096)
        skip = len(chunk) - len(chunk.lstrip(b"\x00"))
        handle.seek(position + skip)
    return pictures


def _flac_pictures(handle, start=0):
    handle.seek(start)
    if handle.read(4) != b"fLaC":
        return []
    pictures = []
    while True:
        header = bytearray(handle.read(4))
        if len(header) < 4:
            break
        last = header[0] & 0x80
        kind = header[0] & 0x7F
        length = _u24(header, 1)
        if kind == 6 and length <= MAX_TAG_BYTES:
            block = bytearray(handle.read(length))
            try:
                picture_type = _u32(block, 0)
                at = 4
                at += 4 + _u32(block, at)  # MIME type
                at += 4 + _u32(block, at)  # description
                at += 16  # width, height, depth, colours
                size = _u32(block, at)
                picture = bytes(block[at + 4:at + 4 + size])
                if picture:
                    pictures.append((picture_type, picture))
            except IndexError:
                pass
        else:
            handle.seek(length, 1)
        if last:
            break
    return pictures


def _mp4_atoms(handle, start, end):
    pos = start
    while pos + 8 <= end:
        handle.seek(pos)
        header = bytearray(handle.read(8))
        if len(header) < 8:
            return
        size = _u32(header, 0)
        kind = bytes(header[4:8])
        offset = 8
        if size == 1:
            wide = bytearray(handle.read(8))
            if len(wide) < 8:
                return
            size = (_u32(wide, 0) << 32) | _u32(wide, 4)
            offset = 16
        elif size == 0:
            size = end - pos
        if size < offset:
            return
        yield kind, pos + offset, pos + size
        pos += size


def _mp4_pictures(handle):
    handle.seek(0, 2)
    end = handle.tell()
    path = (b"moov", b"udta", b"meta", b"ilst", b"covr")
    start = 0
    for depth, wanted in enumerate(path):
        for kind, body_start, body_end in _mp4_atoms(handle, start, end):
            if kind == wanted:
                start, end = body_start, body_end
                if wanted == b"meta":
                    start += 4  # version and flags
                break
        else:
            return []
    pictures = []
    for kind, body_start, body_end in _mp4_atoms(handle, start, end):
        if kind != b"data" or body_end - body_start > MAX_TAG_BYTES:
            continue
        handle.seek(body_start + 8)  # type and locale
        picture = handle.read(body_end - body_start - 8)
        if picture:
            pictures.append((FRONT_COVER, picture))
    return pictures


def embedded_picture(path):
    """The front cover stored inside an audio file, as bytes, or None."""
    try:
        with io.open(to_fs(path), "rb") as handle:
            start = bytearray(handle.read(12))
            handle.seek(0)
            pictures = []
            if bytes(start[:3]) == b"ID3":
                pictures = _id3_pictures(handle)
                if not pictures:
                    # A FLAC file can carry an ID3 tag in front of it.
                    pictures = _flac_pictures(handle, _id3_tag_size(start))
            elif bytes(start[:4]) == b"fLaC":
                pictures = _flac_pictures(handle)
            elif bytes(start[4:8]) == b"ftyp":
                pictures = _mp4_pictures(handle)
    except (EnvironmentError, ValueError, IndexError, MemoryError):
        log.debug("Could not read the tags of %s", path)
        return None
    if not pictures:
        return None
    for kind, picture in pictures:
        if kind == FRONT_COVER:
            return picture
    return pictures[0][1]


def picture_extension(data):
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:3] == b"GIF":
        return ".gif"
    if data[:2] == b"BM":
        return ".bmp"
    return None


def _hex_to_rgb(colour, default=(22, 25, 31)):
    try:
        colour = colour.lstrip("#")
        if len(colour) == 3:
            colour = "".join(c * 2 for c in colour)
        return tuple(int(colour[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return default


def square_cover(image, size, background="#000000"):
    """`image` flattened onto `background`, cut to a centred square and
    scaled to size x size. Works on old PIL as well as current Pillow."""
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        image = image.convert("RGBA")
        flat = Image.new("RGB", image.size, _hex_to_rgb(background))
        flat.paste(image, (0, 0), image)
        image = flat
    elif image.mode != "RGB":
        image = image.convert("RGB")

    width, height = image.size
    if width != height:
        side = min(width, height)
        left = (width - side) // 2
        # A tall picture keeps its top: that is where a title sits.
        top = 0 if height > width * 1.15 else (height - side) // 2
        image = image.crop((left, top, left + side, top + side))
    if image.size[0] > size * 4:
        # A cheap first step for a huge scan; the filtered one follows.
        image = image.resize((size * 4, size * 4), Image.NEAREST)
    if image.size[0] != size:
        image = image.resize((size, size), _LANCZOS)
    return image


class AlbumCoverCache(ThumbnailCache):
    """Square album covers, from a picture file or from an audio file.

    `src` is either a picture (cover.jpg) or a track whose tags may hold
    the cover. Tracks without one are remembered, in memory and as a
    marker file, so their tags are read once and not on every redraw.
    """

    def __init__(self, cache_dir=None, background="#000000"):
        from dornix_dashboard import config

        root = cache_dir or os.path.join(config.THUMBS_DIR, "albums")
        ThumbnailCache.__init__(self, root)
        self.background = background
        self.embedded_dir = os.path.join(root, "embedded")
        self._no_picture = set()
        self.fallbacks = {}

    @staticmethod
    def is_audio(src):
        return bool(src) and src.lower().endswith(EMBEDDED_EXTENSIONS)

    def _digest(self, src):
        key = src.encode("utf-8", "replace") if isinstance(src, text_type) else src
        return hashlib.md5(key).hexdigest()

    def get(self, src, width, height, dimmed=False, on_ready=None):
        if src in self._no_picture:
            return None
        return ThumbnailCache.get(self, src, width, height, dimmed, on_ready)

    def ensure_cached(self, src, width, height, dimmed=False):
        src = to_text(src) if src else src
        if not HAS_IMAGING or not src or src in self._no_picture:
            return None
        if self.is_audio(src) and self.extract(src) is None:
            return None
        return ThumbnailCache.ensure_cached(self, src, width, height, dimmed)

    def set_fallback(self, track, picture):
        """Use `picture` for `track` when no cover is found in the tags."""
        if picture:
            self.fallbacks[track] = picture
            self._no_picture.discard(track)

    def extract(self, src):
        """The picture to build `src`'s cover from: the one stored inside
        it (taken out to the cache once), inside another track of the same
        folder, or the fallback picture. None if there is none at all."""
        src = to_text(src)
        native = to_fs(src)
        digest = self._digest(src)
        fallback = self.fallbacks.get(src)
        try:
            source_time = os.path.getmtime(native)
        except EnvironmentError:
            return fallback
        # ".none2": markers of the first version only looked at one track.
        marker = os.path.join(self.embedded_dir, digest + ".none2")
        for extension in (".jpg", ".png", ".gif", ".bmp"):
            candidate = os.path.join(self.embedded_dir, digest + extension)
            if os.path.exists(candidate) and os.path.getmtime(candidate) >= source_time:
                return candidate
        if os.path.exists(marker) and os.path.getmtime(marker) >= source_time:
            if fallback is None:
                self._no_picture.add(src)
            return fallback

        data = None
        # Often only some tracks of an album carry the picture.
        for track in [src] + self._siblings(src):
            data = embedded_picture(track)
            if data and picture_extension(data):
                break
            data = None
        extension = picture_extension(data) if data else None
        try:
            if not os.path.isdir(self.embedded_dir):
                os.makedirs(self.embedded_dir)
            if extension is None:
                with io.open(marker, "wb"):
                    pass
                if fallback is None:
                    self._no_picture.add(src)
                return fallback
            target = os.path.join(self.embedded_dir, digest + extension)
            temporary = "%s.%d.tmp" % (target, os.getpid())
            with io.open(temporary, "wb") as handle:
                handle.write(data)
            replace_file(temporary, target)
            return target
        except EnvironmentError:
            log.exception("Could not store the cover of %s", src)
            return fallback

    def _siblings(self, src, limit=SIBLINGS_TRIED):
        folder = os.path.dirname(src)
        try:
            names = list_names(folder)
        except EnvironmentError:
            return []
        own = os.path.basename(src)
        found = []
        for name in names:
            if name == own or not self.is_audio(name):
                continue
            found.append(os.path.join(folder, name))
            if len(found) >= limit:
                break
        return found

    def _build(self, src, cache_file, width, height, dimmed):
        src = to_text(src)
        if self.is_audio(src):
            picture = self.extract(src)
            if picture is None:
                raise ValueError("no picture in %r" % src)
            src = picture
        image = Image.open(to_fs(src))
        try:
            image.draft("RGB", (width * 2, height * 2))
        except Exception:
            pass
        image.load()
        image = square_cover(image, width, self.background)
        if height != width:
            image = image.resize((width, height), _LANCZOS)
        temporary = "%s.%d.tmp" % (cache_file, os.getpid())
        try:
            image.save(temporary, "PNG")
            replace_file(temporary, cache_file)
        finally:
            if os.path.exists(temporary):
                try:
                    os.remove(temporary)
                except EnvironmentError:
                    pass
