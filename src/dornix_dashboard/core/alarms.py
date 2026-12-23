# -*- coding: utf-8 -*-
"""Alarm clock: wake up to the radio.

    ALARMS = [
        ("07:00", "1-5", "Jazz FM"),     # weekdays, this station
        ("09:30", "6,7", ""),            # weekend, the last station played
    ]

Days are numbers, 1 = Monday ... 7 = Sunday, as a list ("1,3,5"), a range
("1-5") or both; "*" or an empty field means every day. The station is a
name from RADIO_STATIONS or a stream address; empty means the station
played last (or the first one). Without a working radio the alarm beeps.

The radio starts quietly and grows louder over ALARM_FADE_IN_SEC. Snooze
rings again after ALARM_SNOOZE_MIN; an alarm nobody stops ends by itself
after ALARM_AUTO_STOP_MIN.

Driven by the Tk clock; nothing here runs on another thread.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import datetime
import re
import time

from dornix_dashboard import config
from dornix_dashboard.core import state
from dornix_dashboard.core.ambient import parse_clock
from dornix_dashboard.core.utils import get_logger
from dornix_dashboard.core.compat import to_text

log = get_logger("Alarms")

TICK_MS = 5000
# An alarm is still started this long after its minute: the machine may
# have been busy (or asleep) exactly then.
GRACE_SEC = 180
BEEP_EVERY_SEC = 4
# A station that stays silent this long gets help from the beeper.
SILENT_STREAM_SEC = 8


def parse_days(text):
    """ "1-5" / "6,7" / "*" -> weekday numbers (0 = Monday), or None."""
    text = to_text(text or "").strip()
    if text in ("", "*"):
        return set(range(7))
    days = set()
    for part in re.split(r"[,\s]+", text):
        if not part:
            continue
        match = re.match(r"^([1-7])(?:-([1-7]))?$", part)
        if not match:
            return None
        first = int(match.group(1))
        last = int(match.group(2) or first)
        if last < first:
            return None
        days.update(range(first - 1, last))
    return days or None


def parse_alarm(entry):
    """A config entry -> {"time", "days", "station"}, or None."""
    if not isinstance(entry, (list, tuple)) or not entry:
        return None
    moment = parse_clock(entry[0])
    days = parse_days(entry[1] if len(entry) > 1 else "*")
    station = to_text(entry[2]).strip() if len(entry) > 2 and entry[2] else ""
    if moment is None or days is None:
        return None
    return {"time": moment, "days": days, "station": station}


def alarms_from_config():
    alarms = []
    for entry in getattr(config, "ALARMS", None) or []:
        alarm = parse_alarm(entry)
        if alarm:
            alarms.append(alarm)
        else:
            log.warning("Ignoring alarm %r", entry)
    return alarms


def due(alarm, now, fired_today):
    if fired_today or now.weekday() not in alarm["days"]:
        return False
    start = now.replace(
        hour=alarm["time"].hour, minute=alarm["time"].minute, second=0, microsecond=0
    )
    return start <= now < start + datetime.timedelta(seconds=GRACE_SEC)


def next_alarm(alarms, now):
    """The datetime of the next alarm within a week, or None."""
    best = None
    for alarm in alarms:
        for offset in range(8):
            day = now + datetime.timedelta(days=offset)
            if day.weekday() not in alarm["days"]:
                continue
            moment = day.replace(
                hour=alarm["time"].hour, minute=alarm["time"].minute, second=0, microsecond=0
            )
            if moment > now:
                if best is None or moment < best:
                    best = moment
                break
    return best


class AlarmService(object):
    STATE_FILE = "alarms.json"

    def __init__(self, scheduler, engine, sfx, resolve_station=None, on_change=None):
        """resolve_station(name) -> (label, url) or None; on_change() when
        an alarm starts or ends (the screen shows or hides its banner)."""
        self.scheduler = scheduler
        self.engine = engine
        self.sfx = sfx
        self.resolve_station = resolve_station
        self.on_change = on_change
        self.alarms = alarms_from_config()
        self.fade_sec = max(0, int(getattr(config, "ALARM_FADE_IN_SEC", 60)))
        self.start_volume = max(0, min(100, int(getattr(config, "ALARM_START_VOLUME", 20))))
        self.full_volume = max(0, min(100, int(getattr(config, "ALARM_VOLUME", 80))))
        self.snooze_sec = max(60, int(getattr(config, "ALARM_SNOOZE_MIN", 9)) * 60)
        self.auto_stop_sec = max(60, int(getattr(config, "ALARM_AUTO_STOP_MIN", 60)) * 60)

        self.ringing = False
        self.ringing_since = None
        self.snoozed_until = None
        self.label = ""
        self._station = ""
        self._radio = False  # the station playing is the alarm's
        self._beeping = False
        self._faded_in = False
        self._last_beep = 0.0
        self._last_position = 0.0
        self._heard_at = 0.0
        self._volume_before = None
        fired = state.load(self.STATE_FILE, {}) or {}
        self._fired = fired if isinstance(fired, dict) else {}
        if self.alarms:
            log.info("%d alarm(s) set", len(self.alarms))
            self.scheduler.after(TICK_MS, self._tick)

    # -- state ---------------------------------------------------------------

    def next_alarm(self, now=None):
        if self.snoozed_until:
            return datetime.datetime.fromtimestamp(self.snoozed_until)
        return next_alarm(self.alarms, now or datetime.datetime.now())

    def _key(self, index):
        return "%d-%s" % (index, self.alarms[index]["time"].strftime("%H%M"))

    def _changed(self):
        if self.on_change:
            try:
                self.on_change()
            except Exception:
                log.exception("Alarm change handler raised")

    # -- the clock -----------------------------------------------------------

    def check(self, now=None):
        """Start an alarm that is due. Returns True if one started."""
        now = now or datetime.datetime.now()
        if self.ringing:
            return False
        if self.snoozed_until and time.time() >= self.snoozed_until:
            self.snoozed_until = None
            self.ring(self.label, self._station)
            return True
        today = now.date().isoformat()
        for index, alarm in enumerate(self.alarms):
            key = self._key(index)
            if due(alarm, now, self._fired.get(key) == today):
                # Only today's entries matter; without this the file kept one
                # for every time ever set.
                self._fired = dict(
                    (name, day) for name, day in self._fired.items() if day == today
                )
                self._fired[key] = today
                state.save(self.STATE_FILE, self._fired)
                self.ring(alarm["time"].strftime("%H:%M"), alarm["station"])
                return True
        return False

    def _tick(self):
        try:
            self.check()
            if self.ringing:
                self._while_ringing()
        except Exception:
            log.exception("Alarm check failed")
        self.scheduler.after(1000 if self.ringing else TICK_MS, self._tick)

    # -- ringing ----------------------------------------------------------------

    def ring(self, label, station=""):
        log.info("Alarm %s", label)
        self.ringing = True
        self.ringing_since = time.time()
        self.label = label
        self._station = station
        self._beeping = True
        self._radio = False
        self._last_position = 0.0
        self._heard_at = time.time()
        self._faded_in = False
        # The level music should come back to, even when nothing plays now
        # (libvlc then reports no volume at all).
        self._volume_before = self.engine.intended_volume()
        target = self.resolve_station(station) if self.resolve_station else None
        if target and self.engine.is_available():
            name, url = target
            if self.engine.play_radio(
                url, name, volume=self.start_volume if self.fade_sec else self.full_volume
            ):
                self._beeping = False
                self._radio = True
        self._changed()

    def _while_ringing(self):
        elapsed = time.time() - (self.ringing_since or time.time())
        if elapsed >= self.auto_stop_sec:
            log.info("Alarm stopped by itself after %d min", self.auto_stop_sec // 60)
            self.stop()
            return
        if self._beeping:
            self._beep()
            return
        if self.engine.source != self.engine.SOURCE_RADIO:
            # The stream failed or was stopped elsewhere: fall back to beeps.
            self._beeping = True
            self._radio = False
            return
        position = self.engine.get_position()[0]
        if position != self._last_position:
            self._last_position = position
            self._heard_at = time.time()
        elif time.time() - self._heard_at >= SILENT_STREAM_SEC:
            # Still connecting, or connected to a station that sends
            # nothing: nobody wakes up to that, so beep until it plays.
            self._beep()
        if self.fade_sec and not self._faded_in:
            # Also when a tick came late: the last step lands on full volume.
            share = min(1.0, elapsed / float(self.fade_sec))
            volume = self.start_volume + (self.full_volume - self.start_volume) * share
            self.engine.set_volume(int(round(volume)))
            self._faded_in = share >= 1.0

    def _beep(self):
        if time.time() - self._last_beep >= BEEP_EVERY_SEC:
            self._last_beep = time.time()
            self.sfx.play_alarm(beeps=3)

    def _silence(self):
        self.ringing = False
        self._beeping = False
        # Only the alarm's own station: a beeping alarm leaves alone what
        # was playing before it.
        if self._radio and self.engine.source == self.engine.SOURCE_RADIO:
            self.engine.stop()
        self._radio = False
        # The volume the player had before the alarm, not the alarm's.
        if self._volume_before is not None:
            self.engine.set_volume(self._volume_before)
            self._volume_before = None

    def stop(self):
        """Stop ringing (and cancel a snooze)."""
        if not self.ringing and not self.snoozed_until:
            return
        self._silence()
        self.snoozed_until = None
        self._changed()

    def snooze(self):
        if not self.ringing:
            return
        self._silence()
        self.snoozed_until = time.time() + self.snooze_sec
        log.info("Alarm snoozed for %d min", self.snooze_sec // 60)
        self._changed()
