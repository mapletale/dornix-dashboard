"""Kitchen timers.

Lives outside the widgets so countdowns keep running when you switch
screens, and so the status bar can show remaining time from anywhere.

A timer is started from a preset (config.TIMERS), from a custom duration or
from a recipe step, and any number can run at once - two pans of ten
minutes are two timers. Each one can be paused, given an extra minute or
stopped, and may carry a label ("Pasta") so a ringing timer says what it
is for.

Remaining time is computed from a deadline on the wall clock rather than by
counting down, so it never drifts, and the running timers are written to
DATA_DIR/timers.json on every change: a restart or a crash in the middle of
cooking does not lose them. A timer that ran out while the program was not
running rings as soon as it is back.

A finished timer stays "done" (and visible) until it is dismissed, so an
alarm that went off while nobody was in the kitchen is not lost.
"""

from __future__ import annotations

import os
import threading
import time

from dornix_dashboard import config
from dornix_dashboard.core import state
from dornix_dashboard.core.i18n import N_, _, ngettext
from dornix_dashboard.core.utils import get_logger

log = get_logger("Timers")

STATE_FILE = "timers.json"
COUNTDOWN_LEAD_SEC = 3
ALARM_REPEAT_GAP_SEC = 20
# A timer that ran out this long before the program came back is dropped
# rather than restored: nobody is waiting for last night's pasta.
RESTORE_MAX_OVERDUE_SEC = 12 * 3600
MAX_DURATION_SEC = 24 * 3600
# The clock was set, not merely adjusted, when it moves back by this much.
CLOCK_JUMP_SEC = 30

# Offered when a custom timer is started without typing a name.
DEFAULT_QUICK_LABELS = (
    N_("Pasta"),
    N_("Eggs"),
    N_("Rice"),
    N_("Oven"),
    N_("Potatoes"),
    N_("Tea"),
    N_("Laundry"),
)


def parse_preset(entry) -> tuple[int, str] | None:
    """A config.TIMERS entry -> (seconds, label), or None if unusable.

    Accepted: 10 (minutes), 1.5, (10, "Pasta"), [10, "Pasta"].
    """
    label = ""
    if isinstance(entry, (list, tuple)):
        if not entry:
            return None
        minutes = entry[0]
        if len(entry) > 1 and entry[1]:
            label = str(entry[1])
    else:
        minutes = entry
    try:
        seconds = int(round(float(minutes) * 60))
    except (TypeError, ValueError, OverflowError):
        return None
    if not 1 <= seconds <= MAX_DURATION_SEC:
        return None
    return seconds, label


def presets_from_config() -> list[tuple[int, str]]:
    presets = []
    for entry in getattr(config, "TIMERS", None) or []:
        parsed = parse_preset(entry)
        if parsed:
            presets.append(parsed)
        else:
            log.warning("Ignoring timer preset %r", entry)
    return presets


def quick_labels() -> list[str]:
    labels = getattr(config, "TIMER_QUICK_LABELS", None)
    if labels is None:
        return [_(label) for label in DEFAULT_QUICK_LABELS]
    result: list[str] = []
    for label in labels:
        text = str(label).strip()
        if text and text not in result:
            result.append(text)
    return result


def describe_duration(seconds: int) -> str:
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


class Timer:
    def __init__(self, timer_id: int, duration: int, label: str = ""):
        self.id = timer_id
        self.label = label or ""
        self.duration = int(duration)  # including any minutes added
        self.deadline: float | None = None  # while running
        self.paused_left: float | None = None  # while paused
        self.finished = False
        self.finished_at: float | None = None
        self.alarms_played = 0

    @property
    def running(self) -> bool:
        return self.deadline is not None

    @property
    def paused(self) -> bool:
        return self.paused_left is not None

    def remaining(self, now: float | None = None) -> int:
        if self.finished:
            return 0
        if self.paused_left is not None:
            return max(0, int(round(self.paused_left)))
        if self.deadline is not None:
            return max(0, int(round(self.deadline - (now or time.time()))))
        return self.duration

    def title(self) -> str:
        return self.label or describe_duration(self.duration)

    # -- persistence ------------------------------------------------------

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "duration": self.duration,
            "deadline": self.deadline,
            "paused_left": self.paused_left,
            "finished": self.finished,
            "finished_at": self.finished_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Timer | None:
        try:
            timer = cls(int(data["id"]), int(data["duration"]), str(data.get("label") or ""))
            deadline = data.get("deadline")
            paused = data.get("paused_left")
            timer.deadline = float(deadline) if deadline is not None else None
            timer.paused_left = float(paused) if paused is not None else None
            timer.finished = bool(data.get("finished"))
            finished_at = data.get("finished_at")
            timer.finished_at = float(finished_at) if finished_at is not None else None
        except (KeyError, TypeError, ValueError, OverflowError):
            return None
        if timer.deadline is not None:
            if timer.deadline != timer.deadline:  # NaN
                return None
            # Further away than the whole timer: the clock was wrong when it
            # was saved. Never leave a timer that would run for years.
            timer.deadline = min(timer.deadline, time.time() + timer.duration)
        if timer.duration <= 0 or not (timer.running or timer.paused or timer.finished):
            return None
        return timer


