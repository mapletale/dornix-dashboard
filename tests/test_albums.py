# -*- coding: utf-8 -*-
"""Albums from folders, their covers, and the album screen."""
from __future__ import absolute_import, division, print_function, unicode_literals

import io
import os

import pytest
from helpers import touch, wait_for

from dornix_dashboard.core import albums as al
from dornix_dashboard.core import album_art, music
from dornix_dashboard.core.compat import to_text
from dornix_dashboard.core.thumbnails import Image

needs_pillow = pytest.mark.skipif(not Image, reason="Pillow not installed")


# -- names ----------------------------------------------------------------------

@pytest.mark.parametrize("folder, expected", [
    ("Evening Jazz", ("Evening Jazz", "", "")),
    ("Pink Floyd/1979 - The Wall", ("The Wall", "Pink Floyd", "1979")),
    ("Pink Floyd - The Wall (1979) [FLAC]", ("The Wall", "Pink Floyd", "1979")),
    ("Rock/Кино/1988 - Группа крови", ("Группа крови", "Кино", "1988")),
    ("Кино - Звезда по имени Солнце", ("Звезда по имени Солнце", "Кино", "")),
    ("Miles Davis/Miles Davis - Kind of Blue", ("Kind of Blue", "Miles Davis", "")),
    ("[2001] Discovery", ("Discovery", "", "2001")),
    ("1999", ("1999", "", "")),
])
def test_album_folder_names(folder, expected):
    assert al.parse_album_folder(folder) == expected


@pytest.mark.parametrize("relpath, key", [
    ("Album/01.mp3", "Album"),
    ("Artist/Album/CD1/01.mp3", "Artist/Album"),
    ("Album/Disc 2/01.mp3", "Album"),
    ("Альбом/Диск 1/01.mp3", "Альбом"),
    ("CD1/01.mp3", "CD1"),
    ("loose.mp3", None),
])
def test_disc_folders_join_their_album(relpath, key):
    assert al.album_key_for(relpath) == key


@pytest.mark.parametrize("name, artist, title", [
    ("01 Blue Hour.mp3", "", "Blue Hour"),
    ("01. Blue Hour.mp3", "", "Blue Hour"),
    ("1-02 - Blue Hour.flac", "", "Blue Hour"),
    ("03_Late_Train.flac", "", "Late Train"),
    ("05 - Pink Floyd - Hey You.mp3", "Pink Floyd", "Hey You"),
    ("1979.mp3", "", "1979"),
    ("Песня.mp3", "", "Песня"),
])
def test_track_titles(name, artist, title):
    assert al.clean_track_title(name, artist) == title


def test_cover_choice_prefers_front_over_back_and_booklet():
    pictures = [(0, "A/back.jpg"), (0, "A/booklet 01.jpg"), (1, "A/Covers/front.jpg"),
                (0, "A/random.jpg")]
    assert al.pick_cover(pictures) == "A/Covers/front.jpg"
    assert al.pick_cover([(0, "A/back.jpg"), (0, "A/folder.jpg")]) == "A/folder.jpg"
    assert al.pick_cover([(0, "A/scan.png")]) == "A/scan.png"
    assert al.pick_cover([]) is None


# -- the library ------------------------------------------------------------------

@pytest.fixture
def library(sandbox):
    folder = sandbox / "Music"
    for path in (
        "loose.mp3",
        "Pink Floyd/1979 - The Wall/CD1/01 In the Flesh.mp3",
        "Pink Floyd/1979 - The Wall/CD2/01 Hey You.mp3",
        "Pink Floyd/1979 - The Wall/cover.jpg",
        "Pink Floyd/1979 - The Wall/back.jpg",
        "Evening Jazz/01 Blue Hour.mp3",
        "Evening Jazz/02 Slow Rain.mp3",
        "Evening Jazz/Scans/front.png",
        "Кино - Группа крови (1988)/01 Группа крови.mp3",
    ):
        touch(folder, path)
    return folder


