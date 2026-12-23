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
    controller.player.time = 99000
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


def finished(controller, path, position, **kwargs):
    """Play, let libVLC report "end reached" at a position, and return
    what the screen was told."""
    got = []
    controller.play(path, on_finished=lambda *a: got.append(a), **kwargs)
    if position is not None:
        controller._seek_target = None
        controller.player.time = position * 1000
    controller.player.em.fire("end")
    mainthread.drain()
    return got[-1]


def test_a_film_that_breaks_off_is_not_an_end(controller):
    # A share that went away: libVLC says "end reached" in the middle.
    elapsed, natural_end, _duration = finished(controller, "/v/a.mkv", 40)
    assert (elapsed, natural_end) == (40, False)
    assert controller.interrupted and not controller.last_failed


def test_a_file_that_never_opened_is_not_an_end(controller):
    controller.player.length = 0
    import vlc

    original = vlc.Media.get_duration
    vlc.Media.get_duration = lambda self: 0
    try:
        elapsed, natural_end, _duration = finished(controller, "/v/a.mkv", None, start_time=50)
    finally:
        vlc.Media.get_duration = original
    assert (elapsed, natural_end) == (0, False)
    assert controller.last_failed


def test_an_inexact_duration_still_ends(controller, tmp_path):
    complete = tmp_path / "b.avi"
    complete.write_bytes(b"x" * 10)
    # 80 of 100 seconds: believed only while the whole file is there.
    assert finished(controller, str(complete), 80)[1] is True
    assert finished(controller, str(tmp_path / "gone.avi"), 70)[1] is False


def test_resume_waits_for_a_slow_disk(controller):
    import vlc

    controller.play("/v/slow.mkv", start_time=3000)
    controller.player.state = vlc.State.Opening
    for _try in range(50):
        controller._try_seek(controller._generation)
    assert controller.player.time == 0
    controller.player.state = vlc.State.Playing
    controller._try_seek(controller._generation)
    assert controller.player.time == 3000000


def test_stopping_before_the_resume_keeps_the_place(controller):
    got = []
    controller.play("/v/slow.mkv", start_time=3000, on_finished=lambda *a: got.append(a))
    controller.stop_by_user()
    assert got[0][0] == 3000


def test_media_objects_are_given_back(controller):
    controller.play("/v/x.mkv")
    assert controller.player.media.released == 1