class TimerService:
    """Every timer, driven by one background thread.

    on_finished(snapshot) is called on the service's own thread when a
    timer runs out; the receiver marshals to Tk itself.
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
    ):
        self.sfx = sfx
        self.bus = bus
        self.presets = list(presets) if presets is not None else presets_from_config()
        self.countdown_sound = countdown_sound or config.COUNTDOWN_SOUND
        self.on_finished = on_finished
        self.persist = persist
        self.max_active = max(1, int(getattr(config, "TIMER_MAX_ACTIVE", 8)))
        self.alarm_repeats = max(1, int(getattr(config, "TIMER_ALARM_REPEATS", 3)))

        self.timers: dict[int, Timer] = {}
        self._next_id = 1
        self._lock = threading.RLock()
        self._save_lock = threading.Lock()
        self._clock_offset: float | None = None
        self._stop_event = threading.Event()
        self._countdown_fired: set[int] = set()

        if persist:
            self._restore()

        if start_thread:
            thread = threading.Thread(target=self._loop, name="Timers")
            thread.daemon = True
            thread.start()

    # -- starting and controlling ----------------------------------------

    def start(self, seconds: int, label: str = "") -> int | None:
        """Start a new timer. Returns its id, or None when none can start
        (too many running, or a duration out of range)."""
        seconds = int(seconds)
        if not 1 <= seconds <= MAX_DURATION_SEC:
            return None
        with self._lock:
            if len(self.timers) >= self.max_active:
                log.warning("Not starting a timer: %d already active", len(self.timers))
                return None
            timer = Timer(self._next_id, seconds, (label or "").strip())
            self._next_id += 1
            timer.deadline = time.time() + seconds
            self.timers[timer.id] = timer
            log.info("Timer %d started: %s", timer.id, timer.title())
        self._save()
        return timer.id

    def start_preset(self, index: int) -> int | None:
        try:
            seconds, label = self.presets[index]
        except IndexError:
            return None
        return self.start(seconds, label)

    def pause(self, timer_id: int) -> None:
        """Pause a running timer, or resume a paused one."""
        with self._lock:
            timer = self.timers.get(timer_id)
            if timer is None or timer.finished:
                return
            now = time.time()
            if timer.paused:
                timer.deadline = now + timer.paused_left
                timer.paused_left = None
            elif timer.running:
                timer.paused_left = max(0.0, timer.deadline - now)
                timer.deadline = None
            self._countdown_fired.discard(timer_id)
        self._save()

    def add_time(self, timer_id: int, seconds: int = 60) -> None:
        """More time: on a running timer, or a finished one (restarts it)."""
        with self._lock:
            timer = self.timers.get(timer_id)
            if timer is None:
                return
            now = time.time()
            if timer.finished:
                timer.finished = False
                timer.finished_at = None
                timer.alarms_played = 0
                timer.deadline = now + seconds
            elif timer.paused:
                timer.paused_left += seconds
            else:
                timer.deadline = max(timer.deadline, now) + seconds
            timer.duration = min(MAX_DURATION_SEC, timer.duration + seconds)
            self._countdown_fired.discard(timer_id)
        self._save()

    def cancel(self, timer_id: int) -> None:
        """Stop a timer, or dismiss a finished one."""
        with self._lock:
            if self.timers.pop(timer_id, None) is None:
                return
            self._countdown_fired.discard(timer_id)
        self._save()

    def dismiss_finished(self) -> None:
        with self._lock:
            for timer_id in [t.id for t in self.timers.values() if t.finished]:
                del self.timers[timer_id]
        self._save()

    def stop_all(self) -> None:
        with self._lock:
            self.timers.clear()
            self._countdown_fired.clear()
        self._save()

    # -- reading -----------------------------------------------------------

    def get(self, timer_id: int) -> dict | None:
        with self._lock:
            timer = self.timers.get(timer_id)
            return self._snapshot(timer, time.time()) if timer else None

    def get_all(self) -> list[dict]:
        """Every timer, in the order they were started."""
        with self._lock:
            now = time.time()
            return [
                self._snapshot(t, now) for t in sorted(self.timers.values(), key=lambda t: t.id)
            ]

    def get_running(self) -> list[dict]:
        """Finished ones first (they need attention), then soonest first."""
        active = self.get_all()
        active.sort(key=lambda x: (not x["finished"], x["paused"], x["remaining"]))
        return active

    def can_start(self) -> bool:
        with self._lock:
            return len(self.timers) < self.max_active

    def _snapshot(self, timer: Timer, now: float) -> dict:
        # "ringing" is the short spell after a timer ends while its alarm
        # and reminders still sound. A finished timer nobody dismissed stays
        # on screen, but it should not keep the idle screen away forever.
        ringing = timer.finished and now - (timer.finished_at or now) < (
            ALARM_REPEAT_GAP_SEC * self.alarm_repeats
        )
        return {
            "id": timer.id,
            "label": timer.label,
            "title": timer.title(),
            "remaining": timer.remaining(now),
            "total": timer.duration,
            "running": timer.running,
            "paused": timer.paused,
            "finished": timer.finished,
            "finished_at": timer.finished_at,
            "ringing": ringing,
        }

    # -- the clock ----------------------------------------------------------

    def shutdown(self) -> None:
        self._stop_event.set()
        self._save()

    def has_countdown_sound(self) -> bool:
        return bool(self.countdown_sound) and os.path.exists(self.countdown_sound)

    def tick(self, now: float | None = None) -> list[tuple[str, int]]:
        """Advance every timer. Returns the events produced (for tests)."""
        now = now or time.time()
        events = []
        changed = False
        with self._lock:
            for timer in self.timers.values():
                if timer.running:
                    left = timer.remaining(now)
                    if (
                        left <= COUNTDOWN_LEAD_SEC
                        and timer.id not in self._countdown_fired
                        and timer.duration > COUNTDOWN_LEAD_SEC
                    ):
                        self._countdown_fired.add(timer.id)
                        events.append(("countdown", timer.id))
                    if left <= 0:
                        timer.deadline = None
                        timer.finished = True
                        timer.finished_at = now
                        timer.alarms_played = 1
                        self._countdown_fired.discard(timer.id)
                        events.append(("finished", timer.id))
                        changed = True
                elif (
                    timer.finished
                    and timer.alarms_played < self.alarm_repeats
                    and now - (timer.finished_at or now)
                    >= ALARM_REPEAT_GAP_SEC * timer.alarms_played
                ):
                    # Nobody dismissed it: remind a couple of times.
                    timer.alarms_played += 1
                    events.append(("reminder", timer.id))
            snapshots = {
                timer_id: self._snapshot(self.timers[timer_id], now)
                for _kind, timer_id in events
                if timer_id in self.timers
            }

        if changed:
            self._save()
        for kind, timer_id in events:
            self._handle_event(kind, snapshots.get(timer_id))
        return events

    def _handle_event(self, kind: str, snapshot: dict | None) -> None:
        try:
            if kind == "countdown":
                if self.has_countdown_sound():
                    self.sfx.play_file(self.countdown_sound)
            elif kind == "finished":
                log.info("Timer finished: %s", snapshot and snapshot["title"])
                # The countdown file already ends with the final beep;
                # without it, synthesise one so the end is never silent.
                if not self.has_countdown_sound():
                    self.sfx.play_alarm()
                if self.bus:
                    self.bus.emit("timer.finished", timer=snapshot)
                if self.on_finished:
                    self.on_finished(snapshot)
            elif kind == "reminder":
                self.sfx.play_alarm(beeps=2)
        except Exception:
            log.exception("Timer event %s failed", kind)

    def _loop(self) -> None:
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

    def _follow_clock(self) -> None:
        """Move the deadlines along when the clock is set.

        A computer with an empty clock battery starts in the past and is
        put right by the network a minute later: timers started before that
        would all end at once, or, the other way round, run for hours more.
        A jump ahead of less than a day is taken for the computer having
        slept, and that time does count.
        """
        offset = time.time() - time.monotonic()
        previous, self._clock_offset = self._clock_offset, offset
        if previous is None:
            return
        jump = offset - previous
        if -CLOCK_JUMP_SEC < jump < MAX_DURATION_SEC:
            return
        log.warning("The clock moved by %.0f s; timers follow", jump)
        with self._lock:
            for timer in self.timers.values():
                if timer.deadline is not None:
                    timer.deadline += jump
        self._save()

    # -- persistence ----------------------------------------------------------

    def _save(self) -> None:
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

    def _restore(self) -> None:
        data = state.load(STATE_FILE, {}) or {}
        if not isinstance(data, dict):
            return
        now = time.time()
        restored = 0
        for entry in data.get("timers") or []:
            timer = Timer.from_dict(entry) if isinstance(entry, dict) else None
            if timer is None:
                continue
            if timer.running and timer.deadline < now - RESTORE_MAX_OVERDUE_SEC:
                continue
            if timer.finished and (timer.finished_at or 0) < now - RESTORE_MAX_OVERDUE_SEC:
                continue
            if timer.finished:
                # It already rang before the restart: show it, quietly.
                timer.alarms_played = self.alarm_repeats
            if len(self.timers) < self.max_active:
                self.timers[timer.id] = timer
                restored += 1
        ids = [t.id for t in self.timers.values()]
        try:
            next_id = int(data.get("next_id") or 1)
        except (TypeError, ValueError):
            next_id = 1
        self._next_id = max([next_id, *[i + 1 for i in ids]])
        if restored:
            log.info("Restored %d timer(s) from the last run", restored)


def finished_message(snapshot: dict) -> str:
    """What the status bar says when a timer ends."""
    if snapshot.get("label"):
        return _("{label} is ready").format(label=snapshot["label"])
    total = snapshot.get("total") or 0
    minutes = max(1, total // 60)
    if total % 60 == 0:
        return ngettext("{n} minute timer is done", "{n} minute timer is done", minutes).format(
            n=minutes
        )
    return _("{duration} timer is done").format(duration=describe_duration(total))
