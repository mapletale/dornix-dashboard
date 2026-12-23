# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

import datetime

from helpers import FakeEngine, FakeSfx, Scheduler

from dornix_dashboard import config
from dornix_dashboard.core import alarms as alarms_module
from dornix_dashboard.core.alarms import AlarmService, due, next_alarm, parse_alarm, parse_days


def test_parse_days():
    assert parse_days("1-5") == {0, 1, 2, 3, 4}
    assert parse_days("6,7") == {5, 6}
    assert parse_days("1, 3-4") == {0, 2, 3}
    assert parse_days("*") == parse_days("") == set(range(7))
    assert parse_days("8") is None and parse_days("5-1") is None and parse_days("x") is None


def test_parse_alarm():
    alarm = parse_alarm(("07:15", "1-5", "Jazz FM"))
    assert alarm["time"] == datetime.time(7, 15) and alarm["station"] == "Jazz FM"
    assert parse_alarm(("7.30",))["days"] == set(range(7))
    assert parse_alarm(("25:00", "*")) is None
    assert parse_alarm("07:00") is None and parse_alarm(()) is None


def test_due_and_next():
    weekday = parse_alarm(("07:00", "1-5"))
    monday = datetime.datetime(2026, 12, 7, 7, 1)  # a Monday
    assert due(weekday, monday, fired_today=False)
    assert not due(weekday, monday, fired_today=True)
    assert not due(weekday, monday.replace(hour=8), fired_today=False)
    saturday = datetime.datetime(2026, 12, 5, 7, 1)
    assert not due(weekday, saturday, fired_today=False)
    # From Saturday morning the next weekday alarm is on Monday.
    assert next_alarm([weekday], saturday) == datetime.datetime(2026, 12, 7, 7, 0)
    assert next_alarm([], saturday) is None


def make_service(monkeypatch, sandbox, radio_ok=True, **settings):
    values = {
        "ALARMS": [("07:00", "*", "Jazz")],
        "ALARM_FADE_IN_SEC": 60,
        "ALARM_START_VOLUME": 20,
        "ALARM_VOLUME": 80,
        "ALARM_SNOOZE_MIN": 9,
        "ALARM_AUTO_STOP_MIN": 60,
    }
    values.update(settings)
    for name, value in values.items():
        monkeypatch.setattr(config, name, value, raising=False)
    engine, sfx, changes = FakeEngine(volume=55, radio_ok=radio_ok), FakeSfx(), []
    service = AlarmService(
        Scheduler(),
        engine,
        sfx,
        resolve_station=lambda name: ("Jazz FM", "http://jazz") if name == "Jazz" else None,
        on_change=lambda: changes.append(service.ringing),
    )
    return service, engine, sfx, changes


def test_rings_once_a_day_with_the_radio(monkeypatch, sandbox):
    service, engine, _sfx, changes = make_service(monkeypatch, sandbox)
    morning = datetime.datetime(2026, 12, 7, 7, 0, 30)
    assert service.check(morning)
    assert service.ringing and engine.played == [("http://jazz", "Jazz FM", 20)]
    assert changes == [True]
    service.stop()
    assert not service.ringing and engine.volume == 55  # the volume from before
    assert not service.check(morning + datetime.timedelta(seconds=30))
    # ...and the same is remembered across a restart.
    again, _engine, _sfx, _changes = make_service(monkeypatch, sandbox)
    assert not again.check(morning + datetime.timedelta(seconds=60))


def test_volume_fades_in(monkeypatch, sandbox):
    service, engine, _sfx, _changes = make_service(monkeypatch, sandbox)
    service.check(datetime.datetime(2026, 12, 7, 7, 0, 5))
    service.ringing_since -= 30
    service._while_ringing()
    assert 45 <= engine.volume <= 55  # halfway from 20 to 80
    service.ringing_since -= 60
    service._while_ringing()
    assert engine.volume == 80


def test_beeps_without_radio_and_snoozes(monkeypatch, sandbox):
    service, _engine, sfx, _changes = make_service(monkeypatch, sandbox, radio_ok=False)
    service.check(datetime.datetime(2026, 12, 7, 7, 0, 5))
    service._while_ringing()
    assert sfx.calls and sfx.calls[0][0] == "alarm"
    service.snooze()
    assert not service.ringing and service.snoozed_until
    assert service.next_alarm() == datetime.datetime.fromtimestamp(service.snoozed_until)
    service.snoozed_until = 1  # long past
    assert service.check(datetime.datetime(2026, 12, 7, 7, 20))
    assert service.ringing
    service.stop()
    assert service.snoozed_until is None


def test_stops_by_itself(monkeypatch, sandbox):
    service, _engine, _sfx, _changes = make_service(monkeypatch, sandbox)
    service.check(datetime.datetime(2026, 12, 7, 7, 0, 5))
    service.ringing_since -= 3601
    service._while_ringing()
    assert not service.ringing


def test_bad_entries_are_ignored(monkeypatch, sandbox):
    monkeypatch.setattr(config, "ALARMS", [("x",), ("06:30", "1-5")], raising=False)
    assert len(alarms_module.alarms_from_config()) == 1


def test_a_silent_station_gets_beeps(monkeypatch, sandbox):
    service, engine, sfx, _changes = make_service(monkeypatch, sandbox)
    service.check(datetime.datetime(2026, 12, 7, 7, 0, 5))
    service._while_ringing()
    assert not sfx.calls
    engine.get_position = lambda: (0.0, 0.0)  # connecting, for ever
    service._while_ringing()
    service._heard_at -= alarms_module.SILENT_STREAM_SEC + 1
    service._while_ringing()
    assert sfx.calls and engine.source == "radio"


def test_snooze_keeps_the_station(monkeypatch, sandbox):
    service, engine, _sfx, _changes = make_service(monkeypatch, sandbox)
    service.check(datetime.datetime(2026, 12, 7, 7, 0, 5))
    service.snooze()
    service.snoozed_until = 1
    service.check(datetime.datetime(2026, 12, 7, 7, 20))
    assert [entry[0] for entry in engine.played] == ["http://jazz", "http://jazz"]


def test_a_beeping_alarm_leaves_the_music_alone(monkeypatch, sandbox):
    service, engine, _sfx, _changes = make_service(
        monkeypatch, sandbox, ALARMS=[("07:00", "*", "")]
    )
    engine.source = "radio"  # the listener's own, playing since before
    service.check(datetime.datetime(2026, 12, 7, 7, 0, 5))
    service.stop()
    assert engine.stopped == 0


def test_old_days_are_forgotten(monkeypatch, sandbox):
    service, _engine, _sfx, _changes = make_service(monkeypatch, sandbox)
    service._fired = {"3-0615": "2026-11-01"}
    service.check(datetime.datetime(2026, 12, 7, 7, 0, 5))
    assert service._fired == {"0-0700": "2026-12-07"}
