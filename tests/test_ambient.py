# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

import datetime
from helpers import Namespace

from dornix_dashboard.core.ambient import (
    MODE_IDLE,
    MODE_NIGHT,
    MODE_NONE,
    AmbientPolicy,
    in_window,
    parse_clock,
)
from dornix_dashboard.core.recipes import find_durations
from dornix_dashboard.core.sun import sun_times


def settings(**values):
    base = {
        "IDLE_SCREEN_ENABLED": True,
        "IDLE_SCREEN_AFTER_MIN": 10,
        "NIGHT_MODE": "schedule",
        "NIGHT_FROM": "22:00",
        "NIGHT_TO": "07:00",
        "NIGHT_SCREEN_AFTER_MIN": 1,
        "NIGHT_SCREEN_OFF_AFTER_MIN": 5,
        "WEATHER_LOCATION": None,
    }
    base.update(values)
    return Namespace(**base)


def test_clock_and_window():
    assert parse_clock("7:05") == datetime.time(7, 5) and parse_clock("23.59")
    assert parse_clock("24:00") is None and parse_clock("noon") is None
    late, early = datetime.time(22), datetime.time(7)
    assert in_window(datetime.time(23, 30), late, early)
    assert in_window(datetime.time(3), late, early)
    assert not in_window(datetime.time(12), late, early)
    assert not in_window(datetime.time(12), late, late)


def test_policy_decisions():
    policy = AmbientPolicy(settings())
    noon = datetime.datetime(2026, 12, 5, 12, 0)
    night = datetime.datetime(2026, 12, 5, 23, 0)
    assert policy.decide(noon, 30, False, False) == (MODE_NONE, False)
    assert policy.decide(noon, 601, False, False) == (MODE_IDLE, False)
    assert policy.decide(night, 61, False, False) == (MODE_NIGHT, False)
    assert policy.decide(night, 301, False, False) == (MODE_NIGHT, True)
    # Never over a film or a ringing timer.
    assert policy.decide(night, 9999, True, False) == (MODE_NONE, False)
    assert policy.decide(noon, 9999, False, True) == (MODE_NONE, False)


def test_policy_switches_off_when_misconfigured():
    assert AmbientPolicy(settings(NIGHT_FROM="late")).night_mode == "off"
    assert AmbientPolicy(settings(NIGHT_MODE="sun")).night_mode == "off"
    off = AmbientPolicy(settings(IDLE_SCREEN_ENABLED=False, NIGHT_MODE="off"))
    assert not off.enabled


def test_night_follows_the_sun():
    policy = AmbientPolicy(settings(NIGHT_MODE="sun", WEATHER_LOCATION=(51.5, 0.0)))
    rise, fall = policy._sun(datetime.date(2026, 6, 21))
    assert rise.hour < 8 and fall.hour > 17  # local time, whatever the zone
    assert policy.is_night(rise - datetime.timedelta(minutes=30))
    assert not policy.is_night(rise + datetime.timedelta(hours=3))
    assert policy.is_night(fall + datetime.timedelta(minutes=1))


def test_sun_times_are_plausible():
    rise, fall = sun_times(datetime.date(2026, 3, 20), 0.0, 0.0)
    assert rise < fall and 11.5 <= (fall - rise).total_seconds() / 3600 <= 12.5
    # Polar night in Tromsø.
    assert sun_times(datetime.date(2026, 12, 21), 69.65, 18.96) == (None, None)


def test_find_durations():
    spans = find_durations("Boil for 10 min, then rest 1 h 30 min. Stir 45 sec.")
    assert [seconds for _s, _e, seconds in spans] == [600, 5400, 45]
    assert find_durations("Cook 2 min and 30 sec")[0][2] == 150
    text = "Варить 7 минут, затем 1,5 часа"
    assert [seconds for _s, _e, seconds in find_durations(text)] == [420, 5400]
    assert find_durations("Serve with 2 eggs") == []
