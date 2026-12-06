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
