"""The dornix-dashboard command: options that do not open a window."""

import os
import subprocess
import sys

import pytest

from dornix_dashboard import __version__

linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="XDG layout")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")


def run(home, *args, **extra):
    env = dict(os.environ)
    for name in list(env):
        if name.startswith(("XDG_", "DASHBOARD_")):
            del env[name]
    env["HOME"] = str(home)
    env["PYTHONPATH"] = SRC
    env.update(extra)
    return subprocess.run(
        [sys.executable, "-m", "dornix_dashboard", *list(args)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_version(tmp_path):
    result = run(tmp_path, "--version")
    assert result.returncode == 0
    assert __version__ in result.stdout + result.stderr


@linux_only
def test_paths_lists_every_folder_and_writes_nothing(tmp_path):
    result = run(tmp_path, "--paths")
    assert result.returncode == 0, result.stderr
    out = result.stdout
    for label in ("Settings dir", "Data", "State", "Cache", "Log", "Autostart", "Menu entry"):
        assert label in out
    if sys.platform.startswith("linux"):
        assert os.path.join(str(tmp_path), ".local", "state", "dornix-dashboard") in out
    assert os.listdir(str(tmp_path)) == []


@linux_only
def test_init_config_then_refuses_to_overwrite(tmp_path):
    first = run(tmp_path, "--init-config")
    assert first.returncode == 0, first.stderr
    second = run(tmp_path, "--init-config")
    assert second.returncode == 1
    assert "exists already" in second.stdout


@linux_only
def test_import_from_old_folder(tmp_path):
    old = tmp_path / "dornix_dashboard_old"
    (old / "data" / "recipes").mkdir(parents=True)
    (old / "data" / "recipes" / "soup.json").write_text("{}")
    (old / "library.db").write_text("db")
    (old / "config_local.py").write_text('MUSIC_DIR = "music"\nFULLSCREEN = False\n')
    home = tmp_path / "home"
    home.mkdir()
    result = run(home, "--import", str(old))
    assert result.returncode == 0, result.stdout + result.stderr
    target = home / ".config" / "dornix-dashboard" / "config.py"
    text = target.read_text()
    assert text.startswith('MUSIC_DIR = "music"')
    assert repr(str(old / "music")) in text  # relative path made absolute
    assert (home / ".local" / "share" / "dornix-dashboard" / "recipes" / "soup.json").exists()
    assert (home / ".local" / "state" / "dornix-dashboard" / "library.db").exists()
    assert (old / "config_local.py").exists()  # copied, not moved
    again = run(home, "--import", str(old))
    assert again.returncode == 1 and "--force" in again.stdout


def test_console_scripts_point_at_real_functions():
    from dornix_dashboard import cli, convert_recipes, selftest

    assert callable(cli.main) and callable(convert_recipes.main) and callable(selftest.main)


@linux_only
def test_check_sound_runs(tmp_path):
    result = run(tmp_path, "--check-sound", PATH="")
    assert "Traceback" not in result.stderr


def test_signals_only_leave_a_note():
    import signal

    from dornix_dashboard.cli import handle_signals

    class App:
        stop_requested = False

    saved = [(n, signal.getsignal(n)) for n in (signal.SIGTERM, signal.SIGINT)]
    try:
        app = App()
        handle_signals(app)
        signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None)
        assert app.stop_requested
    finally:
        for number, handler in saved:
            signal.signal(number, handler)


@linux_only
def test_a_program_that_hangs_is_killed():
    import time

    from dornix_dashboard.core.utils import run_with_timeout

    started = time.time()
    assert run_with_timeout(["sleep", "30"], 0.3) == (None, b"")
    # Closes its output, then hangs.
    assert run_with_timeout(["sh", "-c", "exec >&-; sleep 30"], 0.3)[0] is None
    assert run_with_timeout(["no-such-program"], 1) == (None, b"")
    assert time.time() - started < 6


@linux_only
def test_paths_with_cyrillic_letters_print_to_a_pipe(tmp_path):
    from dornix_dashboard.core.text import to_text

    home = tmp_path / "Дом"
    home.mkdir()
    result = run(home, "--paths")
    assert result.returncode == 0, result.stderr
    assert "Дом" in to_text(result.stdout)
