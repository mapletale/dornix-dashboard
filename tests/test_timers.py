from dornix_dashboard import config
from dornix_dashboard.core import timers as timers_module
from dornix_dashboard.core.timers import (
    TimerService,
    finished_message,
    parse_preset,
    presets_from_config,
)
from helpers import FakeSfx


class Bus:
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
        **kwargs,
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


def test_timers_follow_the_clock_when_it_is_set(monkeypatch):
    service, _sfx, _done = make()
    clock = {"wall": 1000.0, "steady": 50.0}

    class FakeTime:
        time = staticmethod(lambda: clock["wall"])
        monotonic = staticmethod(lambda: clock["steady"])

    monkeypatch.setattr(timers_module, "time", FakeTime)
    timer_id = service.start(300)
    paused = service.start(200)
    service.pause(paused)
    service._follow_clock()
    for jump in (1700000000.0, -5000.0):  # the network time arrives; set back by hand
        clock["wall"] += jump + 1
        clock["steady"] += 1
        service._follow_clock()
    assert 295 <= service.get(timer_id)["remaining"] <= 300
    assert service.get(paused)["remaining"] == 200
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

    state.save(
        "timers.json",
        {
            "timers": [
                {"id": 1, "duration": 60, "deadline": 9e12},
                {"id": 2, "duration": 60, "deadline": float("inf")},
                {"id": 3, "duration": 60, "deadline": float("nan")},
            ]
        },
    )
    service, _sfx, _done = make(persist=True)
    assert [t["remaining"] for t in service.get_all()] == [60, 60]


def test_infinite_presets_are_ignored():
    assert parse_preset("inf") is None and parse_preset((float("inf"), "x")) is None


def test_every_sound_has_a_time_limit(monkeypatch):
    import subprocess

    from dornix_dashboard.core import sfx as sfx_module

    calls = []

    def hang(args, timeout=None, **_kwargs):
        calls.append(timeout)
        raise subprocess.TimeoutExpired(args, timeout)

    class Now:
        """Runs the thread's work at once."""

        def __init__(self, target, **_kwargs):
            self.start = target

    monkeypatch.setattr(sfx_module.subprocess, "call", hang)
    monkeypatch.setattr(sfx_module.threading, "Thread", Now)
    sfx = sfx_module.SoundEffects()
    sfx.sox_bin, sfx.winsound = "play", None
    sfx.click()
    sfx.click()  # a hung first one must not silence the second
    sfx.play_tone(440, 1)
    sfx.play_file(__file__)
    sfx.play_alarm()
    assert len(calls) == 5 and all(calls)
