#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Quick self-test of the logic, runnable on the target machine itself.

    dornix-dashboard-selftest          (or: python -m dornix_dashboard.selftest)

(The full test suite is in tests/ and runs with pytest; this file needs
nothing but the program itself, for checking a fresh installation.)

Needs no display, no VLC and no network, and touches none of your files:
everything happens in a temporary folder that is removed afterwards. Each
check prints OK or FAIL; the exit code is the number of failures.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import codecs
import io
import os
import shutil
import sys
import tempfile

from dornix_dashboard.core.compat import ensure_utf8_locale  # noqa: E402

ensure_utf8_locale(module="dornix_dashboard.selftest")

from dornix_dashboard import config  # noqa: E402

# Python 2 prints unicode with the terminal's encoding, and with ASCII when
# the output goes to a pipe or a log file; the checks have non-Latin names.
if sys.version_info[0] == 2:
    sys.stdout = codecs.getwriter(sys.stdout.encoding or "utf-8")(sys.stdout, "replace")

TMP = tempfile.mkdtemp(prefix="dashboard_selftest_")
config.DATA_DIR = os.path.join(TMP, "data")
config.STATE_DIR = config.DATA_DIR
config.CACHE_DIR = config.DATA_DIR
config.DATABASE_FILE = os.path.join(TMP, "library.db")
config.VIDEO_DIR = os.path.join(TMP, "Videos")
config.MOVIES_DIR = os.path.join(config.VIDEO_DIR, "Movies")
config.SERIES_DIR = os.path.join(config.VIDEO_DIR, "Series")
config.RECIPES_DIR = os.path.join(TMP, "recipes")
config.MUSIC_DIR = os.path.join(TMP, "music")
config.THUMBS_DIR = os.path.join(TMP, "thumbs")
config.FLAG_DIR = os.path.join(TMP, "run")
# Example recipes would land in the test folder and change its contents.
config.RECIPES_SAMPLES_ON_START = False
for folder in (config.DATA_DIR, config.RECIPES_DIR, config.MUSIC_DIR):
    os.makedirs(folder)

FAILURES = []


def check(name, condition):
    print(("OK    " if condition else "FAIL  ") + name)
    if not condition:
        FAILURES.append(name)


def section(title):
    print('\n== {} =='.format(title))


def touch(relative):
    path = os.path.join(config.VIDEO_DIR, *relative.split("/"))
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    open(path, "wb").close()


def test_config():
    section("Settings")
    from dornix_dashboard import config as defaults

    print("  settings file: %s" % (defaults.PERSONAL_CONFIG or "none"))
    path = os.path.join(TMP, "personal.py")
    with io.open(path, "w", encoding="utf-8") as handle:
        handle.write(
            'VIDEO_DIR = "~/films"\nRSS_FEEDS.append("x")\n'
            'OWM_API_KEY = "k"\nWEATHER_COORDS = (1, 2)\n'
        )
    feeds = len(defaults.RSS_FEEDS)
    saved = dict((k, getattr(defaults, k)) for k in dir(defaults) if k.isupper())
    try:
        # As at start-up: derived values not yet filled in.
        defaults.MOVIES_DIR = defaults.SERIES_DIR = None
        defaults.WEATHER_ENABLED = True
        check("personal file loads", defaults._load_personal_config(path))
        defaults._finish()
        check(
            "~ expanded and subfolders derived",
            os.path.join(os.path.expanduser("~/films"), defaults.MOVIES_SUBDIR)
            == defaults.MOVIES_DIR,
        )
        check("defaults can be extended", len(defaults.RSS_FEEDS) == feeds + 1)
        check("weather on with key and place", defaults.WEATHER_ENABLED)
        with io.open(path, "w", encoding="utf-8") as handle:
            handle.write("this is not python\n")
        check("broken file is not fatal", not defaults._load_personal_config(path))
    finally:
        for key, value in saved.items():
            setattr(defaults, key, value)


