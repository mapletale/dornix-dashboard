# -*- coding: utf-8 -*-
"""Per-user folders (XDG) and moving files out of pre-3.0 places."""

from __future__ import absolute_import, division, print_function, unicode_literals

import json
import os
import subprocess
import sys

import pytest

from dornix_dashboard.core import paths

# The child processes below find the home folder through $HOME, which is
# how Linux (and the XDG layout) works.
linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="XDG layout")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")


def _run(args, env):
    child = subprocess.Popen(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = child.communicate()
    return child.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def _clean_env(home, extra=None):
    env = dict((str(k), str(v)) for k, v in os.environ.items()
               if not k.startswith(("XDG_", "DASHBOARD_")))
    env[str("HOME")] = str(home)
    env[str("PYTHONPATH")] = str(SRC)
    env.setdefault(str("LC_ALL"), str("C.UTF-8"))
    for key, value in (extra or {}).items():
        env[str(key)] = str(value)
    return env


def test_xdg_defaults_and_variables(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "home", lambda: str(tmp_path))
    env = {}
    assert paths.user_dir("config", "linux", env) == str(tmp_path / ".config" / "dornix-dashboard")
    assert paths.user_dir("data", "linux", env) == str(
        tmp_path / ".local" / "share" / "dornix-dashboard"
    )
    assert paths.user_dir("state", "linux", env) == str(
        tmp_path / ".local" / "state" / "dornix-dashboard"
    )
    assert paths.user_dir("cache", "linux", env) == str(tmp_path / ".cache" / "dornix-dashboard")
    env = {"XDG_STATE_HOME": "/x/state", "XDG_CONFIG_HOME": "relative/is/ignored"}
    assert paths.user_dir("state", "linux", env) == os.path.join("/x/state", "dornix-dashboard")
    assert paths.user_dir("config", "linux", env) == str(tmp_path / ".config" / "dornix-dashboard")


def test_windows_and_mac_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "home", lambda: str(tmp_path))
    env = {"APPDATA": "C:/Roaming", "LOCALAPPDATA": "C:/Local"}
    assert paths.user_dir("config", "win32", env) == os.path.join("C:/Roaming", "dornix-dashboard")
    assert paths.user_dir("state", "win32", env) == os.path.join(
        "C:/Local", "dornix-dashboard", "state"
    )
    assert paths.user_dir("cache", "darwin", {}) == str(
        tmp_path / "Library" / "Caches" / "dornix-dashboard"
    )


def test_move_into_place(tmp_path):
    old = tmp_path / "old" / "library.db"
    old.parent.mkdir()
    old.write_text("db")
    new = tmp_path / "new" / "library.db"
    assert paths.move_into_place(str(old), str(new)) == str(new)
    assert new.read_text() == "db" and not old.exists()
    # Nothing to move: the new path; both exist: the new one wins, old kept.
    assert paths.move_into_place(str(old), str(new)) == str(new)
    old.write_text("older")
    assert paths.move_into_place(str(old), str(new)) == str(new)
    assert old.exists()


def _config_in(home, code, extra_env=None):
    script = "import json\nfrom dornix_dashboard import config\n" + code
    code_, out, err = _run([sys.executable, "-c", script], _clean_env(home, extra_env))
    assert code_ == 0, err
    return json.loads(out.strip().splitlines()[-1])


@linux_only
def test_fresh_install_uses_xdg_folders(tmp_path):
    got = _config_in(
        tmp_path,
        "print(json.dumps([config.PERSONAL_CONFIG, config.DATA_DIR, config.STATE_DIR,"
        " config.CACHE_DIR, config.DATABASE_FILE, config.THUMBS_DIR, config.LOG_FILE]))",
    )
    assert got[0] is None
    assert got[1] == str(tmp_path / ".local" / "share" / "dornix-dashboard")
    assert got[2] == str(tmp_path / ".local" / "state" / "dornix-dashboard")
    assert got[3] == str(tmp_path / ".cache" / "dornix-dashboard")
    assert got[4] == os.path.join(got[2], "library.db")
    assert got[5] == os.path.join(got[3], "thumbs")
    assert got[6] == os.path.join(got[2], "dashboard.log")
    # Importing the settings writes nothing.
    assert not (tmp_path / ".local").exists() and not (tmp_path / ".cache").exists()


