# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

from helpers import FakeSfx

from dornix_dashboard import config
from dornix_dashboard.core import timers as timers_module
from dornix_dashboard.core.timers import REST, WORK, TimerService, parse_preset, parse_rounds


class Bus(object):
    def __init__(self):
        self.events = []

    def emit(self, name, **kwargs):
        self.events.append((name, kwargs))


class BeepingSfx(FakeSfx):
    def beep(self, kind="start"):
        self.calls.append(("beep", kind))


def make(presets=None, intervals=None, **kwargs):
    sfx, done = BeepingSfx(), []
    service = TimerService(
        sfx,
        Bus(),
        presets if presets is not None else [(60, "", 0, 1), (300, "Tea", 0, 1)],
        countdown_sound="/missing.wav",
        on_finished=done.append,
        start_thread=False,
        persist=kwargs.pop("persist", False),
        intervals=intervals if intervals is not None else [(360, "Waffles", 30, 0)],
        **kwargs
    )
    return service, sfx, done


def test_minute_timer_beeps_counts_down_and_is_gone_at_the_end():
    service, sfx, done = make()
    timer_id = service.start_minute(1)
    assert ("beep", "start") in sfx.calls
    deadline = service.timers[timer_id].deadline
    assert ("countdown", timer_id) in service.tick(deadline - 2)
    assert ("finished", timer_id) in service.tick(deadline + 0.1)
    assert not service.get_all()
    assert done and done[0]["title"]
    assert any(call[0] == "alarm" for call in sfx.calls)


def test_a_running_tile_does_not_start_twice_and_stop_beeps():
    service, sfx, _done = make()
    first = service.start_minute(0)
    assert service.start_minute(0) == first
    assert len(service.get_all()) == 1
    service.cancel(first)
    assert ("beep", "stop") in sfx.calls and not service.get_all()


def test_interval_timer_loops_work_and_break():
    service, sfx, done = make()
    timer_id = service.start_interval(0)
    timer = service.timers[timer_id]
    assert timer.phase == WORK
    assert ("step_done", timer_id) in service.tick(timer.deadline + 0.1)
    assert timer.phase == REST
    assert ("next_round", timer_id) in service.tick(timer.deadline + 0.1)
    assert timer.phase == WORK and timer.round == 2
    assert timer_id in service.timers  # until stopped
    assert service.by_slot()["i0"]["interval"]


def test_interval_with_a_round_limit_ends():
    service, _sfx, done = make(intervals=[(60, "Cutlets", 10, 1)])
    timer_id = service.start_interval(0)
    timer = service.timers[timer_id]
    service.tick(timer.deadline + 0.1)  # work -> break
    service.tick(timer.deadline + 0.1)  # break -> nothing left
    assert timer_id not in service.timers or service.timers[timer_id].round == 1


def test_limit_on_active_timers(monkeypatch):
    monkeypatch.setattr(config, "TIMER_MAX_ACTIVE", 1)
    service, _sfx, _done = make()
    assert service.start_minute(0) is not None
    assert service.start_minute(1) is None


def test_timers_survive_a_restart(sandbox):
    service, _sfx, _done = make(persist=True)
    timer_id = service.start_interval(0)
    again, _sfx, _done = make(persist=True)
    assert again.get(timer_id)["slot"] == "i0"


def test_preset_parsing():
    assert parse_preset(10) == (600, "", 0, 1)
    assert parse_preset((10, "Pasta")) == (600, "Pasta", 0, 1)
    assert parse_preset((6, "Waffles", 30)) == (360, "Waffles", 30, 0)
    assert parse_preset((5, "Cutlets", 10, 2)) == (300, "Cutlets", 10, 2)
    assert parse_preset("x") is None and parse_preset(()) is None
    assert parse_rounds("") == 0 and parse_rounds("3") == 3


def test_default_intervals_are_waffles_and_cutlets(monkeypatch):
    monkeypatch.setattr(config, "TIMER_INTERVALS", None, raising=False)
    monkeypatch.setattr(config, "TIMERS", [5, (6, "Eggs", 30)])
    intervals = timers_module.interval_presets()
    assert intervals[0] == (360, "Waffles", 30, 0)
    assert intervals[1] == (1200, "Cutlets", 600, 0)
    assert intervals[-1][1] == "Eggs"
    assert timers_module.minute_presets() == [(300, "", 0, 1)]


def test_describe_duration():
    assert timers_module.describe_duration(5400) == "1 h 30 min"
    assert timers_module.describe_duration(45) == "45 s"


def test_a_step_too_short_for_the_countdown_still_beeps(tmp_path):
    sound = tmp_path / "countdown.wav"
    sound.write_bytes(b"RIFF")
    service, sfx, _done = make()
    service.countdown_sound = str(sound)
    short = service.start(2)
    service.tick(service.timers[short].deadline + 0.1)
    assert any(call[0] == "alarm" for call in sfx.calls)
    # A longer one ends with the countdown file alone.
    del sfx.calls[:]
    long_one = service.start(60)
    deadline = service.timers[long_one].deadline
    service.tick(deadline - 2)
    service.tick(deadline + 0.1)
    assert [call[0] for call in sfx.calls] == ["beep", "file"]


def test_timers_follow_the_clock_when_it_is_set(monkeypatch):
    service, _sfx, _done = make()
    clock = {"wall": 1000.0, "steady": 50.0}

    class FakeTime(object):
        time = staticmethod(lambda: clock["wall"])

    monkeypatch.setattr(timers_module, "time", FakeTime)
    monkeypatch.setattr(timers_module, "monotonic", lambda: clock["steady"])
    timer_id = service.start(300)
    service._follow_clock()
    for jump in (1700000000.0, -5000.0):  # the network time arrives; set back by hand
        clock["wall"] += jump + 1
        clock["steady"] += 1
        service._follow_clock()
    assert 295 <= service.get(timer_id)["remaining"] <= 300
    # An hour asleep is an hour gone.
    clock["wall"] += 3600
    service._follow_clock()
    assert service.get(timer_id)["remaining"] == 0


def test_the_clock_thread_survives_an_error(monkeypatch):
    service, _sfx, _done = make()
    calls = []

    def tick():
        calls.append(1)
        if len(calls) == 2:
            service._stop_event.set()
        raise RuntimeError("boom")

    monkeypatch.setattr(service, "tick", tick)
    monkeypatch.setattr(service._stop_event, "wait", lambda _seconds: None)
    service._loop()
    assert len(calls) == 2


def test_absurd_saved_deadlines_are_cut(sandbox):
    from dornix_dashboard.core import state

    state.save("timers.json", {"timers": [
        {"id": 1, "duration": 60, "base": 60, "deadline": 9e12},
        {"id": 2, "duration": 60, "base": 60, "deadline": float("inf")},
        {"id": 3, "duration": 60, "base": 60, "deadline": float("nan")},
    ]})
    service, _sfx, _done = make(persist=True)
    assert [t["remaining"] for t in service.get_all()] == [60, 60]


def test_infinite_presets_are_ignored():
    assert parse_preset("inf") is None and parse_preset((float("inf"), "x")) is None
