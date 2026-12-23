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


def test_a_file_without_time_or_length_failed(engine):
    engine.play_music("/m/a.mp3", on_finished=lambda: None)
    engine.player.time, engine.player.length = 0, 0
    engine.player.em.fire("end")
    mainthread.drain()
    assert engine.last_failed
    engine.play_music("/m/b.mp3")
    assert not engine.last_failed


def test_only_a_lost_station_is_reported_lost(engine):
    from dornix_dashboard.core import audio_engine as ae

    engine.play_radio("http://radio", "R")
    engine.stop()
    assert not engine.stream_lost
    engine.play_radio("http://radio", "R")
    engine._reconnects = ae.RADIO_RECONNECT_ATTEMPTS
    engine._last_loss = time.time()
    engine.player.em.fire("end")
    mainthread.drain()
    assert engine.stream_lost and not engine.is_active()


def test_a_paused_station_does_not_come_back_by_itself(engine):
    from dornix_dashboard.core import audio_engine as ae

    engine.play_radio("http://radio", "R")
    engine.player.em.fire("end")
    mainthread.drain()
    engine.toggle_pause()  # while "Reconnecting..."
    time.sleep(0.05)
    mainthread.drain()
    assert engine.is_paused() and engine.player.state is ae.vlc.State.Stopped


def test_media_objects_are_given_back(engine):
    engine.play_radio("http://radio", "R")
    media = engine.player.media
    engine.poll_stream_title()
    assert media.released == 2  # ours from media_new() and from get_media()


def test_undecodable_announcement_names_are_skipped(engine, sandbox):
    from dornix_dashboard.core.announces import AnnouncePlayer

    folder = touch(sandbox, "announces/a.mp3").rsplit("/", 1)[0].encode("utf-8")
    open(os.path.join(folder, b"\xcf\xe5\xf1\xed\xff.mp3"), "w").close()
    assert AnnouncePlayer(engine).count() == 1
