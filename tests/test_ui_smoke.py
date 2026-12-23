# -*- coding: utf-8 -*-
"""Build the whole interface on the headless Tk stand-in and drive it.

This does not check pixels; it catches wiring mistakes (a missing comma, a
renamed method, a callback on the wrong thread) that only show up when the
screens are actually created and used.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import time
import tkinter

import pytest
from helpers import touch

from dornix_dashboard import config
from dornix_dashboard.core import mainthread
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.compat import to_text


@pytest.fixture
def app(sandbox, monkeypatch):
    touch(config.MOVIES_DIR, "F/f.mkv")
    touch(config.MUSIC_DIR, "a.mp3")
    touch(config.RECIPES_DIR, "bad.json", "{bad")
    from dornix_dashboard.core import global_hotkey as gh

    monkeypatch.setattr(gh.GlobalHotkeyManager, "start", lambda self: None)
    monkeypatch.setattr(gh.GlobalHotkeyManager, "stop", lambda self: None)
    from dornix_dashboard.core import mixer

    monkeypatch.setattr(mixer, "installed_backends", list)
    from dornix_dashboard.ui.app import Dashboard

    del tkinter.ERRORS[:]
    dashboard = Dashboard(log_path=to_text(sandbox / "x.log"))
    tkinter.run_after(2)
    yield dashboard
    try:
        dashboard.shutdown(run_exit_command=False)
    except SystemExit:
        pass
    assert not tkinter.ERRORS, 'exceptions in Tk callbacks: {!r}'.format(tkinter.ERRORS)


def settle():
    tkinter.run_after(2)
    time.sleep(0.05)
    mainthread.drain()
    tkinter.run_after(1)


def test_every_screen_builds(app):
    for key in config.ENABLED_VIEWS:
        app.show_view(key)
        settle()
        assert key in app.views


def test_volume_buttons_hidden_without_mixer(app):
    assert app.volume is None


def test_music_then_radio_then_video(app):
    app.show_view("music")
    settle()
    music_view = app.views["music"]
    music_view.play_index(0)
    mainthread.drain()
    assert app.engine.source == "music"
    app.show_view("radio")
    settle()
    if config.RADIO_STATIONS:
        app.views["radio"].play_default()
        mainthread.drain()
        assert app.engine.source == "radio"
    app.show_view("video")
    settle()
    video_view = app.views["video"]
    video_view.manager.scan_library()
    film = video_view.manager.list_category("Movies")[0]
    video_view._activate_item(film)
    mainthread.drain()
    assert app.video_player.is_active()
    assert app.engine.source is None  # audio stopped for the film
    app._hotkey_pause()
    assert app.video_player.is_paused()
    app._hotkey_stop()
    mainthread.drain()
    assert not app.video_player.is_active()


def test_broken_recipe_shows_warning(app):
    app.show_view("recipes")
    settle()
    view = app.views["recipes"]
    view.edit_recipe()
    assert "not valid JSON" in view.warning_label._cfg.get("text", "")


def test_timer_finishes_and_disappears(app):
    timer_id = app.timers.start_minute(0)
    assert app.timers.get_running()
    app.timers.tick(app.timers.timers[timer_id].deadline + 1)
    mainthread.drain()
    assert not app.timers.get_running()


def test_grid_alphabet_and_paging(app):
    app.show_view("video")
    settle()
    grid = app.views["video"].grid
    items = [
        {"path": '/p/{}'.format(i), "name": name, "type": "file", "watched": i % 2, "image": None}
        for i, name in enumerate(["Альфа", "Бета", "Alpha", "Beta", "9 songs"] * 8)
    ]
    grid.set_items(items, alphabetical=True)
    assert {"A", "B", "А", "Б"} <= set(grid.letter_buttons)
    grid.next_page()
    grid.select_path("/p/9")
    assert grid.total_pages >= 1


def test_key_helpers():
    from dornix_dashboard.ui.app import parse_size, tk_key_sequence

    assert tk_key_sequence("Control+space") == "<Control-KeyPress-space>"
    assert tk_key_sequence("Hyper+x") is None
    assert parse_size("1366x768") == (1366, 768)
    assert parse_size("junk") is None


@pytest.mark.parametrize("size", ["800x480", "1366x768", "1920x1080", "3840x2160", "1080x1920"])
def test_layout_scales_to_any_screen(size):
    from dornix_dashboard.core import theme
    from dornix_dashboard.ui.app import parse_size

    width, height = parse_size(size)
    theme.init(width, height)
    assert theme.SCALE > 0
    assert theme.GRID_COLS >= 2 and theme.GRID_ROWS >= 1


def test_stream_tab_plays_remembers_and_reports_errors(app, monkeypatch):
    from dornix_dashboard.ui.views.video_view import TAB_MOVIES, TAB_STREAM

    monkeypatch.setattr(config, "STREAM_URLS", [("PC", "http://pc:8080/s")], raising=False)
    app.show_view("video")
    settle()
    view = app.views["video"]
    view.switch_tab(TAB_STREAM)
    settle()
    panel = view.stream_panel
    assert panel.winfo_ismapped() and not view.grid.winfo_ismapped()

    panel.url_var.set("file:///x.mkv")
    panel.play_typed()
    assert panel.status.cget("fg") == T.WARNING and not app.video_player.is_active()

    panel.url_var.set("192.168.1.5:8080/live")
    panel.play_typed()
    mainthread.drain()
    assert app.video_player.is_active()
    assert app.video_player.current_path == "http://192.168.1.5:8080/live"
    assert view.stream_history.recent()[0]["url"] == "http://192.168.1.5:8080/live"

    app._hotkey_stop()
    mainthread.drain()
    assert not app.video_player.is_active()

    # One that worked stays listed when it fails later; a new one that
    # never played is dropped again.
    view.play_stream("http://192.168.1.5:8080/live")
    app.video_player.player.em.fire("error")
    mainthread.drain()
    assert panel.status.cget("fg") == T.WARNING
    view.play_stream("http://typo:8080/x")
    app.video_player.player.em.fire("error")
    mainthread.drain()
    assert [i["url"] for i in view.stream_history.recent()] == ["http://192.168.1.5:8080/live"]

    # A saved address is not copied into the recent list.
    view.play_stream("http://pc:8080/s", "PC")
    assert [i["url"] for i in view.stream_history.recent()] == ["http://192.168.1.5:8080/live"]
    app._hotkey_stop()
    mainthread.drain()

    view.switch_tab(TAB_MOVIES)
    settle()
    assert not panel.winfo_ismapped() and view.grid.winfo_ismapped()


def test_timer_tile_turns_into_a_countdown_and_back(app):
    app.show_view("timers")
    settle()
    view = app.views["timers"]
    view.refresh()
    tile = view.minute_tiles[0]
    assert tile._running_id is None
    view._start(app.timers.start_minute, 0)
    assert tile._running_id is not None
    view._stop(tile._running_id)
    assert tile._running_id is None
    assert len(view.interval_tiles) >= 2


def test_close_and_exit_buttons_are_in_the_system_header(app):
    """Regression: at 1024x600 they were pushed off the bottom of the card."""
    app.show_view("system")
    settle()
    view = app.views["system"]
    header = view.winfo_children()[0]
    from dornix_dashboard.ui.components import Button

    captions = [
        child.label.cget("text") for child in header.winfo_children() if isinstance(child, Button)
    ]
    assert "Close dashboard" in captions


def test_music_albums_play_browse_and_continue(app):
    for path in ("A - First/01 One.mp3", "A - First/02 Two.mp3", "B - Second/CD1/01 Uno.mp3",
                 "B - Second/CD2/01 Dos.mp3"):
        touch(config.MUSIC_DIR, path)
    app.show_view("music")
    settle()
    view = app.views["music"]
    view.reload_library()
    settle()
    keys = [item["key"] for item in view.grid.items]
    assert keys[:2] == ["A - First", "B - Second"] and keys[-1] == "__unsorted__"

    # A tap on a cover plays the album and opens its tracks.
    view._on_album_tap(view.grid.items[0])
    mainthread.drain()
    assert view.mode == "album" and view.queue_key == "A - First"
    assert app.engine.source == "music" and view.current_relpath == "A - First/01 One.mp3"
    assert view.grid.playing_key == "A - First"

    # Browsing another album does not change what plays next.
    view.show_albums()
    view.open_list("B - Second")
    assert [row["display"] for row in view.items] == ["Uno", "Dos"]
    view.next_track()
    assert view.current_relpath == "A - First/02 Two.mp3"

    # Repeat all wraps inside the album.
    view.repeat = "all"
    view._track_ended()
    assert view.current_relpath == "A - First/01 One.mp3"

    # The panel leads back to the playing album; favourites get their page.
    view.open_playing_album()
    assert view.page_key == "A - First"
    view._toggle_favorite()
    view.open_list("__favourites__")
    assert [row["relpath"] for row in view.items] == ["A - First/01 One.mp3"]

    # Searching the wall finds albums by a track name.
    view.show_albums()
    view.search_entry.get = lambda: "dos"
    view._on_search()
    assert [item["key"] for item in view.grid.items] == ["B - Second"]
    view.stop()
    assert view.current_relpath is None and view.grid.playing_key is None


def test_music_panel_more_and_tags(app):
    touch(config.MUSIC_DIR, "Jp - Winter/01 Snow.mp3")
    app.show_view("music")
    settle()
    view = app.views["music"]
    view.reload_library()
    settle()
    view._on_album_tap(view.grid.items[0])
    mainthread.drain()
    view.show_more()
    view._toggle_favorite()
    assert view.manager.is_favorite("Jp - Winter/01 Snow.mp3")
    view.show_tag_editor()
    assert view.tag_scope == "album"
    view.tag_entry.get = lambda: "japanese"
    view._add_typed_tag()
    assert view.manager.tags.album_tags("Jp - Winter") == ["japanese"]
    view.show_player()
    assert "japanese" in view.tags_label.cget("text")
    view._more_stop()
    assert view.current_relpath is None


@pytest.fixture
def album(app):
    for number in range(8):
        touch(config.MUSIC_DIR, "Album/0%d Song.mp3" % number)
    app.show_view("music")
    settle()
    view = app.views["music"]
    view.reload_library()
    settle()
    view.open_list("Album")
    view.play_index(0)
    return view


def end_of_track(app, length=100000, elapsed=100000):
    app.engine.player.length, app.engine.player.time = length, elapsed
    app.engine.player.em.fire("end")
    mainthread.drain()


def test_music_stops_when_nothing_plays(app, album):
    from dornix_dashboard.ui.views.music_view import MAX_FAILURES

    # The disk goes away in the middle of the second song.
    end_of_track(app)
    end_of_track(app, elapsed=40000)
    for _failure in range(MAX_FAILURES):
        assert app.engine.is_active()
        end_of_track(app, length=0, elapsed=0)
    assert not app.engine.is_active()
    assert "Could not play" in album.now_label.cget("text")
    # The play button goes back to the song that broke off.
    assert album.resume == {"relpath": "Album/01 Song.mp3", "position": 40.0}


def test_one_bad_file_is_skipped(app, album):
    end_of_track(app, length=0, elapsed=0)
    end_of_track(app)
    assert app.engine.is_active() and album.current_relpath == "Album/02 Song.mp3"
    assert album._failures == 0


def test_music_continues_after_the_radio(app, album):
    app.engine.player.time = 33000
    album._tick_progress()
    app.engine.play_radio("http://radio", "R")
    assert album.resume == {"relpath": "Album/00 Song.mp3", "position": 33.0}
    # Changing a mode meanwhile keeps the place on disk too.
    album._cycle_repeat()
    assert album.saved["relpath"] == "Album/00 Song.mp3" and album.saved["position"] == 33.0
    album.toggle_play()
    assert app.engine.source == "music" and album.current_relpath == "Album/00 Song.mp3"
    album.stop()
    assert album.resume is None and album.current_relpath is None


def test_a_film_that_does_not_open_says_so(app):
    app.show_view("video")
    settle()
    view = app.views["video"]
    view.manager.scan_library()
    item = view.manager.list_category("Movies")[0]
    view.selected_path = item["path"]
    view._activate_item(item)
    player = view.player.player
    player.length = 0
    player.media.get_duration = lambda: 0
    player.em.fire("end")
    mainthread.drain()
    assert "Could not play" in view.detail.status_label.cget("text")
    assert view.manager.get_current_progress(item["path"])[0] is False  # not watched


def test_an_alarm_closes_the_film_and_the_stop_key_stops_it(app):
    app.video_player.play("/v/a.mkv")
    app.alarms.ring("07:00")
    # The film would hide the card with the Stop button.
    assert not app.video_player.is_active() and app.alarms.ringing
    app._hotkey_stop()
    assert not app.alarms.ringing and not app.engine.is_active()


def test_the_idle_screen_never_covers_a_ringing_alarm(app):
    from dornix_dashboard.core.ambient import MODE_IDLE, MODE_NONE

    app.ambient.last_activity -= 10 ** 6
    app.ambient._tick()
    assert app.ambient.mode == MODE_IDLE
    app.alarms.ring("07:00")
    app.ambient.last_activity -= 10 ** 6
    app.ambient._tick()
    assert app.ambient.mode is MODE_NONE
    app.alarms.stop()