def test_manager_builds_albums_with_covers(library):
    manager = music.MusicManager(folder=to_text(library))
    albums = dict((a["key"], a) for a in manager.albums)
    assert set(albums) == {"Pink Floyd/1979 - The Wall", "Evening Jazz",
                           "Кино - Группа крови (1988)"}
    wall = albums["Pink Floyd/1979 - The Wall"]
    assert (wall["title"], wall["artist"], wall["year"], wall["count"]) == (
        "The Wall", "Pink Floyd", "1979", 2)
    assert wall["cover"] == os.path.join(to_text(library), "Pink Floyd", "1979 - The Wall",
                                         "cover.jpg")
    assert albums["Evening Jazz"]["cover"].endswith(os.path.join("Scans", "front.png"))
    assert albums["Кино - Группа крови (1988)"]["cover"] is None
    assert albums["Кино - Группа крови (1988)"]["artist"] == "Кино"

    rows = manager.tracks_for("Pink Floyd/1979 - The Wall")
    assert [r["display"] for r in rows] == ["In the Flesh", "Hey You"]
    # A folder above albums still plays (saved playlists of older versions).
    assert len(manager.tracks_for("Pink Floyd")) == 2
    assert [r["relpath"] for r in manager.tracks_for(music.PLAYLIST_UNSORTED)] == ["loose.mp3"]
    assert manager.loose_count() == 1
    assert manager.album_of("Evening Jazz/02 Slow Rain.mp3")["key"] == "Evening Jazz"

    assert [a["key"] for a in manager.get_albums(query="slow rain")] == ["Evening Jazz"]
    assert [a["key"] for a in manager.get_albums(query="кино")] == ["Кино - Группа крови (1988)"]
    names = [a["title"] for a in manager.get_albums("name")]
    assert names == ["Evening Jazz", "The Wall", "Группа крови"]


def test_delete_updates_the_album(library):
    manager = music.MusicManager(folder=to_text(library))
    assert manager.delete_file("Кино - Группа крови (1988)/01 Группа крови.mp3")
    assert manager.get_album("Кино - Группа крови (1988)") is None
    assert manager.delete_file("Evening Jazz/01 Blue Hour.mp3")
    assert manager.get_album("Evening Jazz")["count"] == 1


def test_async_scan_builds_albums(library):
    manager = music.MusicManager(folder=to_text(library), scan=False)
    done = []
    manager.rescan_async(on_done=lambda: done.append(len(manager.albums)))
    assert wait_for(lambda: done)
    assert done == [3]


# -- covers inside audio files -------------------------------------------------------

JPEG = b"\xff\xd8\xff\xe0" + b"JFIF-picture-bytes"


def _syncsafe(n):
    return bytearray([(n >> 21) & 127, (n >> 14) & 127, (n >> 7) & 127, n & 127])


def _be32(n):
    return bytearray([(n >> 24) & 255, (n >> 16) & 255, (n >> 8) & 255, n & 255])


def id3(major, frames):
    body = bytearray()
    for frame_id, data in frames:
        size = _syncsafe(len(data)) if major == 4 else _be32(len(data))
        body += frame_id + size + b"\x00\x00" + data
    body += b"\x00" * 16  # padding
    return bytes(b"ID3" + bytearray([major, 0, 0]) + _syncsafe(len(body)) + body)


def apic(kind, picture, encoding=0, description=b"x"):
    terminator = b"\x00\x00" if encoding in (1, 2) else b"\x00"
    return bytes(bytearray([encoding]) + b"image/jpeg\x00" + bytearray([kind]) + description +
                 terminator + picture)


def write_bytes(path, data):
    with io.open(path, "wb") as handle:
        handle.write(data)
    return path


@pytest.mark.parametrize("major", [3, 4])
def test_id3_front_cover_wins(sandbox, major):
    tag = id3(major, [(b"TIT2", b"\x00Title"), (b"APIC", apic(4, b"\xff\xd8\xffBACK")),
                      (b"APIC", apic(3, JPEG, encoding=1, description=b"\xff\xfeC\x00"))])
    path = write_bytes(to_text(sandbox / "song.mp3"), tag + b"\xff\xfb audio")
    assert album_art.embedded_picture(path) == JPEG


def test_id3_v22_pic_frame(sandbox):
    data = bytes(b"\x00JPG\x03desc\x00" + JPEG)
    frame = b"PIC" + bytearray([0, 0, len(data)]) + data
    tag = bytes(b"ID3\x02\x00\x00" + _syncsafe(len(frame) + 10) + frame + b"\x00" * 10)
    path = write_bytes(to_text(sandbox / "old.mp3"), tag)
    assert album_art.embedded_picture(path) == JPEG