@linux_only
def test_pre_3_files_are_used_in_place_until_migrated(tmp_path):
    old = tmp_path / ".local" / "share" / "dornix-dashboard"
    (old / "thumbs").mkdir(parents=True)
    (old / "library.db").write_text("db")
    (old / "dashboard.log").write_text("log")
    got = _config_in(
        tmp_path,
        "before = [config.DATABASE_FILE, config.THUMBS_DIR]\n"
        "moved = config.migrate_files()\n"
        "print(json.dumps([before, [config.DATABASE_FILE, config.THUMBS_DIR], len(moved)]))",
    )
    before, after, moved = got
    assert before == [str(old / "library.db"), str(old / "thumbs")]
    state = tmp_path / ".local" / "state" / "dornix-dashboard"
    assert after == [
        str(state / "library.db"),
        str(tmp_path / ".cache" / "dornix-dashboard" / "thumbs"),
    ]
    assert moved == 3
    assert (state / "library.db").read_text() == "db"
    assert (state / "dashboard.log").read_text() == "log"
    assert not (old / "library.db").exists()


@linux_only
def test_own_data_dir_keeps_everything_together(tmp_path):
    cfg = tmp_path / ".config" / "dornix-dashboard"
    cfg.mkdir(parents=True)
    (cfg / "config.py").write_text('DATA_DIR = "~/dash"\n')
    got = _config_in(
        tmp_path,
        "print(json.dumps([config.STATE_DIR, config.CACHE_DIR, config.DATABASE_FILE]))",
    )
    data = str(tmp_path / "dash")
    assert got == [data, data, os.path.join(data, "library.db")]


@linux_only
def test_relative_paths_are_relative_to_the_settings_file(tmp_path):
    cfg = tmp_path / ".config" / "dornix-dashboard"
    cfg.mkdir(parents=True)
    (cfg / "config.py").write_text('MUSIC_DIR = "music"\n')
    got = _config_in(tmp_path, "print(json.dumps(config.MUSIC_DIR))")
    assert got == str(cfg / "music")


@linux_only
def test_checkout_reads_pre_3_config_local(tmp_path):
    checkout = tmp_path / "old_checkout"
    (checkout / "data").mkdir(parents=True)
    (checkout / "config_local.py").write_text('MUSIC_DIR = "tunes"\n')
    got = _config_in(
        tmp_path,
        "print(json.dumps([config.PERSONAL_CONFIG, config.MUSIC_DIR, config.DATA_DIR,"
        " config.STATE_DIR]))",
        {"DASHBOARD_LEGACY_ROOT": str(checkout)},
    )
    assert got[0] == str(checkout / "config_local.py")
    assert got[1] == str(checkout / "tunes")
    assert got[2] == got[3] == str(checkout / "data")


def test_state_files_move_on_first_use(sandbox, monkeypatch):
    from dornix_dashboard import config
    from dornix_dashboard.core import state

    data = sandbox / "data"
    new_state = sandbox / "state"
    monkeypatch.setattr(config, "STATE_DIR", str(new_state))
    (data / "timers.json").write_text('{"a": 1}')
    assert state.load("timers.json") == {"a": 1}
    assert (new_state / "timers.json").exists() and not (data / "timers.json").exists()
    # The shopping list is the user's data and stays with it.
    assert state.path_for("shopping.json") == str(data / "shopping.json")


def test_folders_of_the_old_name_are_taken_over(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "home", lambda: str(tmp_path))
    environ = {}
    old = tmp_path / ".local" / "share" / paths.LEGACY_APP_NAME
    old.mkdir(parents=True)
    (old / "favorites.json").write_text(u"[]")
    new = paths.adopted_user_dir("data", "linux", environ)
    assert new == os.path.join(str(tmp_path), ".local", "share", "dornix-dashboard")
    assert os.path.isfile(os.path.join(new, "favorites.json"))
    assert not old.exists()
    # An existing new folder wins; the old one is left alone.
    old.mkdir()
    assert paths.adopted_user_dir("data", "linux", environ) == new
    assert old.exists()
    # Nothing of either name: the new name, nothing created.
    assert paths.adopted_user_dir("cache", "linux", environ).endswith("dornix-dashboard")
    assert not (tmp_path / ".cache").exists()
