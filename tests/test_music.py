import json
import os

import pytest

from dornix_dashboard import config
from dornix_dashboard.core import music
from helpers import touch, wait_for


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
            os.symlink(folder, folder / "Rock" / "loop")
        except OSError:  # Windows without developer mode
            pass
    return folder


def test_scan_skips_hidden_and_follows_loops_once(library):
    manager = music.MusicManager(folder=str(library))
    found = sorted(t["relpath"] for t in manager._all_tracks)
    assert found == sorted(["root.mp3", "Rock/intro.mp3", "Jazz/intro.mp3", "Rock/Песня.mp3"])


def test_legacy_favourites_migrate_once(library):
    favourites = os.path.join(config.DATA_DIR, "favorites.json")
    with open(favourites, "w", encoding="utf-8") as handle:
        json.dump(["root.mp3", "intro.mp3"], handle)
    first = music.MusicManager(folder=str(library))
    assert "root.mp3" in first.favorites and len(first.favorites) == 2
    with open(favourites, encoding="utf-8") as handle:
        saved = json.load(handle)
    assert saved["version"] == 2
    second = music.MusicManager(folder=str(library))
    assert second.favorites == first.favorites and second._loaded_legacy is None


def test_favourite_playlist_and_delete_use_relpaths(library):
    manager = music.MusicManager(folder=str(library))
    assert manager.toggle_favorite("Rock/Песня.mp3") is True
    manager.set_playlist("Rock")
    assert [f["name"] for f in manager.files] == ["intro.mp3", "Песня.mp3"]
    assert manager.delete_file("Jazz/intro.mp3")
    assert not (library / "Jazz" / "intro.mp3").exists()
    assert not manager.delete_file("missing.mp3")


def test_async_rescan(library):
    manager = music.MusicManager(folder=str(library), scan=False)
    counts = []
    manager.rescan_async(on_done=lambda: counts.append(len(manager._all_tracks)))
    assert wait_for(lambda: counts)
    assert counts == [4]


def test_a_damaged_favourites_file_is_kept_aside(library):
    path = touch(config.DATA_DIR, "favorites.json", '{"version": 2, "favorites": ["Rock/in')
    manager = music.MusicManager(folder=str(library))
    manager.toggle_favorite("root.mp3")
    assert os.path.exists(path + ".broken")
    assert music.MusicManager(folder=str(library)).favorites == {"root.mp3"}


def test_old_favourites_wait_for_the_disk(library, sandbox):
    path = touch(config.DATA_DIR, "favorites.json", '["intro.mp3"]')
    music.MusicManager(folder=str(sandbox / "not-mounted"))
    with open(path, encoding="utf-8") as handle:
        assert json.load(handle) == ["intro.mp3"]
