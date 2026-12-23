# -*- coding: utf-8 -*-
"""Kitchen timers, of two kinds.

Minute timers: one duration. Tap - a beep - the countdown runs; when it is
over the end signal sounds and the timer is simply gone, back where it
started. No pause, no restart, no "done" card to close; Stop (with its own
beep) is the only thing to do to a running one.

Interval timers: the same, but a round is a working step followed by an
optional break - waffles: 6 min baking, 30 s to pour the next one - and
round follows round by itself until stopped. Every change of step is
heard: the end of the working step sounds like the end of a minute timer,
the end of the break (the next round has begun) is two short high beeps.

Timers live outside the widgets so countdowns keep running when you switch
screens, and so the status bar can show remaining time from anywhere. Time
left is computed from a deadline on the wall clock, never by counting down,
and running timers are written to DATA_DIR/timers.json on every change: a
restart in the middle of cooking does not lose them.

A timer started from a tile remembers the tile (its "slot"), so the tile
can show the countdown and a tap cannot start the same one twice. Timers
started elsewhere (a recipe step) have no slot.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import os
import threading
import time

from dornix_dashboard import config
from dornix_dashboard.core import state
from dornix_dashboard.core.compat import monotonic, to_text
from dornix_dashboard.core.i18n import N_, _
from dornix_dashboard.core.utils import get_logger

log = get_logger("Timers")

STATE_FILE = "timers.json"
COUNTDOWN_LEAD_SEC = 3
# A timer that ran out this long before the program came back is dropped
# rather than restored; one that ran out more recently sounds its end once.
RESTORE_MAX_OVERDUE_SEC = 10 * 60
MAX_DURATION_SEC = 24 * 3600
MAX_REST_SEC = 3600
MAX_ROUNDS = 99
# A step that ended more than this long ago means the program was not
# running: the next step starts from now rather than from when it ended.
LATE_PHASE_SEC = 5
# The clock going back by more than this was set, not adjusted.
CLOCK_JUMP_SEC = 2

WORK = "work"
REST = "rest"

# Interval tiles when config.TIMER_INTERVALS is None:
# (minutes, name, break seconds, rounds); rounds 0 = until stopped.
DEFAULT_INTERVALS = (
    (6, N_("Waffles"), 30, 0),  # baking, then pour the next one
    (20, N_("Cutlets"), 10 * 60, 0),  # one side 20 min, then 10 min more
)


# -- presets ---------------------------------------------------------------------


def parse_rounds(value):
    """ "8" -> 8; "", "inf", "0" and the infinity sign -> 0 (until stopped).

    Raises ValueError for anything else.
    """
    text = to_text(value if value is not None else "").strip().lower()
    if text in ("", "0", "inf", "infinite", "endless", "∞", "*"):
        return 0
    rounds = int(float(text))
    if not 0 <= rounds <= MAX_ROUNDS:
        raise ValueError(text)
    return rounds


def parse_preset(entry):
    """A config entry -> (seconds, label, rest, rounds), or None if unusable.

    Accepted: 10 (minutes), 1.5, (10, "Pasta"), and as an interval timer
    (6, "Waffles", 30) - a 30 s break, until stopped - or
    (5, "Cutlets", 10, 2) for two rounds only. rounds is 1 for a minute
    timer and 0 for "until stopped".
    """
    label = ""
    rest = 0
    rounds = 1
    if isinstance(entry, (list, tuple)):
        if not entry:
            return None
        minutes = entry[0]
        if len(entry) > 1 and entry[1]:
            label = to_text(entry[1])
        if len(entry) > 2:
            try:
                rest = int(round(float(entry[2] or 0)))
                rounds = parse_rounds(entry[3]) if len(entry) > 3 else 0
            except (TypeError, ValueError, OverflowError):
                return None
            if not 0 <= rest <= MAX_REST_SEC:
                return None
    else:
        minutes = entry
    try:
        seconds = int(round(float(minutes) * 60))
    except (TypeError, ValueError, OverflowError):
        return None
    if not 1 <= seconds <= MAX_DURATION_SEC:
        return None
    return seconds, label, rest, rounds


def _parse_all(entries):
    presets = []
    for entry in entries or []:
        parsed = parse_preset(entry)
        if parsed:
            presets.append(parsed)
        else:
            log.warning("Ignoring timer preset %r", entry)
    return presets


def is_interval(preset):
    return bool(preset[2]) or preset[3] != 1


def minute_presets():
    """The minute tiles (config.TIMERS): (seconds, label, 0, 1) each."""
    return [p for p in _parse_all(getattr(config, "TIMERS", None)) if not is_interval(p)]


def interval_presets():
    """The interval tiles: config.TIMER_INTERVALS (None = the built-in
    list), plus any interval written into config.TIMERS."""
    entries = getattr(config, "TIMER_INTERVALS", None)
    if entries is None:
        presets = [
            (int(round(minutes * 60)), _(label), rest, rounds)
            for minutes, label, rest, rounds in DEFAULT_INTERVALS
        ]
    else:
        presets = _parse_all(entries)
    presets = [p if is_interval(p) else (p[0], p[1], 0, 0) for p in presets]
    extra = [p for p in _parse_all(getattr(config, "TIMERS", None)) if is_interval(p)]
    return presets + extra


def describe_duration(seconds):
    """ "10 min", "1 h 30 min", "45 s" - for captions and announcements."""
    seconds = int(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    parts = []
    if hours:
        parts.append(_("{n} h").format(n=hours))
    if minutes:
        parts.append(_("{n} min").format(n=minutes))
    if secs or not parts:
        parts.append(_("{n} s").format(n=secs))
    return " ".join(parts)


# -- one timer -------------------------------------------------------------------


class Timer(object):
    def __init__(self, timer_id, duration, label="", rest=0, rounds=1, slot=None):
        self.id = timer_id
        self.label = label or ""
        self.base = int(duration)  # the working step
        self.rest = int(rest or 0)  # the break after it (interval timers)
        self.rounds = int(rounds)  # 1 = a minute timer, 0 = until stopped
        self.slot = slot  # the tile it was started from, if any
        self.round = 1
        self.phase = WORK
        self.duration = int(duration)  # the step under way
        self.deadline = None

    @property
    def interval(self):
        return self.rounds != 1

    @property
    def last_round(self):
        return self.rounds != 0 and self.round >= self.rounds

    def remaining(self, now=None):
        if self.deadline is None:
            return self.duration
        return max(0, int(round(self.deadline - (now or time.time()))))

    def title(self):
        return self.label or describe_duration(self.base)

    def begin(self, phase, seconds, at):
        self.phase = phase
        self.duration = int(seconds)
        self.deadline = at + seconds

    def to_dict(self):
        return {
            "id": self.id,
            "label": self.label,
            "base": self.base,
            "rest": self.rest,
            "rounds": self.rounds,
            "slot": self.slot,
            "round": self.round,
            "phase": self.phase,
            "duration": self.duration,
            "deadline": self.deadline,
        }

    @classmethod
    def from_dict(cls, data):
        """A saved timer, or None. Paused and finished timers of older
        versions are not brought back: those states are gone."""
        try:
            deadline = data.get("deadline")
            if deadline is None:
                return None
            duration = int(data["duration"])
            timer = cls(
                int(data["id"]),
                int(data.get("base") or duration),
                to_text(data.get("label") or ""),
                max(0, int(data.get("rest") or 0)),
                max(0, int(data.get("rounds", 1))),
                to_text(data["slot"]) if data.get("slot") else None,
            )
            timer.round = max(1, int(data.get("round") or 1))
            timer.phase = REST if data.get("phase") == REST and timer.interval else WORK
            timer.duration = duration
            timer.deadline = float(deadline)
        except (KeyError, TypeError, ValueError, OverflowError):
            return None
        if timer.base <= 0 or timer.duration <= 0 or timer.deadline != timer.deadline:
            return None
        # Further away than the whole step: the clock was wrong when it was
        # saved. Never leave a timer that would run for years.
        timer.deadline = min(timer.deadline, time.time() + timer.duration)
        return timer


# -- the service -----------------------------------------------------------------


class TimerService(object):
    """Every timer, driven by one background thread.

    on_finished(snapshot) is called on the service's own thread when a
    timer ends for good; the receiver marshals to Tk itself.
    """

    def __init__(
        self,
        sfx,
        bus=None,
        presets=None,
        countdown_sound=None,
        on_finished=None,
        start_thread=True,
        persist=True,
        intervals=None,
    ):
        self.sfx = sfx
        self.bus = bus
        self.presets = list(presets) if presets is not None else minute_presets()
        self.intervals = list(intervals) if intervals is not None else interval_presets()
        self.countdown_sound = countdown_sound or config.COUNTDOWN_SOUND
        self.on_finished = on_finished
        self.persist = persist
        self.max_active = max(1, int(getattr(config, "TIMER_MAX_ACTIVE", 8)))

        self.timers = {}
        self._next_id = 1
        self._lock = threading.RLock()
        self._save_lock = threading.Lock()
        self._clock_offset = None
        self._stop_event = threading.Event()
        self._countdown_fired = set()

        if persist:
            self._restore()

        if start_thread:
            thread = threading.Thread(target=self._loop, name="Timers")
            thread.daemon = True
            thread.start()

    # -- starting and stopping ---------------------------------------------------

    def start(self, seconds, label="", rest=0, rounds=1, slot=None):
        """Start a timer, with its start beep. Returns its id, or None when
        none can start (too many running, or a duration out of range).

        rest and rounds make it an interval timer: rounds of `seconds` with
        a break of `rest` seconds after each; rounds 0 = until stopped.
        """
        seconds = int(seconds)
        rest = int(rest or 0)
        rounds = int(rounds)
        if not 1 <= seconds <= MAX_DURATION_SEC:
            return None
        if not (0 <= rest <= MAX_REST_SEC and 0 <= rounds <= MAX_ROUNDS):
            return None
        with self._lock:
            if slot is not None:
                for timer in self.timers.values():
                    if timer.slot == slot:
                        return timer.id
            if len(self.timers) >= self.max_active:
                log.warning("Not starting a timer: %d already running", len(self.timers))
                return None
            timer = Timer(self._next_id, seconds, (label or "").strip(), rest, rounds, slot)
            self._next_id += 1
            timer.begin(WORK, seconds, time.time())
            self.timers[timer.id] = timer
            log.info("Timer %d started: %s", timer.id, timer.title())
        self._save()
        self._beep("start")
        return timer.id

    def start_minute(self, index):
        """Start minute tile `index` (or return the one already running)."""
        try:
            seconds, label, _rest, _rounds = self.presets[index]
        except (IndexError, ValueError):
            return None
        return self.start(seconds, label, slot="m%d" % index)

    def start_interval(self, index):
        try:
            seconds, label, rest, rounds = self.intervals[index]
        except (IndexError, ValueError):
            return None
        return self.start(seconds, label, rest, rounds, slot="i%d" % index)

    def cancel(self, timer_id):
        """Stop a timer, with the stop beep."""
        with self._lock:
            if self.timers.pop(timer_id, None) is None:
                return
            self._countdown_fired.discard(timer_id)
        self._save()
        self._beep("stop")

    def stop_all(self):
        with self._lock:
            had = bool(self.timers)
            self.timers.clear()
            self._countdown_fired.clear()
        self._save()
        if had:
            self._beep("stop")

    # -- reading -----------------------------------------------------------------

    def get(self, timer_id):
        with self._lock:
            timer = self.timers.get(timer_id)
            return self._snapshot(timer, time.time()) if timer else None

    def get_all(self):
        """Every timer, in the order they were started."""
        with self._lock:
            now = time.time()
            return [
                self._snapshot(t, now) for t in sorted(self.timers.values(), key=lambda t: t.id)
            ]

    def get_running(self):
        """Soonest first."""
        timers = self.get_all()
        timers.sort(key=lambda x: x["remaining"])
        return timers

    def by_slot(self):
        """{slot: snapshot} for the timers started from a tile."""
        return dict((t["slot"], t) for t in self.get_all() if t["slot"])

    def can_start(self):
        with self._lock:
            return len(self.timers) < self.max_active

    def _snapshot(self, timer, now):
        return {
            "id": timer.id,
            "label": timer.label,
            "title": timer.title(),
            "remaining": timer.remaining(now),
            "total": timer.duration,
            "base": timer.base,
            "rest": timer.rest,
            "rounds": timer.rounds,
            "round": timer.round,
            "phase": timer.phase,
            "interval": timer.interval,
            "slot": timer.slot,
            # Kept for the status bar and the idle screen.
            "running": True,
            "paused": False,
            "finished": False,
            "ringing": False,
        }

    # -- the clock ---------------------------------------------------------------

    def shutdown(self):
        self._stop_event.set()
        self._save()

    def has_countdown_sound(self):
        return bool(self.countdown_sound) and os.path.exists(self.countdown_sound)

    def tick(self, now=None):
        """Advance every timer. Returns the events produced (for tests)."""
        now = now or time.time()
        events = []
        snapshots = {}
        silent = set()  # ended without the countdown sound before it
        changed = False
        with self._lock:
            for timer in list(self.timers.values()):
                left = timer.remaining(now)
                if (
                    left <= COUNTDOWN_LEAD_SEC
                    and timer.phase == WORK
                    and timer.id not in self._countdown_fired
                    and timer.duration > COUNTDOWN_LEAD_SEC
                ):
                    self._countdown_fired.add(timer.id)
                    events.append(("countdown", timer.id))
                if left > 0:
                    continue
                changed = True
                if timer.id not in self._countdown_fired:
                    silent.add(timer.id)
                self._countdown_fired.discard(timer.id)
                if timer.phase == WORK and timer.last_round:
                    # Over: the end signal, and the timer is simply gone.
                    snapshots[timer.id] = self._snapshot(timer, now)
                    del self.timers[timer.id]
                    events.append(("finished", timer.id))
                    continue
                # The next step starts when this one ended, not at this
                # tick, so rounds do not drift - unless the program was
                # not running.
                start = timer.deadline if now - timer.deadline < LATE_PHASE_SEC else now
                if timer.phase == WORK and timer.rest:
                    timer.begin(REST, timer.rest, start)
                    events.append(("step_done", timer.id))
                else:
                    if timer.phase == REST:
                        events.append(("next_round", timer.id))
                    else:
                        events.append(("step_done", timer.id))
                    timer.round += 1
                    timer.begin(WORK, timer.base, start)
            for _kind, timer_id in events:
                if timer_id in self.timers:
                    snapshots[timer_id] = self._snapshot(self.timers[timer_id], now)

        if changed:
            self._save()
        for kind, timer_id in events:
            self._handle_event(kind, snapshots.get(timer_id), timer_id in silent)
        return events

    def _handle_event(self, kind, snapshot, silent=False):
        try:
            if kind == "countdown":
                if self.has_countdown_sound():
                    self.sfx.play_file(self.countdown_sound)
            elif kind in ("finished", "step_done"):
                if kind == "finished":
                    log.info("Timer finished: %s", snapshot and snapshot["title"])
                # The countdown file already ends with the final beep;
                # without it, or in a step too short for it, synthesise
                # one so the end is never silent.
                if silent or not self.has_countdown_sound():
                    self.sfx.play_alarm()
                if self.bus:
                    self.bus.emit("timer.finished" if kind == "finished" else "timer.step",
                                  timer=snapshot)
                if self.on_finished:
                    self.on_finished(snapshot)
            elif kind == "next_round":
                # The break is over: two short high beeps, unlike the end.
                self.sfx.play_alarm(beeps=2, freq=1568, length=0.1, gap=0.06)
        except Exception:
            log.exception("Timer event %s failed", kind)

    def _beep(self, kind):
        if not getattr(config, "TIMER_CLICK_SOUND", True):
            return
        try:
            self.sfx.beep(kind)
        except Exception:
            log.exception("Timer beep failed")

    def _loop(self):
        """One thread drives every timer; cheaper than a thread each."""
        while not self._stop_event.is_set():
            try:
                self._follow_clock()
                self.tick()
            except Exception:
                # Losing this thread would stop every timer without a word.
                log.exception("Timer tick failed")
            # wait() rather than sleep() so shutdown is immediate.
            self._stop_event.wait(0.5)

    def _follow_clock(self):
        """Move the deadlines along when the clock is set.

        A computer with an empty clock battery starts in the past and is
        put right by the network a minute later: timers started before that
        would all end at once, or, the other way round, run for hours more.
        A jump ahead of less than a day is taken for the computer having
        slept, and that time does count.
        """
        offset = time.time() - monotonic()
        previous, self._clock_offset = self._clock_offset, offset
        if previous is None:
            return
        jump = offset - previous
        if -CLOCK_JUMP_SEC < jump < MAX_DURATION_SEC:
            return
        log.warning("The clock moved by %.0f s; timers follow", jump)
        with self._lock:
            for timer in self.timers.values():
                timer.deadline += jump
        self._save()

    # -- persistence -------------------------------------------------------------

    def _save(self):
        if not self.persist:
            return
        # One writer at a time, each with the state as it is when its turn
        # comes: otherwise an older list could be written last.
        with self._save_lock:
            with self._lock:
                data = {
                    "next_id": self._next_id,
                    "timers": [t.to_dict() for t in self.timers.values()],
                }
            state.save(STATE_FILE, data)

    def _restore(self):
        data = state.load(STATE_FILE, {}) or {}
        if not isinstance(data, dict):
            return
        now = time.time()
        restored = 0
        for entry in data.get("timers") or []:
            timer = Timer.from_dict(entry) if isinstance(entry, dict) else None
            if timer is None or timer.deadline < now - RESTORE_MAX_OVERDUE_SEC:
                continue
            if len(self.timers) < self.max_active:
                self.timers[timer.id] = timer
                restored += 1
        ids = [t.id for t in self.timers.values()]
        try:
            next_id = int(data.get("next_id") or 1)
        except (TypeError, ValueError):
            next_id = 1
        self._next_id = max([next_id] + [i + 1 for i in ids])
        if restored:
            log.info("Restored %d timer(s) from the last run", restored)
