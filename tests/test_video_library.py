# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

import os

import pytest
from helpers import touch

from dornix_dashboard import config


@pytest.fixture
def manager(sandbox):
    for path in (
        "Movies/Film A (2010)/a.mkv",
        "Movies/Фильм Б/b.mkv",
        "Series/Show/Season 1/S01E01.mkv",
        "Series/Show/Season 1/S01E02.mkv",
        "Series/Show/Season 1/S01E10.mkv",
        "Series/Show/Season 2/S02E01.mkv",
        "Series/Show/Season 10/S10E01.mkv",
        "Series/Show/extra.mkv",
        "Series/24/01.mkv",
    ):
        touch(config.VIDEO_DIR, path)
    from dornix_dashboard.core.video import VideoManager

    vm = VideoManager()
    result = vm.scan_library()
    assert isinstance(result, tuple) and result[0] >= 9
    return vm


def names(items):
    return [os.path.basename(item["path"]) for item in items]


def test_films_and_episode_order(manager):
    assert len(manager.list_category("Movies")) == 2
    episodes = manager.list_episodes("Show")
    assert names(episodes)[:5] == [
        "S01E01.mkv",
        "S01E02.mkv",
        "S01E10.mkv",
        "S02E01.mkv",
        "S10E01.mkv",
    ]
    seasons = [s["season"] for s in manager.get_seasons("Show")]
    assert seasons[:3] == [1, 2, 10] and seasons[-1] is None
    assert names(manager.list_episodes("Show", None)) == ["extra.mkv"]
    following = manager.get_next_episode(episodes[2])
    assert following["path"].endswith("S02E01.mkv")


def test_number_named_show_is_not_a_season(manager):
    episodes = manager.list_episodes("24")
    assert episodes and episodes[0]["season"] is None


def test_progress_and_continue_watching(manager):
    film = manager.list_category("Movies")[0]
    manager.mark_started(film, 0)
    assert not any(c["path"] == film["path"] for c in manager.get_continue_watching())
    manager.save_progress(film["path"], 600)
    assert any(c["path"] == film["path"] for c in manager.get_continue_watching())
    manager.mark_started(film, 0)
    assert manager.get_current_progress(film["path"])[1] == 600
    watched, _ = manager.finish_playback(dict(film, meta={}), 95, player_duration=100)
    assert watched is True


def test_series_in_progress_filter(manager):
    assert manager.list_series(watch_filter="in_progress") == []
    first = manager.list_episodes("Show")[0]
    manager.save_progress(first["path"], 300)
    assert [s["name"] for s in manager.list_series(watch_filter="in_progress")] == ["Show"]


def scan_again():
    from dornix_dashboard.core.video import VideoManager

    manager = VideoManager()
    return manager, manager.scan_library()


def test_a_poster_added_later_is_found(manager):
    folder = os.path.join(config.MOVIES_DIR, "Film A (2010)")
    touch(folder, "poster.jpg")
    os.utime(folder, (2000000000, 2000000000))
    manager.scan_library()
    film = [i for i in manager.list_category("Movies") if "Film A" in i["path"]][0]
    assert film["image"].endswith("poster.jpg")


def test_names_in_an_old_code_page_do_not_stop_the_scan(manager):
    folder = os.path.join(config.MOVIES_DIR, "Film A (2010)").encode("utf-8")
    try:
        os.mkdir(os.path.join(folder, b"\xd4\xe8\xeb\xfc\xec"))
        open(os.path.join(folder, b"\xcf\xe5\xf1\xed\xff.mkv"), "wb").close()
    except EnvironmentError:
        pytest.skip("this file system only takes UTF-8 names")
    again, result = scan_again()
    assert isinstance(result, tuple) and len(again.list_category("Movies")) == 2


def test_an_unreadable_folder_is_not_a_deletion(manager, monkeypatch):
    from dornix_dashboard.core import compat

    listing = compat.list_names

    def failing(folder):
        if folder.endswith("Season 1"):
            raise EnvironmentError(5, "Input/output error")
        return listing(folder)

    monkeypatch.setattr(compat, "list_names", failing)
    again, _result = scan_again()
    assert len([e for e in again.list_episodes("Show") if e["season"] == 1]) == 3


def test_a_damaged_library_is_set_aside(sandbox):
    from dornix_dashboard.core.database import DatabaseManager

    with open(config.DATABASE_FILE, "wb") as handle:
        handle.write(b"SQLite format 3\x00" + b"\xff" * 5000)
    database = DatabaseManager()
    assert database.db_path == config.DATABASE_FILE
    assert database.get_existing_paths() == {}
    assert os.path.exists(config.DATABASE_FILE + ".broken")


def test_without_a_place_for_the_library_the_program_still_starts(sandbox, monkeypatch):
    from dornix_dashboard.core.database import DatabaseManager

    monkeypatch.setattr(config, "DATABASE_FILE", os.path.join(config.DATA_DIR, "no", "library.db"))
    assert DatabaseManager().get_existing_paths() == {}
