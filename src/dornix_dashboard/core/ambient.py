"""When to show the idle screen, the night screen, or nothing at all.

The idle screen replaces the interface after a few minutes without a
touch: a large clock, the weather and the timers, optionally over photos
from a folder. At night (a fixed schedule, or from sunset to sunrise) it
becomes a dim clock on black and comes sooner, and the screen can be
switched off altogether.

Nothing here touches Tk: AmbientPolicy.decide() is a pure function of the
time, the last activity and what is playing, so it is tested directly.
The overlay in ui/widgets/ambient.py follows what it says.
"""

from __future__ import annotations

import datetime
import re

from dornix_dashboard import config
from dornix_dashboard.core.sun import sun_times
from dornix_dashboard.core.utils import get_logger

log = get_logger("Ambient")

MODE_NONE = None
MODE_IDLE = "idle"
MODE_NIGHT = "night"

NIGHT_OFF = "off"
NIGHT_SCHEDULE = "schedule"
NIGHT_SUN = "sun"


def parse_clock(text: str) -> datetime.time | None:
    """ "22:30" -> time(22, 30); None for anything else."""
    match = re.match(r"^\s*(\d{1,2})[:.](\d{2})\s*$", str(text or ""))
    if not match:
        return None
    hours, minutes = int(match.group(1)), int(match.group(2))
    if hours > 23 or minutes > 59:
        return None
    return datetime.time(hours, minutes)


def in_window(moment: datetime.time, start: datetime.time, end: datetime.time) -> bool:
    """Is `moment` inside [start, end), where the window may wrap midnight."""
    if start == end:
        return False
    if start < end:
        return start <= moment < end
    return moment >= start or moment < end


class AmbientPolicy:
    def __init__(self, settings=None):
        settings = settings or config
        self.idle_after = max(0, float(getattr(settings, "IDLE_SCREEN_AFTER_MIN", 10) or 0)) * 60
        self.idle_enabled = (
            bool(getattr(settings, "IDLE_SCREEN_ENABLED", True)) and self.idle_after > 0
        )
        self.night_mode = getattr(settings, "NIGHT_MODE", NIGHT_OFF) or NIGHT_OFF
        self.night_from = parse_clock(getattr(settings, "NIGHT_FROM", "22:00"))
        self.night_to = parse_clock(getattr(settings, "NIGHT_TO", "07:00"))
        self.night_after = max(0, float(getattr(settings, "NIGHT_SCREEN_AFTER_MIN", 1) or 0)) * 60
        off_after = getattr(settings, "NIGHT_SCREEN_OFF_AFTER_MIN", 0) or 0
        self.screen_off_after = max(0, float(off_after)) * 60
        self.coords = getattr(settings, "WEATHER_LOCATION", None)
        self._sun_cache = (None, None, None)

        if self.night_mode == NIGHT_SCHEDULE and not (self.night_from and self.night_to):
            log.warning("NIGHT_FROM / NIGHT_TO not understood; night mode is off")
            self.night_mode = NIGHT_OFF
        if self.night_mode == NIGHT_SUN and not self.coords:
            log.warning("Night mode follows the sun but no weather location is set; it is off")
            self.night_mode = NIGHT_OFF

    @property
    def enabled(self) -> bool:
        return self.idle_enabled or self.night_mode != NIGHT_OFF

    def is_night(self, now: datetime.datetime) -> bool:
        if self.night_mode == NIGHT_SCHEDULE:
            return in_window(now.time(), self.night_from, self.night_to)
        if self.night_mode == NIGHT_SUN:
            rise, fall = self._sun(now.date())
            if rise is None:
                # Polar day or night: fall back to the fixed hours.
                if self.night_from and self.night_to:
                    return in_window(now.time(), self.night_from, self.night_to)
                return False
            return now < rise or now >= fall
        return False

    def _sun(self, day):
        if self._sun_cache[0] != day:
            try:
                latitude, longitude = float(self.coords[0]), float(self.coords[1])
                rise, fall = sun_times(day, latitude, longitude)
            except (TypeError, ValueError, IndexError):
                rise = fall = None
            self._sun_cache = (day, rise, fall)
        return self._sun_cache[1], self._sun_cache[2]

    def decide(self, now: datetime.datetime, idle_sec: float, video: bool, alerting: bool):
        """(mode, screen_off) for this moment.

        video: a film is on screen - never cover it. alerting: a timer or
        an alarm is ringing - the interface must be visible.
        """
        if video or alerting:
            return MODE_NONE, False
        night = self.is_night(now)
        if night:
            if idle_sec >= self.night_after:
                off = bool(self.screen_off_after) and idle_sec >= self.screen_off_after
                return MODE_NIGHT, off
            return MODE_NONE, False
        if self.idle_enabled and idle_sec >= self.idle_after:
            return MODE_IDLE, False
        return MODE_NONE, False