def test_flac_picture_block(sandbox):
    mime, desc = b"image/jpeg", b""
    block = (_be32(3) + _be32(len(mime)) + mime + _be32(len(desc)) + desc + _be32(1) * 4 +
             _be32(len(JPEG)) + JPEG)
    streaminfo = bytearray([0]) + bytearray([0, 0, 34]) + b"\x00" * 34
    picture = bytearray([0x80 | 6]) + bytearray([0, (len(block) >> 8) & 255, len(block) & 255])
    path = write_bytes(to_text(sandbox / "song.flac"),
                       bytes(b"fLaC" + streaminfo + picture + block + b"frames"))
    assert album_art.embedded_picture(path) == JPEG


def test_m4a_covr_atom(sandbox):
    def atom(kind, payload):
        return bytes(_be32(len(payload) + 8) + kind + payload)

    data = atom(b"data", bytes(_be32(13) + _be32(0)) + JPEG)
    ilst = atom(b"ilst", atom(b"covr", data))
    meta = atom(b"meta", b"\x00\x00\x00\x00" + atom(b"hdlr", b"\x00" * 25) + ilst)
    moov = atom(b"moov", atom(b"mvhd", b"\x00" * 100) + atom(b"udta", meta))
    path = write_bytes(to_text(sandbox / "song.m4a"),
                       atom(b"ftyp", b"M4A \x00\x00\x00\x00") + atom(b"mdat", b"x" * 50) + moov)
    assert album_art.embedded_picture(path) == JPEG


def test_files_without_pictures(sandbox):
    plain = write_bytes(to_text(sandbox / "plain.mp3"), b"\xff\xfb" + b"\x00" * 100)
    broken = write_bytes(to_text(sandbox / "broken.mp3"), b"ID3\x03\x00\x00\x7f\x7f\x7f\x7f")
    assert album_art.embedded_picture(plain) is None
    assert album_art.embedded_picture(broken) is None
    assert album_art.embedded_picture(to_text(sandbox / "missing.mp3")) is None


def jpeg_bytes(folder, image):
    """Through a file: PIL 1.1.7 cannot save a JPEG to a BytesIO."""
    path = to_text(folder / "encoded.jpg")
    image.save(path)
    with io.open(path, "rb") as handle:
        return handle.read()


# -- square covers --------------------------------------------------------------------

@needs_pillow
def test_covers_are_squared_and_cached(sandbox):
    from PIL import Image

    tall = to_text(sandbox / "tall.png")
    Image.new("RGBA", (300, 500), (255, 0, 0, 128)).save(tall)
    cache = album_art.AlbumCoverCache(cache_dir=to_text(sandbox / "covers"),
                                      background="#000000")
    out = cache.ensure_cached(tall, 120, 120)
    result = Image.open(out)
    assert result.size == (120, 120)
    assert result.mode == "RGB"
    red, green, blue = result.getpixel((60, 60))
    assert 100 < red < 160 and green < 10  # half-transparent red on black


@needs_pillow
def test_cover_from_tags_is_extracted_once(sandbox):
    from PIL import Image

    jpeg = jpeg_bytes(sandbox, Image.new("RGB", (640, 480), "blue"))
    song = write_bytes(to_text(sandbox / "song.mp3"),
                       id3(3, [(b"APIC", apic(3, jpeg))]) + b"\xff\xfb")
    (sandbox / "alone").mkdir()
    bare = write_bytes(to_text(sandbox / "alone" / "bare.mp3"), b"\xff\xfb")
    cache = album_art.AlbumCoverCache(cache_dir=to_text(sandbox / "covers"))
    out = cache.ensure_cached(song, 64, 64)
    result = Image.open(out)
    assert result.size == (64, 64)
    assert cache.ensure_cached(bare, 64, 64) is None
    assert os.path.exists(os.path.join(cache.embedded_dir, cache._digest(bare) + ".none2"))
    # A new cache (the next start) does not read the tags again.
    again = album_art.AlbumCoverCache(cache_dir=to_text(sandbox / "covers"))
    assert again.extract(bare) is None and bare in again._no_picture