def test_text():
    section("Python and text")
    from dornix_dashboard.core.compat import PY2, to_text

    print('Python {}'.format(sys.version.split()[0]))
    check("running on Python 2.7", PY2 and sys.version_info >= (2, 7))
    check("bytes decode", to_text("Борщ".encode("utf-8")) == "Борщ")
    check("broken bytes do not raise", "\ufffd" in to_text(b"\xff\xfe abc", "utf-8"))
    check("exception text", "Файл" in to_text(OSError("Файл")))
    check("None is empty", to_text(None) == "")


def test_recipes():
    section("Recipes")
    from dornix_dashboard.core import recipes
    from dornix_dashboard.core.recipes_legacy import _RANGE_RE, BULLET_RE

    manager = recipes.RecipeManager(config.RECIPES_DIR)
    name, error = manager.save(
        {"title": "Борщ", "ingredients": [{"amount": 2, "name": "свёкла"}], "steps": ["Варить"]}
    )
    check("Cyrillic title saves", error is None and name == "борщ.json")
    again, error = manager.save(manager.get_recipe(manager.index_of(name)), filename=name)
    check(
        "saving again keeps the file",
        error is None and again == name and os.path.exists(os.path.join(config.RECIPES_DIR, name)),
    )
    renamed, error = manager.save({"title": "Борщ зелёный"}, filename=name)
    check(
        "rename removes only the old file",
        manager.files == [renamed] and renamed == "борщ_зелёный.json",
    )

    broken = recipes.parse_json('{"title": "x", "tags": " ", "ingredients": {"a": 1}}', "x.json")
    check("odd JSON does not crash", broken["error"] is None)
    invalid = recipes.parse_json("{oops", "bad.json")
    check("invalid JSON reports an error", bool(invalid["error"]))

    check("bullet regex", BULLET_RE.match("• мука") is not None and BULLET_RE.match("u2 x") is None)
    check("range regex", _RANGE_RE.match("123") is None and _RANGE_RE.match("1–3") is not None)

    from dornix_dashboard.convert_recipes import split_ingredient

    check(
        "converter: 3 eggs",
        split_ingredient("3 eggs") == {"amount": 3.0, "unit": None, "name": "eggs"},
    )
    check("converter: Мука - 300 г", split_ingredient("Мука - 300 г")["unit"] == "г")


def test_timers():
    section("Timers")
    from dornix_dashboard.core.timers import TimerService

    class Sounds(object):
        def __init__(self):
            self.calls = []

        def play_file(self, path):
            self.calls.append("file")

        def play_alarm(self, **kwargs):
            self.calls.append("alarm")

        def beep(self, kind="start"):
            self.calls.append(kind)

    class Bus(object):
        def emit(self, *args, **kwargs):
            pass

    sounds = Sounds()
    finished = []
    service = TimerService(
        sounds,
        Bus(),
        [(60, "Tea", 0, 1)],
        countdown_sound="/none.wav",
        on_finished=finished.append,
        start_thread=False,
        persist=False,
        intervals=[(60, "Waffles", 30, 0)],
    )
    timer_id = service.start_minute(0)
    check("start beeps", sounds.calls[-1] == "start")
    check("a second tap does not start it twice", service.start_minute(0) == timer_id)
    service.tick(service.timers[timer_id].deadline + 0.1)
    check(
        "timer finishes with the end signal",
        [t["label"] for t in finished] == ["Tea"] and "alarm" in sounds.calls,
    )
    check("and is simply gone", not service.get_running())
    first = service.start(60, "Pasta")
    service.cancel(first)
    check("stop beeps", sounds.calls[-1] == "stop" and not service.get_running())
    cycle = service.start_interval(0)
    service.tick(service.timers[cycle].deadline + 0.1)
    check("an interval timer goes on to its break", service.get(cycle)["phase"] == "rest")
    service.tick(service.timers[cycle].deadline + 0.1)
    check(
        "and starts the next round by itself",
        service.get(cycle)["phase"] == "work" and service.get(cycle)["round"] == 2,
    )


