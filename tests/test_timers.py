# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

from helpers import FakeSfx

from dornix_dashboard import config
from dornix_dashboard.core import timers as timers_module
from dornix_dashboard.core.timers import TimerService, finished_message, parse_preset, presets_from_config


class Bus(object):
    def __init__(self):
        self.events = []

    def emit(self, name, **kwargs):
        self.events.append((name, kwargs))


def make(presets=None, **kwargs):
    sfx, done = FakeSfx(), []
    service = TimerService(
        sfx,
        Bus(),
        presets if presets is not None else [(60, ""), (300, "Tea")],
        countdown_sound="/missing.wav",
        on_finished=done.append,
        start_thread=False,
        persist=kwargs.pop("persist", False),
        **kwargs
    )
    return service, sfx, done


def test_timer_lifecycle():
    service, sfx, done = make()
    timer_id = service.start_preset(0)
    deadline = service.timers[timer_id].deadline
    assert ("countdown", timer_id) in service.tick(deadline - 2)
    events = service.tick(deadline + 0.1)
    assert ("finished", timer_id) in events
    assert sfx.calls[-1][0] == "alarm" and [t["id"] for t in done] == [timer_id]
    snapshot = service.get_running()[0]
    assert snapshot["finished"] and snapshot["ringing"]
    assert ("reminder", timer_id) in service.tick(deadline + 25)
    assert not service._snapshot(service.timers[timer_id], deadline + 3600)["ringing"]
    service.cancel(timer_id)
    assert not service.get_running()


def test_several_timers_with_labels_pause_and_add_time():
    service, _sfx, _done = make()
    pasta = service.start(600, "Pasta")
    eggs = service.start(240, "Eggs")
    assert [t["label"] for t in service.get_running()] == ["Eggs", "Pasta"]  # soonest first
    service.pause(pasta)
    left = service.get(pasta)["remaining"]
    service.tick(service.timers[eggs].deadline + 1)
    assert service.get(pasta)["remaining"] == left  # paused timers do not move
    assert service.get(eggs)["finished"]
    # Finished ones come first: they need attention.
    assert service.get_running()[0]["id"] == eggs
    service.pause(pasta)  # resume
    before = service.get(pasta)["remaining"]
    service.add_time(pasta, 60)
    assert service.get(pasta)["remaining"] >= before + 59
    service.stop_all()
    assert not service.get_all()


def test_limit_on_active_timers(monkeypatch):
    monkeypatch.setattr(config, "TIMER_MAX_ACTIVE", 2, raising=False)
    service, _sfx, _done = make()
    assert service.start(60) and service.start(60)
    assert service.start(60) is None and not service.can_start()


def test_timers_survive_a_restart(sandbox):
    service, _sfx, _done = make(persist=True)
    keep = service.start(900, "Roast")
    service.pause(service.start(300, "Rest"))
    service.shutdown()
    again, _sfx, _done = make(persist=True)
    titles = sorted(t["label"] for t in again.get_all())
    assert titles == ["Rest", "Roast"]
    assert any(t["paused"] for t in again.get_all())
    assert again.start(60) not in (keep, None)  # ids keep counting up


def test_preset_parsing():
    assert parse_preset(5) == (300, "")
    assert parse_preset(0.5) == (30, "")
    assert parse_preset((4, "Soft eggs")) == (240, "Soft eggs")
    assert parse_preset("x") is None and parse_preset(0) is None


def test_presets_from_config(monkeypatch):
    monkeypatch.setattr(config, "TIMERS", [3, (4, "Eggs"), "bad", -1])
    assert presets_from_config() == [(180, ""), (240, "Eggs")]


def test_finished_message_names_the_timer():
    assert "Pasta" in finished_message({"label": "Pasta", "total": 600})
    assert finished_message({"label": "", "total": 600})


def test_quick_labels_default_and_custom(monkeypatch):
    monkeypatch.setattr(config, "TIMER_QUICK_LABELS", None, raising=False)
    assert "Pasta" in timers_module.quick_labels()
    monkeypatch.setattr(config, "TIMER_QUICK_LABELS", ["Bread", " ", "Bread"], raising=False)
    assert timers_module.quick_labels() == ["Bread"]


def test_click_is_short_and_does_not_pile_up(monkeypatch):
    import threading

    from dornix_dashboard.core import sfx as sfx_module

    started, release = [], threading.Event()

    def fake_call(args, **kwargs):
        started.append(args)
        release.wait(2)
        return 0

    monkeypatch.setattr(sfx_module, "which", lambda name: "/usr/bin/play")
    monkeypatch.setattr(sfx_module.subprocess, "call", fake_call)
    effects = sfx_module.SoundEffects()
    effects.click(True)
    effects.click(False)  # the first one still plays: skipped
    release.set()
    for _ in range(100):
        if not effects._clicking:
            break
        threading.Event().wait(0.01)
    assert len(started) == 1
    assert "1200" in started[0] and float(started[0][4]) <= 0.05