def test_id3_quirks_old_taggers_wrote(sandbox):
    # v2.4 tag with plain (not syncsafe) frame sizes, as old iTunes wrote.
    picture = JPEG + b"x" * 200  # over 127 bytes, so the two encodings differ
    data = apic(3, picture)
    frame = b"APIC" + _be32(len(data)) + b"\x00\x00" + data
    body = bytes(frame + b"\x00" * 10)
    tag = bytes(b"ID3\x04\x00\x00" + _syncsafe(len(body)) + body)
    path = write_bytes(to_text(sandbox / "itunes.mp3"), tag)
    assert album_art.embedded_picture(path) == picture

    # Two tags one after another, the picture in the second.
    first = id3(3, [(b"TIT2", b"\x00Title")])
    second = id3(3, [(b"APIC", apic(3, JPEG))])
    path = write_bytes(to_text(sandbox / "twotags.mp3"), first + second + b"\xff\xfb")
    assert album_art.embedded_picture(path) == JPEG


@needs_pillow
def test_cover_from_another_track_or_the_fallback(sandbox):
    from PIL import Image

    jpeg = jpeg_bytes(sandbox, Image.new("RGB", (50, 50), "green"))
    folder = sandbox / "Album"
    folder.mkdir()
    first = write_bytes(to_text(folder / "01.mp3"), b"\xff\xfb")
    write_bytes(to_text(folder / "02.mp3"), id3(3, [(b"APIC", apic(3, jpeg))]))
    cache = album_art.AlbumCoverCache(cache_dir=to_text(sandbox / "covers"))
    assert cache.ensure_cached(first, 32, 32)

    other = sandbox / "Other"
    other.mkdir()
    bare = write_bytes(to_text(other / "01.mp3"), b"\xff\xfb")
    scan = to_text(other / "scan.jpg")
    Image.new("RGB", (40, 60), "red").save(scan)
    assert cache.ensure_cached(bare, 32, 32) is None
    cache.set_fallback(bare, scan)
    out = cache.ensure_cached(bare, 32, 32)
    result = Image.open(out)
    assert result.getpixel((16, 16))[0] > 200


def test_a_random_picture_is_only_a_fallback(sandbox):
    folder = sandbox / "Music"
    touch(folder, "Album/01.mp3")
    touch(folder, "Album/AlbumArtSmall.jpg")
    touch(folder, "Named/01.mp3")
    touch(folder, "Named/folder.jpg")
    manager = music.MusicManager(folder=to_text(folder))
    album = manager.get_album("Album")
    assert album["cover"] is None and album["weak_cover"].endswith("AlbumArtSmall.jpg")
    assert manager.get_album("Named")["cover"].endswith("folder.jpg")


# -- tags -----------------------------------------------------------------------------

def test_tag_store_keeps_spelling_and_survives_a_restart(sandbox):
    from dornix_dashboard.core.music_tags import TagStore

    store = TagStore()
    assert store.add("album", "Кино", "  Русский   рок ")
    assert not store.add("album", "Кино", "русский рок")
    assert store.add("track", "Mix/01.mp3", "РУССКИЙ РОК")  # reuses the first spelling
    assert store.add("track", "Mix/01.mp3", "dance")
    assert store.tags_of("Mix/01.mp3", "Кино") == ["Русский рок", "dance"]
    assert store.all_tags() == ["Русский рок", "dance"]
    again = TagStore()
    assert again.album_tags("Кино") == ["Русский рок"]
    assert again.toggle("album", "Кино", "Русский рок") is False
    assert TagStore().album_tags("Кино") == []


def test_search_finds_albums_by_tag(library):
    manager = music.MusicManager(folder=to_text(library))
    manager.tags.add("album", "Evening Jazz", "japanese")
    manager.tags.add("track", "Кино - Группа крови (1988)/01 Группа крови.mp3", "Japanese city")
    found = [a["key"] for a in manager.get_albums(query="japan")]
    assert found == ["Evening Jazz", "Кино - Группа крови (1988)"]


def test_four_albums_a_page_get_much_larger_covers():
    from dornix_dashboard.ui.widgets.album_grid import page_layout, tile_layout

    columns, rows, cover, style = page_layout(590, 400, 4, 12, 400)
    assert (columns, rows, style) == (2, 2, "overlay")
    old_cover = tile_layout(590, 400, 50, 12, 75, 150)[2]
    assert cover > old_cover * 1.3
    assert page_layout(1200, 300, 4, 12, 400)[:2] == (4, 1)
    assert page_layout(300, 300, 7, 12, 400)[:2] in ((7, 1), (1, 7))
