"""Calendar events from iCalendar (.ics) feeds, for the news screen.

Any calendar that can publish an .ics address works: Google ("secret
address in iCal format"), Nextcloud, Outlook/Microsoft 365, iCloud
(public calendar link), Fastmail... A local .ics file works too.

Needs the icalendar package; repeating events also need
recurring-ical-events (pip install ".[calendar]"). Without them the
calendar column simply does not appear and the System screen says why.

The provider is pluggable like the weather: a plugin can register another
"calendar" provider (say, CalDAV) with the same fetch() method.
"""

from __future__ import annotations

import datetime
import os
import threading
import time

from dornix_dashboard import config
from dornix_dashboard.core import plugins
from dornix_dashboard.core.utils import get_logger
from dornix_dashboard.services.network import fetch_url, redact

log = get_logger("Calendar")

try:
    import icalendar
except ImportError:  # optional
    icalendar = None
try:
    import recurring_ical_events
except ImportError:  # optional
    recurring_ical_events = None

RETRY_AFTER_FAILURE_SEC = 120


def available() -> bool:
    return icalendar is not None


def _local(value):
    """A datetime or date from icalendar -> (naive local datetime, all_day)."""
    if isinstance(value, datetime.datetime):
        if value.tzinfo is not None:
            value = value.astimezone().replace(tzinfo=None)
        return value, False
    if isinstance(value, datetime.date):
        return datetime.datetime(value.year, value.month, value.day), True
    return None, False


def _overlaps(begin, finish, start, end) -> bool:
    """Does an event overlap [start, end)? A zero-length event counts at its moment."""
    if begin >= end:
        return False
    return finish > start or (finish == begin and begin >= start)


def _readable(component):
    """Whether the dates of a calendar entry make sense."""
    if component.name != "VEVENT":
        return True
    try:
        _event(component)
        return True
    except Exception as exc:
        log.info("Skipping a calendar entry: %s", exc)
        return False


def _event(component):
    """A VEVENT as a dict, or None when there is nothing to show."""
    if str(component.get("STATUS", "")).upper() == "CANCELLED":
        return None
    begin, all_day = _local(component.decoded("DTSTART", None))
    if begin is None:
        return None
    finish = begin
    if component.get("DTEND") is not None:
        finish = _local(component.decoded("DTEND"))[0] or begin
    elif component.get("DURATION") is not None:
        finish = begin + component.decoded("DURATION")
    if all_day and finish <= begin:
        # No end, or (some programs) the same day as the end: that whole day.
        finish = begin + datetime.timedelta(days=1)
    return {
        "start": begin,
        "end": max(begin, finish),
        "all_day": all_day,
        "title": str(component.get("SUMMARY", "") or "").strip(),
        "location": str(component.get("LOCATION", "") or "").strip(),
    }


def parse_events(data: bytes, start: datetime.datetime, end: datetime.datetime, name=""):
    """Events of one .ics document that overlap [start, end), sorted."""
    calendar = icalendar.Calendar.from_ical(data)
    # One malformed entry must not hide the rest of the calendar.
    calendar.subcomponents = [part for part in calendar.subcomponents if _readable(part)]
    if recurring_ical_events is not None:
        components = recurring_ical_events.of(calendar).between(start, end)
    else:
        components = [
            component
            for component in calendar.walk("VEVENT")
            # Without the library a repeating event would show only its
            # first date, which is wrong rather than incomplete.
            if not component.get("RRULE")
        ]
    events = []
    for component in components:
        if component.name != "VEVENT":
            continue
        event = _event(component)
        if event and _overlaps(event["start"], event["end"], start, end):
            event["calendar"] = name
            events.append(event)
    events.sort(key=lambda event: (event["start"], not event["all_day"], event["title"]))
    return events


class IcsCalendar:
    """The built-in provider: a list of .ics addresses or files."""

    name = "ics"
    title = "iCalendar (.ics)"

    def __init__(self, sources):
        self.sources = list(sources)

    @classmethod
    def from_config(cls, settings=config):
        sources = [s for s in (getattr(settings, "CALENDAR_URLS", None) or []) if s]
        if not sources:
            return None
        if not available():
            log.warning("CALENDAR_URLS is set but the icalendar package is not installed")
            return None
        return cls(sources)

    @staticmethod
    def _read(source):
        if source.lower().startswith("webcal://"):
            source = "https://" + source[len("webcal://") :]
        if "://" not in source:
            path = os.path.expanduser(source)
            with open(path, "rb") as handle:
                return handle.read()
        data = fetch_url(source, timeout=20)
        if data is None:
            raise OSError("no answer from %s" % redact(source))
        return data

    def fetch(self, start, end):
        events, failures = [], []
        for source in self.sources:
            try:
                events.extend(parse_events(self._read(source), start, end))
            except Exception as exc:
                log.warning("Calendar %s failed: %s", redact(source), exc)
                failures.append(source)
        if failures and len(failures) == len(self.sources):
            raise OSError("no calendar could be read")
        events.sort(key=lambda event: (event["start"], not event["all_day"], event["title"]))
        return events


plugins.register("calendar", IcsCalendar)


def choose_provider(settings=config):
    for provider in plugins.available("calendar"):
        try:
            instance = provider.from_config(settings)
        except Exception:
            log.exception("Calendar provider %s could not be set up", provider.name)
            continue
        if instance is not None:
            return instance
    return None


def _setting(name, default):
    """A whole number from the settings; the default for anything else."""
    try:
        return int(getattr(config, name, default) or default)
    except (TypeError, ValueError, OverflowError):
        return default


class CalendarWorker:
    """Refreshes the events in the background; listeners run on that thread."""

    def __init__(self, provider=None, start_thread=True):
        self.provider = provider if provider is not None else choose_provider()
        self.events = []
        self.updated_at = None
        self.error = None
        self._listeners = []
        self._stop = threading.Event()
        if self.provider is not None and start_thread:
            thread = threading.Thread(target=self._loop, name="Calendar")
            thread.daemon = True
            thread.start()

    @property
    def enabled(self):
        return self.provider is not None

    def add_listener(self, callback):
        self._listeners.append(callback)

    def window(self, now=None):
        now = now or datetime.datetime.now()
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        days = max(1, _setting("CALENDAR_DAYS", 7))
        return start, start + datetime.timedelta(days=days)

    def update_once(self):
        start, end = self.window()
        try:
            self.events = self.provider.fetch(start, end)
            self.error = None
            self.updated_at = time.time()
        except Exception as exc:
            self.error = str(exc)
            log.warning("Calendar update failed: %s", exc)
            return False
        for callback in list(self._listeners):
            try:
                callback()
            except Exception:
                log.exception("Calendar listener raised")
        return True

    def upcoming(self, now=None, limit=None):
        """Events not yet over, soonest first."""
        now = now or datetime.datetime.now()
        limit = limit or _setting("CALENDAR_MAX_EVENTS", 12)
        current = [
            event
            for event in self.events
            if event["end"] > now or (event["end"] == event["start"] and event["start"] >= now)
        ]
        return current[:limit]

    def _loop(self):
        while not self._stop.is_set():
            ok = self.update_once()
            minutes = max(5, _setting("CALENDAR_REFRESH_MIN", 15))
            self._stop.wait(minutes * 60 if ok else RETRY_AFTER_FAILURE_SEC)

    def shutdown(self):
        self._stop.set()