def test_music():
    section("Music")
    from dornix_dashboard.core import music

    for relative in ("root.mp3", "Rock/intro.mp3", "Jazz/intro.mp3", "Rock/Песня.mp3"):
        path = os.path.join(config.MUSIC_DIR, *relative.split("/"))
        if not os.path.isdir(os.path.dirname(path)):
            os.makedirs(os.path.dirname(path))
        open(path, "wb").close()
    with io.open(os.path.join(config.DATA_DIR, "favorites.json"), "w", encoding="utf-8") as handle:
        handle.write('["root.mp3", "intro.mp3"]')

    manager = music.MusicManager(folder=config.MUSIC_DIR)
    check("four tracks found", len(manager._all_tracks) == 4)
    check(
        "old favourites upgraded", "root.mp3" in manager.favorites and len(manager.favorites) == 2
    )
    reloaded = music.MusicManager(folder=config.MUSIC_DIR)
    check("no re-upgrade on restart", reloaded.favorites == manager.favorites)
    check("star by path", reloaded.toggle_favorite("Rock/Песня.mp3") is True)
    check("delete by path", reloaded.delete_file("Jazz/intro.mp3"))


def test_video():
    section("Video library")
    for relative in (
        "Movies/Film/film.mkv",
        "Series/Show/Season 1/S01E01.mkv",
        "Series/Show/Season 1/S01E02.mkv",
        "Series/Show/Season 1/S01E10.mkv",
        "Series/Show/Season 2/S02E01.mkv",
        "Series/Show/Season 10/S10E01.mkv",
        "Series/24/01.mkv",
    ):
        touch(relative)
    from dornix_dashboard.core.video import VideoManager

    manager = VideoManager()
    manager.scan_library()
    episodes = [os.path.basename(e["path"]) for e in manager.list_episodes("Show")]
    check(
        "episodes in season/episode order",
        episodes == ["S01E01.mkv", "S01E02.mkv", "S01E10.mkv", "S02E01.mkv", "S10E01.mkv"],
    )
    following = manager.get_next_episode(manager.list_episodes("Show")[2])
    check(
        "after S01E10 comes S02E01",
        following is not None and following["path"].endswith("S02E01.mkv"),
    )
    check("folder '24' is not a season", manager.list_episodes("24")[0]["season"] is None)

    film = manager.list_category("Movies")[0]
    manager.mark_started(film, 0)
    check(
        "a stray click does not fill Continue",
        not any(c["path"] == film["path"] for c in manager.get_continue_watching()),
    )
    manager.save_progress(film["path"], 600)
    manager.mark_started(film, 0)
    check("RESET keeps the saved position", manager.get_current_progress(film["path"])[1] == 600)


def test_news():
    section("News feeds")
    from dornix_dashboard.services.news import parse_feed

    atom = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
        b"<title>Hello</title></entry></feed>"
    )
    rss = (
        '<?xml version="1.0" encoding="windows-1251"?><rss><channel>'
        "<item><title>Привет</title></item></channel></rss>"
    ).encode("cp1251")
    check("Atom feed", parse_feed(atom, 5) == ["Hello"])
    check("windows-1251 RSS", parse_feed(rss, 5) == ["Привет"])


def test_dependencies():
    section("Installed components (information only)")
    from dornix_dashboard.core.utils import which

    for name in ("ffprobe", "wpctl", "pactl", "amixer", "play", "xbindkeys", "xset"):
        print("  %-10s %s" % (name, "yes" if which(name) else "MISSING"))
    try:
        from dornix_dashboard.core.vlc_support import HAS_VLC
    except Exception:
        HAS_VLC = False
    print("  %-10s %s" % ("python-vlc", "yes" if HAS_VLC else "MISSING"))
    print(
        "  %-10s %s"
        % (
            "countdown",
            "yes" if os.path.exists(config.COUNTDOWN_SOUND) else "MISSING (a beep is used)",
        )
    )


def main():
    tests = (
        test_config,
        test_text,
        test_recipes,
        test_timers,
        test_music,
        test_video,
        test_news,
        test_dependencies,
    )
    try:
        for test in tests:
            try:
                test()
            except Exception as exc:
                import traceback

                traceback.print_exc()
                check('{} ran without an exception ({})'.format(test.__name__, exc), False)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)

    print("\n%d failure(s)" % len(FAILURES))
    return len(FAILURES)


if __name__ == "__main__":
    sys.exit(main())
