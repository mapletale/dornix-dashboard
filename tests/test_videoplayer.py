# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

import pytest

from dornix_dashboard.core import mainthread


class FakeRoot(object):
    """Just enough of a Tk root for VideoController."""

    def __init__(self):
        self.jobs = []

    def after(self, _ms, fn=None, *args):
        self.jobs.append((fn, args))
        return len(self.jobs)

    def after_cancel(self, _job):
        pass

    def winfo_id(self):
        return 1

    def __getattr__(self, _name):
        return lambda *a, **k: None


@pytest.fixture
def controller(sandbox):
    from dornix_dashboard.core.videoplayer import VideoController

    return VideoController(FakeRoot())


def test_stop_while_paused_reports_position(controller):
    got = []
    controller.play("/v/x.mkv", start_time=30, on_finished=lambda *a: got.append(a))
    controller.player.time = 40000
    controller.toggle_pause()
    assert controller.is_active() and controller.is_paused()
    assert controller.stop_by_user()
    elapsed, natural_end, _duration = got[-1]
    assert natural_end is False and abs(elapsed - 40) < 0.01


def test_natural_end_is_flagged(controller):
    got = []
    controller.play("/v/y.mkv", on_finished=lambda e, n, d: got.append(n))
    controller.player.em.fire("end")
    mainthread.drain()
    assert got == [True]


def test_internal_stop_does_not_call_back(controller):
    got = []
    controller.play("/v/z.mkv", on_finished=lambda *a: got.append(a))
    controller.player.em.fire("stopped")
    controller.stop()
    mainthread.drain()
    assert got == []
