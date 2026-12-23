import datetime

import pytest

from dornix_dashboard import config
from dornix_dashboard.services import calendar_ics
from dornix_dashboard.services.calendar_ics import CalendarWorker, IcsCalendar, parse_events
from dornix_dashboard.ui.widgets.agenda import day_heading, event_time, group_by_day

pytestmark = pytest.mark.skipif(not calendar_ics.available(), reason="icalendar not installed")

ICS = b"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//test//EN
BEGIN:VEVENT
UID:1
DTSTART:20261207T090000
DTEND:20261207T100000
SUMMARY:Dentist
LOCATION:Main street 1
END:VEVENT
BEGIN:VEVENT
UID:2
DTSTART;VALUE=DATE:20261208
DTEND;VALUE=DATE:20261210
SUMMARY:Trip
END:VEVENT
BEGIN:VEVENT
UID:3
DTSTART:20261201T180000
DURATION:PT1H
RRULE:FREQ=WEEKLY;COUNT=10
SUMMARY:Choir
END:VEVENT
BEGIN:VEVENT
UID:4
DTSTART:20261207T120000
DTEND:20261207T130000
STATUS:CANCELLED
SUMMARY:Lunch
END:VEVENT
BEGIN:VEVENT
UID:5
DTSTART:20270101T000000
SUMMARY:Far away
END:VEVENT
END:VCALENDAR
"""

START = datetime.datetime(2026, 12, 7)
END = START + datetime.timedelta(days=7)


def test_parse_window_recurrence_and_cancelled():
    events = parse_events(ICS, START, END, "Home")
    titles = [(e["title"], e["start"]) for e in events]
    assert titles == [
        ("Dentist", datetime.datetime(2026, 12, 7, 9, 0)),
        ("Trip", datetime.datetime(2026, 12, 8, 0, 0)),
        ("Choir", datetime.datetime(2026, 12, 8, 18, 0)),
    ]
    trip = next(e for e in events if e["title"] == "Trip")
    assert trip["all_day"] and trip["end"] == datetime.datetime(2026, 12, 10)
    choir = next(e for e in events if e["title"] == "Choir")
    assert choir["end"] - choir["start"] == datetime.timedelta(hours=1)
    assert events[0]["location"] == "Main street 1" and events[0]["calendar"] == "Home"


def test_provider_reads_files_and_survives_one_bad_source(tmp_path):
    good = tmp_path / "home.ics"
    good.write_bytes(ICS)
    calendar = IcsCalendar([str(good), str(tmp_path / "missing.ics")])
    assert len(calendar.fetch(START, END)) == 3
    with pytest.raises(OSError):
        IcsCalendar([str(tmp_path / "missing.ics")]).fetch(START, END)


def test_from_config(monkeypatch):
    monkeypatch.setattr(config, "CALENDAR_URLS", [], raising=False)
    assert IcsCalendar.from_config() is None
    monkeypatch.setattr(config, "CALENDAR_URLS", ["webcal://example.org/a.ics"], raising=False)
    assert IcsCalendar.from_config().sources == ["webcal://example.org/a.ics"]


def test_worker_upcoming_and_errors(tmp_path, monkeypatch):
    path = tmp_path / "home.ics"
    path.write_bytes(ICS)
    monkeypatch.setattr(config, "CALENDAR_DAYS", 7, raising=False)
    worker = CalendarWorker(IcsCalendar([str(path)]), start_thread=False)
    monkeypatch.setattr(worker, "window", lambda now=None: (START, END))
    seen = []
    worker.add_listener(lambda: seen.append(len(worker.events)))
    assert worker.update_once() and seen == [3]
    after_dentist = datetime.datetime(2026, 12, 7, 10, 30)
    assert [e["title"] for e in worker.upcoming(after_dentist)] == ["Trip", "Choir"]
    assert len(worker.upcoming(after_dentist, limit=1)) == 1
    path.unlink()
    assert not worker.update_once() and worker.error and len(worker.events) == 3


def test_agenda_grouping_and_labels():
    today = datetime.date(2026, 12, 7)
    events = parse_events(ICS, START, END)
    groups = dict(group_by_day(events, today))
    # The two-day trip appears on both of its days, not on the 10th.
    assert [e["title"] for e in groups[datetime.date(2026, 12, 9)]] == ["Trip"]
    assert datetime.date(2026, 12, 10) not in groups
    # All-day entries come first on their day.
    assert [e["title"] for e in groups[datetime.date(2026, 12, 8)]] == ["Trip", "Choir"]
    assert day_heading(today, today) == "Today"
    assert day_heading(datetime.date(2026, 12, 8), today) == "Tomorrow"
    dentist = groups[today][0]
    assert event_time(dentist, today) == "09:00"
    trip = groups[datetime.date(2026, 12, 9)][0]
    assert event_time(trip, datetime.date(2026, 12, 9)) == "all day"


def event(start, end, all_day=False, title="x"):
    return {"start": start, "end": end, "all_day": all_day, "title": title}


def test_events_crossing_midnight():
    today = datetime.date(2026, 12, 7)
    late = event(datetime.datetime(2026, 12, 7, 23, 45), datetime.datetime(2026, 12, 8, 0, 45))
    days = dict(group_by_day([late], today))
    assert list(days) == [today]  # not repeated tomorrow
    # Still going on after midnight: shown today with its end time.
    started = event(datetime.datetime(2026, 12, 6, 23, 0), datetime.datetime(2026, 12, 7, 1, 0))
    assert list(dict(group_by_day([started], today))) == [today]
    assert event_time(started, today) == "until 01:00"
    # A three-day conference is on each of its days.
    conference = event(datetime.datetime(2026, 12, 7, 9), datetime.datetime(2026, 12, 9, 17))
    groups = dict(group_by_day([conference], today))
    assert len(groups) == 3
    assert [event_time(conference, d) for d in sorted(groups)] == [
        "09:00",
        "all day",
        "until 17:00",
    ]


def test_one_malformed_entry_does_not_hide_the_others():
    bad = (
        b"BEGIN:VEVENT\nUID:9\nDTSTART:20261207T080000\nDURATION:rubbish\nSUMMARY:Bad\nEND:VEVENT\n"
    )
    data = ICS.replace(b"BEGIN:VEVENT", bad + b"BEGIN:VEVENT", 1)
    assert "Dentist" in [e["title"] for e in parse_events(data, START, END)]


def test_all_day_entry_that_ends_the_same_day_lasts_that_day():
    data = ICS.replace(b"VALUE=DATE:20261210", b"VALUE=DATE:20261208")
    trip = next(e for e in parse_events(data, START, END) if e["title"] == "Trip")
    assert trip["end"] == datetime.datetime(2026, 12, 9)


def test_wrong_numbers_in_the_settings_do_not_stop_the_updates(monkeypatch):
    monkeypatch.setattr(config, "CALENDAR_DAYS", "week", raising=False)
    start, end = CalendarWorker(provider=object(), start_thread=False).window()
    assert (end - start).days == 7
