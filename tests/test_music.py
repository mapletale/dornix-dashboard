# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

import json
import os

import pytest
from helpers import touch, wait_for

from dornix_dashboard import config
from dornix_dashboard.core import music
import io
from dornix_dashboard.core.compat import to_text


@pytest.fixture
def library(sandbox):
    folder = sandbox / "Music"
    for path in (
        "root.mp3",
        "Rock/intro.mp3",
        "Jazz/intro.mp3",
        "Rock/Песня.mp3",
        ".hidden.mp3",
        "Rock/notes.txt",
    ):
        touch(folder, path)
    if hasattr(os, "symlink"):
        try:
            os.symlink(to_text(folder), to_text(folder / "Rock" / "loop"))
        except EnvironmentError:  # Windows without developer mode
            pass
    return folder


def test_scan_skips_hidden_and_follows_loops_once(library):
    manager = music.MusicManager(folder=to_text(library))
    found = sorted(t["relpath"] for t in manager._all_tracks)
    assert found == sorted(["root.mp3", "Rock/intro.mp3", "Jazz/intro.mp3", "Rock/Песня.mp3"])


def test_legacy_favourites_migrate_once(library):
    favourites = os.path.join(config.DATA_DIR, "favorites.json")
    with io.open(favourites, "w", encoding="utf-8") as handle:
        handle.write(to_text(json.dumps(["root.mp3", "intro.mp3"])))
    first = music.MusicManager(folder=to_text(library))
    assert "root.mp3" in first.favorites and len(first.favorites) == 2
    with io.open(favourites, encoding="utf-8") as handle:
        saved = json.load(handle)
    assert saved["version"] == 2
    second = music.MusicManager(folder=to_text(library))
    assert second.favorites == first.favorites and second._loaded_legacy is None


def test_favourite_playlist_and_delete_use_relpaths(library):
    manager = music.MusicManager(folder=to_text(library))
    assert manager.toggle_favorite("Rock/Песня.mp3") is True
    manager.set_playlist("Rock")
    assert [f["name"] for f in manager.files] == ["intro.mp3", "Песня.mp3"]
    assert manager.delete_file("Jazz/intro.mp3")
    assert not (library / "Jazz" / "intro.mp3").exists()
    assert not manager.delete_file("missing.mp3")


def test_async_rescan(library):
    manager = music.MusicManager(folder=to_text(library), scan=False)
    counts = []
    manager.rescan_async(on_done=lambda: counts.append(len(manager._all_tracks)))
    assert wait_for(lambda: counts)
    assert counts == [4]


def test_a_damaged_favourites_file_is_kept_aside(library):
    path = touch(config.DATA_DIR, "favorites.json", '{"version": 2, "favorites": ["Rock/in')
    manager = music.MusicManager(folder=to_text(library))
    manager.toggle_favorite("root.mp3")
    assert os.path.exists(path + ".broken")
    assert music.MusicManager(folder=to_text(library)).favorites == {"root.mp3"}


def test_old_favourites_wait_for_the_disk(library, sandbox):
    path = touch(config.DATA_DIR, "favorites.json", '["intro.mp3"]')
    music.MusicManager(folder=to_text(sandbox / "not-mounted"))
    with io.open(path, encoding="utf-8") as handle:
        assert json.load(handle) == ["intro.mp3"]


def test_tags_of_the_wrong_shape_do_not_stop_the_program(sandbox):
    from dornix_dashboard.core.music_tags import TagStore

    touch(config.DATA_DIR, "music_tags.json", '["not", "tags"]')
    assert TagStore().albums == {}
    touch(config.DATA_DIR, "music_tags.json", '{"albums": {"A": "x", "B": ["y"]}}')
    assert TagStore().albums == {"B": ["y"]}
