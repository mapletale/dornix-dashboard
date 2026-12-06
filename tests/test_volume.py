# -*- coding: utf-8 -*-
"""core.volume: the players' level survives libVLC and the sound server."""

from __future__ import absolute_import, division, print_function, unicode_literals

from dornix_dashboard import config
from dornix_dashboard.core import volume as volume_module
from dornix_dashboard.core.volume import VolumeGuard


class Libvlc(object):
    """libVLC's volume rules, which the plain fake player does not follow.

    version=3: a volume can only be read or set while an audio output
    exists (otherwise -1); the output appears a moment after play().
    version=2: (libVLC 2.0) the volume can be read and set at any time,
    but the opening output takes what the sound server remembered.

    Either way open_output() hands the new output the remembered level and
    mute state, as PulseAudio's stream-restore does.
    """

    def __init__(self, player, version=3, remembered=(None, False)):
        self.version = version
        self.level = 100
        self.muted = False
        self.output = False
        self.remembered = remembered
        player.audio_get_volume = self._get
        player.audio_set_volume = self._set
        player.audio_get_mute = lambda: (int(self.muted) if self.output or version == 2 else -1)
        player.audio_set_mute = self._mute
        original_play, original_stop = player.play, player.stop

        def play():
            self.output = False
            return original_play()

        def stop():
            if self.output:  # the server remembers the level on close
                self.remembered = (self.level, self.muted)
            self.output = False
            return original_stop()

        player.play, player.stop = play, stop

    def open_output(self):
        level, muted = self.remembered
        if level is not None:
            self.level, self.muted = level, muted
        self.output = True

    def _get(self):
        return self.level if self.output or self.version == 2 else -1

    def _set(self, value):
        if not self.output and self.version != 2:
            return -1
        self.level = value
        return 0

    def _mute(self, muted):
        if self.output or self.version == 2:
            self.muted = bool(muted)


def run_jobs(jobs, rounds=50):
    for _ in range(rounds):
        if not jobs:
            return
        jobs.pop(0)()


class Clock(object):
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def make_guard(player, target=80):
    jobs = []
    clock = Clock()
    guard = VolumeGuard(player, lambda delay, fn: jobs.append(fn), target=target, clock=clock)
    return guard, jobs, clock


def new_player():
    from dornix_dashboard.core.vlc_support import vlc  # the tests' stand-in

    return vlc.Instance().media_player_new()


def test_target_defaults_to_player_volume(monkeypatch):
    monkeypatch.setattr(config, "PLAYER_VOLUME", 65, raising=False)
    assert VolumeGuard(None, lambda d, f: None).target == 65
    monkeypatch.setattr(config, "PLAYER_VOLUME", "loud", raising=False)
    assert VolumeGuard(None, lambda d, f: None).target == 100


def test_set_and_change_clamp():
    guard, _jobs, _clock = make_guard(new_player())
    assert guard.set(140) == 100 and guard.change(-30) == 70 and guard.change(-200) == 0
    assert guard.player.audio_get_volume() == 0


def test_libvlc3_output_restored_quiet_and_muted():
    player = new_player()
    vlc = Libvlc(player, version=3, remembered=(3, True))
    guard, jobs, _clock = make_guard(player, target=80)
    player.play()
    guard.started()
    run_jobs(jobs, rounds=3)  # no output yet: nothing can be set
    vlc.open_output()
    assert vlc.level == 3 and vlc.muted
    run_jobs(jobs, rounds=1)
    assert vlc.level == 80 and not vlc.muted


def test_libvlc2_server_level_replaces_one_set_before_the_output():
    """Regression (libVLC 2.0.8 on the netbook): silent from the first track."""
    player = new_player()
    vlc = Libvlc(player, version=2, remembered=(0, True))
    guard, jobs, _clock = make_guard(player, target=100)
    player.play()
    guard.started()
    assert vlc.level == 100  # libVLC 2.0 takes it at once...
    vlc.open_output()
    assert vlc.level == 0 and vlc.muted  # ...then the sound server wins
    run_jobs(jobs, rounds=1)
    assert vlc.level == 100 and not vlc.muted


def test_watch_ends_after_playback_settles():
    player = new_player()
    Libvlc(player, version=3).open_output()
    guard, jobs, clock = make_guard(player)
    player.play()
    guard.started()
    rounds = 0
    while jobs and rounds < 1000:
        clock.now += volume_module.CHECK_SEC
        jobs.pop(0)()
        rounds += 1
    assert not jobs
    assert rounds * volume_module.CHECK_SEC <= volume_module.SETTLE_SEC + 1


def test_watch_gives_up_when_nothing_plays():
    player = new_player()
    player.is_playing = lambda: False
    guard, jobs, clock = make_guard(player)
    guard.started()
    rounds = 0
    while jobs and rounds < 10000:
        clock.now += 1
        jobs.pop(0)()
        rounds += 1
    assert not jobs and rounds <= volume_module.GIVE_UP_SEC + 1


def test_stopped_ends_the_watch():
    player = new_player()
    vlc = Libvlc(player, version=3, remembered=(5, False))
    guard, jobs, _clock = make_guard(player, target=90)
    player.play()
    guard.started()
    guard.stopped()
    vlc.open_output()
    run_jobs(jobs)
    assert vlc.level == 5 and not jobs


def test_level_changed_during_the_watch_is_kept():
    player = new_player()
    vlc = Libvlc(player, version=3)
    guard, jobs, _clock = make_guard(player, target=90)
    player.play()
    guard.started()
    vlc.open_output()
    run_jobs(jobs, rounds=1)
    guard.set(40)  # a key press or the sleep timer
    run_jobs(jobs, rounds=5)
    assert vlc.level == 40


def test_engine_puts_level_back_after_a_restart(sandbox, monkeypatch):
    """PulseAudio keeps each program's last level between runs."""
    from dornix_dashboard.core import audio_engine as ae

    jobs = []
    monkeypatch.setattr(
        ae.AudioEngine, "_later", staticmethod(lambda d, fn, *a: jobs.append(lambda: fn(*a)))
    )
    monkeypatch.setattr(config, "PLAYER_VOLUME", 100, raising=False)
    for version in (2, 3):
        engine = ae.AudioEngine()  # a fresh start of the program
        vlc = Libvlc(engine.player, version=version, remembered=(3, True))
        engine.play_music("/m/a.mp3")
        vlc.open_output()
        run_jobs(jobs)
        assert (vlc.level, vlc.muted) == (100, False), version
        engine.stop()
        del jobs[:]


def test_engine_volume_argument_and_radio_resume(sandbox, monkeypatch):
    from dornix_dashboard.core import audio_engine as ae

    jobs = []
    monkeypatch.setattr(
        ae.AudioEngine, "_later", staticmethod(lambda d, fn, *a: jobs.append(lambda: fn(*a)))
    )
    engine = ae.AudioEngine()
    vlc = Libvlc(engine.player, version=3, remembered=(10, False))
    engine.play_radio("http://example.com/s", "S", volume=35)
    vlc.open_output()
    run_jobs(jobs)
    assert vlc.level == 35 and engine.intended_volume() == 35
    engine.toggle_pause()  # radio: stop...
    engine.toggle_pause()  # ...and start again: a new output
    vlc.remembered = (2, True)
    vlc.open_output()
    run_jobs(jobs)
    assert (vlc.level, vlc.muted) == (35, False)
