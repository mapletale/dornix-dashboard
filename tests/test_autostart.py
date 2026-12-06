# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

import os

from dornix_dashboard import config
from dornix_dashboard.core import autostart
import io
from dornix_dashboard.core.compat import to_text


def test_render_for_each_system(monkeypatch):
    args = ["/usr/bin/python3", "/opt/my dash/run.py", "--config", "/home/a/100%.py"]
    desktop = autostart.render("linux", args)
    assert 'Exec=/usr/bin/python3 "/opt/my dash/run.py" --config /home/a/100%%.py' in desktop
    assert desktop.startswith("[Desktop Entry]\n")
    cmd = autostart.render("win32", ["C:\\Python\\python.exe", "C:\\My Apps\\run.py"])
    assert 'start "" /min C:\\Python\\python.exe "C:\\My Apps\\run.py"' in cmd
    assert cmd.endswith("\r\n")
    plist = autostart.render("darwin", ["/usr/bin/python3", "/a&b/run.py"])
    assert "<string>/a&amp;b/run.py</string>" in plist and "<key>RunAtLoad</key>" in plist


def test_install_and_remove(tmp_path, monkeypatch):
    monkeypatch.delenv("DASHBOARD_LAUNCHER", raising=False)
    monkeypatch.setattr(autostart.sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", to_text(tmp_path))
    monkeypatch.setattr(config, "PERSONAL_CONFIG", None, raising=False)
    path = autostart.install()
    assert path == to_text(tmp_path / "autostart" / (autostart.ENTRY + ".desktop"))
    with io.open(path, encoding="utf-8") as handle:
        assert "-m dornix_dashboard" in handle.read()
    assert autostart.remove() == path and autostart.remove() is None


def test_the_running_command_is_preferred(tmp_path, monkeypatch):
    launcher = tmp_path / "dornix-dashboard"
    launcher.write_text("#!/bin/sh\n")
    monkeypatch.setenv("DASHBOARD_LAUNCHER", str(launcher))
    monkeypatch.setattr(config, "PERSONAL_CONFIG", None, raising=False)
    assert autostart.command() == [str(launcher)]
    entry = autostart.render("linux", menu=True)
    assert "Exec=%s\n" % launcher in entry and "Categories=" in entry


def test_install_replaces_entry_of_the_old_name(tmp_path, monkeypatch):
    monkeypatch.delenv("DASHBOARD_LAUNCHER", raising=False)
    monkeypatch.setattr(autostart.sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(config, "PERSONAL_CONFIG", None, raising=False)
    old = tmp_path / "autostart" / "smart-dashboard.desktop"
    old.parent.mkdir()
    old.write_text(u"[Desktop Entry]\nExec=python run.py\n")
    path = autostart.install()
    assert os.path.basename(path) == "dornix-dashboard.desktop"
    assert not old.exists()
