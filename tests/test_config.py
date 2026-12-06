import os

import pytest

from dornix_dashboard import config


@pytest.fixture
def fresh_config(monkeypatch):
    """Undo whatever a test does to the config module."""
    saved = {k: getattr(config, k) for k in dir(config) if k.isupper()}
    saved["RSS_FEEDS"] = list(config.RSS_FEEDS)
    yield config
    for key, value in saved.items():
        setattr(config, key, value)


def test_personal_file_overrides_and_extends(tmp_path, fresh_config):
    personal = tmp_path / "personal.py"
    personal.write_text(
        'VIDEO_DIR = "~/films"\nRSS_FEEDS.append("x")\n'
        'OWM_API_KEY = "k"\nWEATHER_COORDS = (1, 2)\n',
        encoding="utf-8",
    )
    feeds = len(config.RSS_FEEDS)
    config.MOVIES_DIR = config.SERIES_DIR = None
    config.WEATHER_ENABLED = True
    assert config._load_personal_config(str(personal))
    config._finish()
    expected = os.path.join(os.path.expanduser("~/films"), config.MOVIES_SUBDIR)
    assert os.path.normpath(expected) == os.path.normpath(config.MOVIES_DIR)
    assert len(config.RSS_FEEDS) == feeds + 1
    assert config.WEATHER_ENABLED


def test_broken_personal_file_is_not_fatal(tmp_path, fresh_config):
    personal = tmp_path / "broken.py"
    personal.write_text("this is not python\n", encoding="utf-8")
    assert not config._load_personal_config(str(personal))


def test_weather_needs_key_and_place(fresh_config):
    config.OWM_API_KEY = ""
    config.WEATHER_ENABLED = True
    config._finish()
    assert not config.WEATHER_ENABLED


def test_no_secret_in_defaults():
    assert not config.OWM_API_KEY


# An absolute folder on the machine running the tests ("/x" is not
# absolute on Windows since Python 3.13).
SOME_DIR = os.path.abspath(os.path.join(os.sep, "x", "cfg"))


@pytest.mark.parametrize(
    "platform, env, expected",
    [
        ("linux", {"XDG_CONFIG_HOME": SOME_DIR}, os.path.join(SOME_DIR, "dornix-dashboard")),
        (
            "win32",
            {"APPDATA": "C:/Users/me/AppData/Roaming"},
            os.path.join("C:/Users/me/AppData/Roaming", "dornix-dashboard"),
        ),
        (
            "darwin",
            {},
            os.path.join(config.HOME_DIR, "Library", "Application Support", "dornix-dashboard"),
        ),
    ],
)
def test_per_user_folders_follow_the_os(monkeypatch, platform, env, expected):
    monkeypatch.setattr(config.sys, "platform", platform)
    for key in ("XDG_CONFIG_HOME", "APPDATA"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert config._user_dir("config") == expected
