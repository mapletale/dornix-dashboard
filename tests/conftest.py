# -*- coding: utf-8 -*-
"""Shared test setup.

The suite runs headless and silent: ``tests/fakes`` provides stand-ins for
``tkinter`` and ``python-vlc`` and is put first on ``sys.path`` before any
project module is imported. No display, sound card or network is used, and
no file outside a temporary folder is touched.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import io
import os
import sys
import tempfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, "fakes"))
sys.path.insert(0, os.path.join(ROOT, "src"))

# Never pick up the developer's own settings file.
_SANDBOX = tempfile.mkdtemp(prefix="dashboard_tests_")
_EMPTY = os.path.join(_SANDBOX, "empty_config.py")
with io.open(_EMPTY, "w", encoding="utf-8") as handle:
    handle.write("# empty\n")
os.environ["DASHBOARD_CONFIG"] = _EMPTY
os.environ.pop("OWM_API_KEY", None)

from dornix_dashboard import config  # noqa: E402
from dornix_dashboard.core.compat import makedirs, to_text  # noqa: E402

# Example recipes only where a test asks for them; state files in the sandbox.
config.RECIPES_SAMPLES_ON_START = False
config.DATA_DIR = os.path.join(_SANDBOX, "data")
config.STATE_DIR = os.path.join(_SANDBOX, "state")
config.CACHE_DIR = os.path.join(_SANDBOX, "cache")


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """Point every folder the program writes to into tmp_path."""
    data = tmp_path / "data"
    data.mkdir()
    values = {
        "DATA_DIR": to_text(data),
        "STATE_DIR": str(data),
        "CACHE_DIR": str(data),
        "DATABASE_FILE": to_text(tmp_path / "library.db"),
        "THUMBS_DIR": to_text(tmp_path / "thumbs"),
        "RECIPES_DIR": to_text(tmp_path / "recipes"),
        "ANNOUNCES_DIR": to_text(tmp_path / "announces"),
        "FLAG_DIR": to_text(tmp_path / "run"),
        "VIDEO_DIR": to_text(tmp_path / "Videos"),
        "MOVIES_DIR": to_text(tmp_path / "Videos" / "Movies"),
        "SERIES_DIR": to_text(tmp_path / "Videos" / "Series"),
        "MUSIC_DIR": to_text(tmp_path / "Music"),
        "WEATHER_ENABLED": False,
        "NEWS_ENABLED": False,
        "EXIT_COMMAND": None,
        "LOG_FILE": None,
    }
    for name, value in values.items():
        monkeypatch.setattr(config, name, value)
    for name in ("RECIPES_DIR", "FLAG_DIR", "MUSIC_DIR"):
        makedirs(values[name])
    return tmp_path
