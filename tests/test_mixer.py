# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

import pytest

from dornix_dashboard import config
from dornix_dashboard.core import mixer


@pytest.fixture
def fake_tools(monkeypatch):
    """Pretend some mixer tools exist; record what is run."""
    state = {"installed": set(), "volume": 40, "calls": []}

    def which(tool):
        return '/usr/bin/{}'.format(tool) if tool in state["installed"] else None

    def run(cmd, timeout, capture=True):
        state["calls"].append(cmd)
        tool, args = cmd[0], cmd[1:]
        if tool == "wpctl" and args[0] == "get-volume":
            return 0, 'Volume: {:.2f}\n'.format(state['volume'] / 100).encode()
        if tool == "wpctl" and args[0] == "set-volume":
            state["volume"] = int(args[2].rstrip("%"))
            return 0, b""
        if tool == "amixer" and "get" in args:
            return 0, '  Front Left: Playback 26214 [{}%] [on]'.format(state['volume']).encode()
        if tool == "amixer" and "sset" in args:
            state["volume"] = int(args[-1].rstrip("%"))
            return 0, b""
        return 1, b""

    monkeypatch.setattr(mixer, "which", which)
    monkeypatch.setattr(mixer, "run_with_timeout", run)
    monkeypatch.setattr(config, "MIXER_BACKENDS", ["wpctl", "pactl", "amixer"])
    mixer.reset()
    yield state
    mixer.reset()


def test_nothing_installed_means_no_volume(fake_tools):
    assert mixer.installed_backends() == []
    assert mixer.get_volume() is None
    assert mixer.set_volume(50) is None


def test_pipewire_preferred(fake_tools):
    fake_tools["installed"] = {"wpctl", "amixer"}
    assert mixer.installed_backends() == ["wpctl", "amixer"]
    assert mixer.get_volume() == 40
    assert mixer.set_volume(65) == 65
    assert all(call[0] == "wpctl" for call in fake_tools["calls"])


def test_falls_back_when_first_tool_does_not_answer(fake_tools):
    fake_tools["installed"] = {"pactl", "amixer"}  # pactl "fails" in the fake
    assert mixer.get_volume() == 40
    assert mixer.set_volume(150) == 100  # clamped


def test_unknown_backend_name_is_skipped(fake_tools, monkeypatch):
    monkeypatch.setattr(config, "MIXER_BACKENDS", ["nope", "amixer"])
    fake_tools["installed"] = {"amixer"}
    assert mixer.installed_backends() == ["amixer"]


def test_a_sound_server_that_starts_late_is_found(fake_tools, monkeypatch):
    clock = {"now": 100.0}
    monkeypatch.setattr(mixer, "monotonic", lambda: clock["now"])
    monkeypatch.setattr(mixer, "which", lambda tool: "/usr/bin/pactl" if tool == "pactl" else None)
    answers = {"ready": False}
    monkeypatch.setattr(
        mixer,
        "run_with_timeout",
        lambda cmd, timeout, capture=True: (0, b"Volume: 0: 40%") if answers["ready"] else (1, b""),
    )
    assert mixer.get_volume() is None
    answers["ready"] = True
    assert mixer.get_volume() is None  # not asked again yet
    clock["now"] += mixer.RETRY_SEC + 1
    assert mixer.get_volume() == 40
