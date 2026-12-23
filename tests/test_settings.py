# -*- coding: utf-8 -*-
"""The Settings screen: parsing, saving into the personal file, the UI."""

from __future__ import absolute_import, division, print_function, unicode_literals

import os
import tkinter

import pytest

from dornix_dashboard import config
from dornix_dashboard.core import settings_store as store
import io
from dornix_dashboard.core.compat import to_text

P = store.parse_value
F = store.BY_KEY


@pytest.fixture
def personal(tmp_path, monkeypatch):
    path = tmp_path / "personal.py"
    path.write_text(
        '# my file\nVIDEO_DIR = "/srv/media"\nRSS_FEEDS.append("https://example.com/a.xml")\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "PERSONAL_CONFIG", to_text(path))
    return path


def invalid(key, raw):
    with pytest.raises(store.Invalid):
        P(F[key], raw)
    return True


def test_values_come_from_the_file_not_derived(personal):
    values = store.current_values()
    assert values["VIDEO_DIR"] == "/srv/media"
    assert values["MOVIES_DIR"] is None  # not the derived path
    assert "https://example.com/a.xml" in values["RSS_FEEDS"]


def test_every_field_round_trips(personal):
    values = store.current_values()
    for field in store.FIELDS:
        shown = store.format_value(field, values[field.key])
        if values[field.key] in (None, "", []):
            continue
        assert store._normal(P(field, shown)) == store._normal(values[field.key]), field.key


@pytest.mark.parametrize(
    "key, raw, expected",
    [
        ("WINDOW_SIZE", "1366 x 768", "1366x768"),
        ("WINDOW_SIZE", "1366×768", "1366x768"),
        ("SCREEN_SIZE", "Auto", "auto"),
        ("UI_SCALE", "auto", "auto"),
        ("UI_SCALE", "1,25", 1.25),
        ("WEATHER_COORDS", "51.5, -0.12", (51.5, -0.12)),
        ("WEATHER_COORDS", "  ", None),
        ("RSS_FEEDS", "https://a/x\n\n http://b/y \n", ["https://a/x", "http://b/y"]),
        (
            "RADIO_STATIONS",
            "Радио | http://s/1\nJazz|https://j",
            [("Радио", "http://s/1"), ("Jazz", "https://j")],
        ),
        ("TIMERS", "3, 5 10", [3, 5, 10]),
        ("MIXER_BACKENDS", "pactl\namixer", ["pactl", "amixer"]),
        ("VOLUME_CONTROL", "auto", "auto"),
        ("OWM_API_KEY", "", ""),
    ],
)
def test_parse_good_values(key, raw, expected):
    assert P(F[key], raw) == expected


@pytest.mark.parametrize(
    "key, raw",
    [
        ("WINDOW_SIZE", "big"),
        ("UI_SCALE", "9"),
        ("WEATHER_COORDS", "north"),
        ("WEATHER_COORDS", "100, 0"),
        ("RSS_FEEDS", "not a url"),
        ("RADIO_STATIONS", "Radio http://x"),
        ("TIMERS", "3, five"),
        ("TIMERS", "0"),
        ("HOTKEYS", "Control+q = explode"),
        ("HOTKEYS", "Hyper+q = stop"),
        ("HOTKEYS", "Control+q = stop\nControl+q = pause"),
        ("VOLUME_STEP", "0"),
        ("VIDEO_DIR", ""),
        ("ENABLED_VIEWS", []),
        ("MIXER_BACKENDS", "pulseaudio"),
    ],
)
def test_parse_rejects_bad_values(key, raw):
    assert invalid(key, raw)


def test_hotkeys_keep_their_descriptions():
    parsed = P(F["HOTKEYS"], "Control+q = stop\nControl+Shift+Right = seek_fwd")
    assert parsed[0] == ("Control+q", "stop", "stop playback")
    assert parsed[1][:2] == ("Control+Shift+Right", "seek_fwd")


def test_start_view_must_be_enabled():
    _values, errors = store.parse_all({"START_VIEW": "radio", "ENABLED_VIEWS": ["home", "video"]})
    assert "START_VIEW" in errors


def test_save_keeps_hand_written_lines_and_writes_only_changes(personal):
    values = store.current_values()
    values.update(
        MUSIC_DIR="/srv/Музыка", WEATHER_COORDS=(1.5, 2.0), RADIO_STATIONS=[("Радио", "http://s/1")]
    )
    store.save(values)
    text = personal.read_text(encoding="utf-8")
    assert text.startswith("# my file\nVIDEO_DIR") and "RSS_FEEDS.append" in text
    block = text.split(store.BLOCK_START)[1]
    assert "MUSIC_DIR" in block and "VIDEO_DIR" not in block and "RSS_FEEDS" not in block
    result = store.evaluate(text)
    assert result["MUSIC_DIR"] == "/srv/Музыка"
    assert tuple(result["WEATHER_COORDS"]) == (1.5, 2.0)
    assert result["RADIO_STATIONS"][0][0] == "Радио"
    store.save(values)
    assert personal.read_text(encoding="utf-8").count(store.BLOCK_START) == 1


def test_block_disappears_when_nothing_differs(personal):
    values = store.current_values()
    store.save(dict(values, TIMERS=[1, 2]))
    store.save(values)
    text = personal.read_text(encoding="utf-8")
    assert store.BLOCK_START not in text and text.startswith("# my file")


def test_new_file_is_created_with_header(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PERSONAL_CONFIG", None)
    monkeypatch.setattr(config, "CONFIG_DIR", to_text(tmp_path / "cfg"))
    path = store.save(dict(store.current_values(), TIMERS=[1, 2]))
    with io.open(path, encoding="utf-8") as handle:
        text = handle.read()
    assert path == os.path.join(to_text(tmp_path / "cfg"), "config.py")
    assert "TIMERS = [1, 2]" in text and text.startswith("# -*- coding")


@pytest.fixture
def restore_config():
    import copy

    saved = {k: copy.deepcopy(getattr(config, k)) for k in dir(config) if k.isupper()}
    yield
    for key, value in saved.items():
        setattr(config, key, value)


def test_saved_file_loads_through_config(personal, restore_config):
    store.save(dict(store.current_values(), UI_SCALE=1.5, FULLSCREEN=False))
    assert config._load_personal_config(to_text(personal))  # same loader as at start-up
    assert config.UI_SCALE == 1.5 and config.FULLSCREEN is False


def test_round_trip_with_a_coding_line_and_cyrillic(tmp_path, monkeypatch, restore_config):
    """Like the netbook's own config_local.py: a coding line, Russian
    comments, own coordinates. Saved values must be what the Settings
    screen shows afterwards and what a restarted program uses."""
    path = tmp_path / "config_local.py"
    path.write_text(
        "# -*- coding: utf-8 -*-\n# Личные настройки нетбука\n"
        "WEATHER_COORDS = (59.9343, 30.3351)\nVIDEO_DIR = '/home/anna/Видео'\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "PERSONAL_CONFIG", to_text(path))
    before = store.current_values()
    assert before["WEATHER_COORDS"] == (59.9343, 30.3351)  # read from the file, not defaults
    store.save(dict(before, IDLE_SCREEN_ENABLED=False, WEATHER_CITY="london"))
    after = store.current_values()
    assert after["IDLE_SCREEN_ENABLED"] is False
    assert after["WEATHER_CITY"] == "london"
    assert after["VIDEO_DIR"] == "/home/anna/Видео"
    assert "Личные настройки" in path.read_text(encoding="utf-8")  # hand-written lines kept
    assert config._load_personal_config(to_text(path))  # what a restart does
    assert config.IDLE_SCREEN_ENABLED is False and config.WEATHER_CITY == "london"
    assert config._weather_location(config.WEATHER_CITY, config.WEATHER_COORDS) == (
        51.5074,
        -0.1278,
    )


@pytest.fixture
def app(sandbox, personal, monkeypatch):
    from dornix_dashboard.core import global_hotkey as gh
    from dornix_dashboard.core import mixer

    monkeypatch.setattr(gh.GlobalHotkeyManager, "start", lambda self: None)
    monkeypatch.setattr(gh.GlobalHotkeyManager, "stop", lambda self: None)
    monkeypatch.setattr(mixer, "installed_backends", list)
    monkeypatch.setattr(config, "ENABLED_VIEWS", ["home", "video"])
    del tkinter.ERRORS[:]
    from dornix_dashboard.ui.app import Dashboard

    dashboard = Dashboard(log_path=to_text(sandbox / "x.log"))
    yield dashboard
    try:
        dashboard.shutdown(run_exit_command=False)
    except SystemExit:
        pass
    assert not tkinter.ERRORS


def test_settings_screen_edit_validate_save_restart(app, personal, monkeypatch):
    assert "settings" in app.nav_buttons  # even though ENABLED_VIEWS omits it
    app.show_view("settings")
    tkinter.run_after(2)
    view = app.views["settings"]
    for title, _fields in store.SECTIONS:
        view.show_section(title)
    editors = view.editors
    assert editors["VIDEO_DIR"].get() == "/srv/media"

    editors["UI_SCALE"].set("huge")
    assert view.save() is False
    assert editors["UI_SCALE"].message._cfg["text"] and view.current_section == "Screen"

    editors["UI_SCALE"].set("1.5")
    editors["TIMERS"].set("1, 2, 3")
    editors["ICON_STYLE"].options[1][1].flip()
    assert editors["ICON_STYLE"].get() == "ascii"
    tkinter.filedialog.RESULT = to_text(personal.parent)
    editors["DATA_DIR"]._browse()
    assert view.save() is True
    saved = store.evaluate(personal.read_text(encoding="utf-8"))
    assert saved["UI_SCALE"] == 1.5 and saved["TIMERS"] == [1, 2, 3]
    assert saved["ICON_STYLE"] == "ascii" and saved["DATA_DIR"] == to_text(personal.parent)

    editors["UI_SCALE"].set("2")
    view.load()  # undo: back to what is saved
    assert editors["UI_SCALE"].get() == "1.5"

    calls = []
    monkeypatch.setattr(os, "execve", lambda exe, argv, env: calls.append((argv, env)))
    with pytest.raises(SystemExit):
        view.restart()
    argv, env = calls[0]
    assert argv[1:3] == ["-m", "dornix_dashboard"]
    assert os.path.isdir(os.path.join(env["PYTHONPATH"].split(os.pathsep)[0], "dornix_dashboard"))
    assert all(isinstance(part, str) for part in argv)


def test_saving_over_a_file_with_a_mistake(personal):
    personal.write_text('VIDEO_DIR = "/srv/media\n', encoding="utf-8")
    assert store.file_error()
    store.save({"UI_SCALE": 1.5})
    assert store.file_error() is None
    assert store.evaluate(personal.read_text(encoding="utf-8"))["UI_SCALE"] == 1.5
    kept = personal.parent / (personal.name + ".broken")
    assert "/srv/media" in kept.read_text(encoding="utf-8")


def test_saving_keeps_permissions_and_links(tmp_path):
    real = tmp_path / "real.py"
    real.write_text("X = 1\n", encoding="utf-8")
    os.chmod(str(real), 0o600)
    link = tmp_path / "config.py"
    os.symlink(str(real), str(link))
    store.save({"UI_SCALE": 1.5}, to_text(link))
    assert os.path.islink(str(link)) and "UI_SCALE" in real.read_text(encoding="utf-8")
    assert os.stat(str(real)).st_mode & 0o777 == 0o600


def test_hand_written_values_of_an_odd_shape_are_shown():
    for key, value in (
        ("RADIO_STATIONS", [("Jazz", "http://x", "extra"), "http://y"]),
        ("HOTKEYS", [("Control+q", "quit")]),
        ("TIMERS", [(), 5]),
        ("UI_SCALE", float("inf")),
    ):
        store.format_value(store.BY_KEY[key], value)
