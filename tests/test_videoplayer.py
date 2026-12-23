import pytest

from dornix_dashboard.core import mainthread


class FakeRoot:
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


class FakeWindow:
    """A toplevel whose window manager never lets a film on top."""

    def __init__(self):
        self.fullscreen = True
        self.focused = True
        self.refusals = 0
        self.jobs = []

    def after(self, _ms, fn, *args):
        self.jobs.append((fn, args))

    def bind(self, *_args, **_kwargs):
        pass

    def update_idletasks(self):
        pass

    def focus_get(self):
        return self if self.focused else None

    def attributes(self, _name, value=None):
        if value is None:
            return self.fullscreen
        if value and self.refusals:
            self.refusals -= 1
            return
        self.fullscreen = value


class Obscured:
    state = "VisibilityFullyObscured"

    def __init__(self, widget):
        self.widget = widget


def run_stage_check(controller):
    controller.player.has_vout = lambda: 1
    controller._check_stage(controller._generation, 5)


@pytest.fixture
def staged(controller):
    from dornix_dashboard.ui.film_stage import FilmStage

    controller.stage = FilmStage(FakeWindow())
    return controller


def test_a_film_behind_the_dashboard_is_brought_out(staged):
    got = []
    window = staged.stage.window
    staged.play("/v/a.mkv", on_finished=lambda *a: got.append(a), media_options=[":x"])
    assert window.fullscreen
    generation = staged._generation
    run_stage_check(staged)
    # Opened again with the same settings, and nobody was told it ended.
    assert not window.fullscreen and staged._generation != generation
    assert staged.is_active() and staged._media_options == [":x"] and got == []
    staged.stop_by_user()
    assert window.fullscreen and len(got) == 1
    # The next film finds the place free at once, also after a restart.
    from dornix_dashboard.ui.film_stage import FilmStage

    staged.stage = FilmStage(window)
    staged.play("/v/b.mkv")
    assert not window.fullscreen
    staged.stop()
    assert window.fullscreen


def test_a_film_on_top_is_left_alone(staged):
    stage = staged.stage
    staged.play("/v/a.mkv")
    generation = staged._generation
    stage.window.focused = False
    run_stage_check(staged)
    stage.window.focused = True
    stage._on_visibility(Obscured("a widget inside"))
    assert stage.hides_film()
    stage._on_visibility(Obscured(stage.window))
    run_stage_check(staged)
    assert stage.window.fullscreen and not stage.needed and staged._generation == generation


def test_fullscreen_is_asked_for_until_granted(staged):
    # The window of the film is still closing when the film is over.
    window = staged.stage.window
    staged.stage.needed = True
    staged.play("/v/a.mkv")
    window.refusals = 2
    staged.stop()
    assert not window.fullscreen
    while window.jobs:
        fn, args = window.jobs.pop(0)
        fn(*args)
    assert window.fullscreen and window.refusals == 0


def test_fullscreen_taken_by_the_window_manager_is_taken_back(staged):
    # i3 4.2 and newer: the film gets fullscreen, the dashboard loses it.
    window = staged.stage.window
    staged.play("/v/a.mkv")
    window.fullscreen = False
    staged.stop()
    assert window.fullscreen
    # The next film is not disturbed by what is still asked for the last.
    staged.play("/v/b.mkv")
    window.fullscreen = False
    while window.jobs:
        fn, args = window.jobs.pop(0)
        fn(*args)
    assert not window.fullscreen


def test_a_film_from_a_server_can_break_off_too(controller):
    _elapsed, natural_end, _duration = finished(controller, "http://nas/film", 40)
    assert natural_end is False and controller.interrupted
