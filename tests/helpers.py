# -*- coding: utf-8 -*-
"""Small helpers shared by the tests."""

from __future__ import absolute_import, division, print_function, unicode_literals

import os
import time
import io
from dornix_dashboard.core.compat import makedirs, to_text


def wait_for(predicate, timeout=2.0):
    """Drain the Tk-thread queue until predicate() is true."""
    from dornix_dashboard.core import mainthread

    deadline = time.time() + timeout
    while time.time() < deadline:
        mainthread.drain()
        if predicate():
            return True
        time.sleep(0.01)
    mainthread.drain()
    return predicate()


def touch(base, relative, content=""):
    path = os.path.join(to_text(base), relative)
    makedirs(os.path.dirname(path))
    with io.open(path, "w", encoding="utf-8") as handle:
        handle.write(content)
    return path


class Scheduler(object):
    """Stands in for the Tk root's after()/after_cancel(): jobs are kept
    and run only when the test calls run()."""

    def __init__(self):
        self.jobs = []
        self._next = 0

    def after(self, ms, callback, *args):
        self._next += 1
        self.jobs.append((self._next, ms, callback, args))
        return self._next

    def after_cancel(self, job):
        self.jobs = [entry for entry in self.jobs if entry[0] != job]

    def run(self):
        jobs, self.jobs = self.jobs, []
        for _job, _ms, callback, args in jobs:
            callback(*args)
        return len(jobs)


class FakeEngine(object):
    """The bits of AudioEngine the alarm and sleep timer use."""

    SOURCE_NONE = None
    SOURCE_RADIO = "radio"
    SOURCE_MUSIC = "music"

    def __init__(self, volume=55, available=True, radio_ok=True):
        self.volume = volume
        self.available = available
        self.radio_ok = radio_ok
        self.source = None
        self.played = []
        self.stopped = 0
        self.position = 0.0

    def get_position(self):
        self.position += 1.0
        return self.position, 0.0

    def is_available(self):
        return self.available

    def get_volume(self):
        return self.volume

    def intended_volume(self):
        return self.volume

    def set_volume(self, value):
        self.volume = value

    def play_radio(self, url, name, volume=None):
        self.played.append((url, name, volume))
        if not self.radio_ok:
            return False
        self.source = self.SOURCE_RADIO
        if volume is not None:
            self.volume = volume
        return True

    def is_active(self):
        return self.source is not None

    def stop(self):
        self.stopped += 1
        self.source = None


class FakeSfx(object):
    def __init__(self):
        self.calls = []

    def play_file(self, path):
        self.calls.append(("file", path))

    def play_alarm(self, **kwargs):
        self.calls.append(("alarm", kwargs))


class Namespace(object):
    """types.SimpleNamespace, which Python 2 does not have."""

    def __init__(self, **values):
        self.__dict__.update(values)
