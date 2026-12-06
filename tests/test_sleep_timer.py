# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

from helpers import FakeEngine, Scheduler

from dornix_dashboard import config
from dornix_dashboard.core.sleep_timer import SleepTimer, choices


class Clock(object):
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class FakeVideo(object):
    def __init__(self):
        self.active = True
        self.stopped = 0
        self.volume_target = 70

    @property
    def volume(self):
        return self.volume_target

    def set_volume(self, value):
        self.volume_target = value

    def is_active(self):
        return self.active

    def stop_by_user(self):
        self.stopped += 1
        self.active = False


def test_choices(monkeypatch):
    monkeypatch.setattr(config, "SLEEP_TIMER_CHOICES", [30, "x", 30, 0, 10], raising=False)
    assert choices() == [30, 10]
    monkeypatch.setattr(config, "SLEEP_TIMER_CHOICES", [], raising=False)
    assert choices() == [15, 30, 45, 60, 90]


def test_cycle_through_choices(monkeypatch):
    monkeypatch.setattr(config, "SLEEP_TIMER_CHOICES", [15, 30], raising=False)
    timer = SleepTimer(Scheduler(), FakeEngine(), clock=Clock())
    seen = []
    timer.add_listener(lambda: seen.append(timer.minutes))
    assert timer.cycle() == 15 and timer.cycle() == 30 and timer.cycle() == 0
    assert seen == [15, 30, 0] and not timer.active


def test_fades_then_stops_and_restores_volume(monkeypatch):
    monkeypatch.setattr(config, "SLEEP_TIMER_FADE_SEC", 30, raising=False)
    clock, scheduler, engine, video = Clock(), Scheduler(), FakeEngine(volume=60), FakeVideo()
    engine.source = engine.SOURCE_MUSIC
    timer = SleepTimer(scheduler, engine, video_player=video, clock=clock)
    timer.set(1)
    assert timer.remaining() == 60
    clock.now += 45  # 15 s left: halfway through the fade
    scheduler.run()
    assert engine.volume == 30 and video.volume == 35
    clock.now += 20
    scheduler.run()
    assert video.stopped == 1 and engine.stopped == 1
    assert engine.volume == 60 and video.volume == 70 and not timer.active
    assert not scheduler.jobs


def test_cancel_during_fade_restores_volume():
    clock, scheduler, engine = Clock(), Scheduler(), FakeEngine(volume=80)
    timer = SleepTimer(scheduler, engine, clock=clock)
    timer.set(1)
    clock.now += 50
    scheduler.run()
    assert engine.volume < 80
    timer.cancel()
    assert engine.volume == 80 and not scheduler.jobs


def test_next_track_after_sleep_fade_is_not_silent(sandbox, monkeypatch):
    """Regression: music, sleep timer fades and stops, a new track is silent.

    The sound server remembers the faded level and gives it to the next
    audio output (libVLC 2.0 style); the player must put its level back.
    """
    from dornix_dashboard.core import audio_engine as ae
    from test_volume import Libvlc, run_jobs

    monkeypatch.setattr(config, "SLEEP_TIMER_FADE_SEC", 30, raising=False)
    monkeypatch.setattr(config, "PLAYER_VOLUME", 80, raising=False)
    jobs = []
    monkeypatch.setattr(
        ae.AudioEngine, "_later", staticmethod(lambda d, fn, *a: jobs.append(lambda: fn(*a)))
    )
    engine = ae.AudioEngine()
    vlc = Libvlc(engine.player, version=2)
    engine.play_music("/m/a.mp3")
    vlc.open_output()
    run_jobs(jobs)

    clock, scheduler = Clock(), Scheduler()
    timer = SleepTimer(scheduler, engine, clock=clock)
    timer.set(1)
    clock.now += 58  # 2 s left: deep in the fade
    scheduler.run()
    assert vlc.level < 10
    clock.now += 5
    scheduler.run()
    assert not engine.is_active() and not timer.active

    engine.play_music("/m/b.mp3")
    vlc.open_output()  # the server hands back the faded level
    run_jobs(jobs)
    assert vlc.level == 80 and not vlc.muted


def test_next_film_after_sleep_fade_is_not_silent(sandbox, monkeypatch):
    from test_videoplayer import FakeRoot
    from test_volume import Libvlc

    from dornix_dashboard.core.videoplayer import VideoController

    monkeypatch.setattr(config, "SLEEP_TIMER_FADE_SEC", 30, raising=False)
    monkeypatch.setattr(config, "PLAYER_VOLUME", 90, raising=False)
    root = FakeRoot()
    video = VideoController(root)
    vlc = Libvlc(video.player, version=3)
    video.play("/v/a.mkv")
    vlc.open_output()
    clock, scheduler = Clock(), Scheduler()
    timer = SleepTimer(scheduler, FakeEngine(), video_player=video, clock=clock)
    timer.set(1)
    clock.now += 58
    scheduler.run()
    assert vlc.level < 10
    clock.now += 5
    scheduler.run()

    video.play("/v/b.mkv")
    vlc.open_output()
    for _ in range(50):  # the Tk loop: a few rounds of after() jobs
        if not root.jobs:
            break
        callback, args = root.jobs.pop(0)
        callback(*args)
    assert vlc.level == 90
