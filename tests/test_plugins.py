# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

import sys
import textwrap

import pytest

from dornix_dashboard.core import plugins
from dornix_dashboard.core.compat import to_text


def test_builtin_providers_are_listed():
    assert plugins.names("weather")[:2] == ["open-meteo", "owm"]
    assert plugins.KINDS == ("weather",)


def test_register_checks_its_input():
    with pytest.raises(ValueError):
        plugins.register("nonsense", type(str("X"), (), {"name": "x"}))
    with pytest.raises(ValueError):
        plugins.register("weather", type(str("X"), (), {}))


def test_user_plugins_load_and_failures_are_contained(tmp_path):
    (tmp_path / "good.py").write_text(
        textwrap.dedent(
            """
            from dornix_dashboard.core import plugins
            from dornix_dashboard.services.weather import WeatherProvider

            class Fixed(WeatherProvider):
                name = "test-fixed"
                title = "Fixed"

                def fetch(self, latitude, longitude, units, language):
                    return {}

            plugins.register("weather", Fixed)
            """
        ),
        encoding="utf-8",
    )
    (tmp_path / "broken.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")
    (tmp_path / "_private.py").write_text("raise RuntimeError('never run')\n", encoding="utf-8")
    loaded = plugins.load_user_plugins(to_text(tmp_path))
    assert [p.rsplit("/", 1)[-1] for p in loaded] == ["good.py"]
    assert plugins.get("weather", "test-fixed") is not None
    report = plugins.report()
    assert any("broken.py" in path and "boom" in error for path, error in report["failed"])
    # A second call does not run the same file again.
    assert plugins.load_user_plugins(to_text(tmp_path)) == []


def test_missing_folder():
    assert plugins.load_user_plugins("/nonexistent/folder") == []


def test_pre_3_plugin_imports_still_work(tmp_path, monkeypatch):
    """A plugin written for 2.x says "from core import plugins"."""
    folder = tmp_path / "plugins"
    folder.mkdir()
    (folder / "old_style.py").write_text(
        "from core import plugins\n"
        "from services.weather import WeatherProvider\n"
        "import config\n"
        "class OldWeather(WeatherProvider):\n"
        "    name = 'old-style'\n"
        "plugins.register('weather', OldWeather)\n"
    )
    for name in ("core", "services", "config"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setattr(plugins, "_registry", dict((k, dict(v)) for k, v in plugins._registry.items()))
    monkeypatch.setattr(plugins, "_loaded_files", [])
    loaded = plugins.load_user_plugins(str(folder))
    assert loaded == [str(folder / "old_style.py")]
    assert "old-style" in plugins.names("weather")


def test_plugins_in_a_folder_with_a_cyrillic_name(tmp_path, monkeypatch):
    monkeypatch.setattr(plugins, "_failed_files", [])
    folder = tmp_path / "плагины"
    folder.mkdir()
    (folder / "мой.py").write_text("VALUE = 1\n", encoding="utf-8")
    assert len(plugins.load_user_plugins(to_text(folder))) == 1
    assert not plugins._failed_files
