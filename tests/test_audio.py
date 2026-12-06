# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

import os
import time

import pytest
from helpers import touch, wait_for

from dornix_dashboard.core import mainthread
from dornix_dashboard.core.compat import to_text


@pytest.fixture
def engine(sandbox, monkeypatch):
    from dornix_dashboard.core import audio_engine as ae

    monkeypatch.setattr(ae, "RADIO_RECONNECT_DELAY_SEC", 0.01)
    events = []
    eng = ae.AudioEngine(on_source_change=lambda s, o, t: events.append((s, o, t)))
    eng.events = events
    return eng


def test_music_pause_and_end_run_on_tk_thread(engine):
    finished = []
    engine.play_music("/m/a.mp3", title="A", on_finished=lambda: finished.append(1))
    assert (engine.source, engine.owner) == ("music", "music")
    assert engine.toggle_pause() and engine.is_paused()
    assert engine.events[-1][0] == "music"
    engine.toggle_pause()
    engine.player.em.fire("end")  # libvlc's thread
    assert not finished  # nothing ran there
    mainthread.drain()
    assert finished == [1]


def test_stale_end_event_is_ignored(engine):
    finished = []
    engine.play_music("/m/b.mp3", on_finished=lambda: finished.append("b"))
    engine.player.em.fire("end")
    engine.play_music("/m/c.mp3", on_finished=lambda: finished.append("c"))
    mainthread.drain()
    assert finished == []


def test_radio_reconnects_then_gives_up(engine):
    from dornix_dashboard.core import audio_engine as ae

    engine.play_radio("http://radio", "R")
    engine.player.em.fire("end")
    mainthread.drain()
    assert engine.status.startswith("Reconnecting") and engine.source == "radio"
    assert wait_for(lambda: engine.status == "")
    assert engine.player.state is ae.vlc.State.Playing
    for _ in range(ae.RADIO_RECONNECT_ATTEMPTS + 1):
        engine.player.em.fire("end")
        mainthread.drain()
        time.sleep(0.03)
        mainthread.drain()
    assert engine.source is None and engine.events[-1][0] is None


def test_announcements_play_in_order_and_yield_to_radio(engine, sandbox):
    folder = sandbox / "ann"
    for name in ("1.mp3", "2.mp3", ".tmp.mp3"):
        touch(folder, name)
    from dornix_dashboard.core.announces import AnnouncePlayer

    states = []
    player = AnnouncePlayer(engine, folder=to_text(folder), on_state_change=lambda *a: states.append(a))
    player.start()
    assert engine.owner == "announce" and states[-1][:3] == (True, "1.mp3", 1)
    engine.player.em.fire("end")
    mainthread.drain()
    assert states[-1][:3] == (True, "2.mp3", 2)
    engine.play_radio("http://radio", "R")
    assert not player.is_active() and states[-1][0] is False
    player.stop()
    assert engine.source == "radio"
    assert os.path.isdir(to_text(folder))
