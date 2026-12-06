# -*- coding: utf-8 -*-
"""Sunrise and sunset from coordinates, without a network.

The NOAA approximation (accurate to a minute or two away from the polar
circles), so the night mode can follow the sun with nothing but the
latitude and longitude already set for the weather.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import datetime
import time
import math


def _sun_time(day, latitude, longitude, rising):
    """UTC datetime of sunrise or sunset on `day`, or None (polar day/night)."""
    zenith = 90.833  # the sun's upper edge, with refraction
    n = day.timetuple().tm_yday
    lng_hour = longitude / 15.0
    t = n + ((6 if rising else 18) - lng_hour) / 24.0

    mean_anomaly = 0.9856 * t - 3.289
    true_longitude = (
        mean_anomaly
        + 1.916 * math.sin(math.radians(mean_anomaly))
        + 0.020 * math.sin(math.radians(2 * mean_anomaly))
        + 282.634
    ) % 360

    right_ascension = (
        math.degrees(math.atan(0.91764 * math.tan(math.radians(true_longitude)))) % 360
    )
    # Into the same quadrant as the true longitude.
    right_ascension += (true_longitude // 90) * 90 - (right_ascension // 90) * 90
    right_ascension /= 15.0

    sin_dec = 0.39782 * math.sin(math.radians(true_longitude))
    cos_dec = math.cos(math.asin(sin_dec))
    cos_h = (math.cos(math.radians(zenith)) - sin_dec * math.sin(math.radians(latitude))) / (
        cos_dec * math.cos(math.radians(latitude))
    )
    if cos_h > 1 or cos_h < -1:
        return None

    hour_angle = (
        (360 - math.degrees(math.acos(cos_h))) if rising else math.degrees(math.acos(cos_h))
    )
    hour_angle /= 15.0
    local_mean = hour_angle + right_ascension - 0.06571 * t - 6.622
    utc_hours = (local_mean - lng_hour) % 24
    midnight = datetime.datetime(day.year, day.month, day.day)
    return midnight + datetime.timedelta(hours=utc_hours)


def sun_times(day, latitude, longitude):
    """(sunrise, sunset) as local naive datetimes, or (None, None)."""
    offset = _utc_offset()
    rise = _sun_time(day, latitude, longitude, True)
    fall = _sun_time(day, latitude, longitude, False)
    if rise is None or fall is None:
        return None, None
    rise, fall = rise + offset, fall + offset
    # The UTC hour can wrap past midnight for far-east or far-west places.
    if rise.date() != day:
        rise = rise.replace(year=day.year, month=day.month, day=day.day)
    if fall.date() != day:
        fall = fall.replace(year=day.year, month=day.month, day=day.day)
    return rise, fall


def _utc_offset():
    """The local zone's current distance from UTC (DST included)."""
    local = time.localtime()
    seconds = time.altzone if local.tm_isdst > 0 and time.daylight else time.timezone
    return datetime.timedelta(seconds=-seconds)
