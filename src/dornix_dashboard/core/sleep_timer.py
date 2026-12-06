# -*- coding: utf-8 -*-
"""Sleep timer: stop the music, the radio or the film after a while.

Each press of the sleep button steps through the choices (15, 30, 45, 60,
90 minutes, off). In the last half minute the sound fades out instead of
cutting off, and the volume is put back afterwards so the next start is
not silent. A film is stopped through the normal "stop" path, so its
position is saved and it resumes there.

Driven by the Tk clock (after()); nothing here runs on another thread.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import time

from dornix_dashboard import config
from dornix_dashboard.core.utils import get_logger

log = get_logger("SleepTimer")

DEFAULT_CHOICES = (15, 30, 45, 60, 90)
TICK_MS = 1000


def choices():
    values = []
    for value in getattr(config, "SLEEP_TIMER_CHOICES", None) or DEFAULT_CHOICES:
        try:
            minutes = int(value)
        except (TypeError, ValueError):
            continue
        if 1 <= minutes <= 24 * 60 and minutes not in values:
            values.append(minutes)
    return values or list(DEFAULT_CHOICES)


class SleepTimer(object):
    def __init__(self, scheduler, engine, video_player=None, clock=time.time):
        """scheduler: anything with after(ms, callback) - the Tk root."""
        self.scheduler = scheduler
        self.engine = engine
        self.video_player = video_player
        self.clock = clock
        self.fade_sec = max(0, int(getattr(config, "SLEEP_TIMER_FADE_SEC", 30)))
        self.deadline = None
        self.minutes = 0
        self._job = None
        self._volume_before_fade = None
        self._listeners = []

    def add_listener(self, callback):
        if callback not in self._listeners:
            self._listeners.append(callback)

    def _notify(self):
        for callback in list(self._listeners):
            try:
                callback()
            except Exception:
                log.exception("Sleep timer listener raised")

    # -- control ---------------------------------------------------------------

    @property
    def active(self):
        return self.deadline is not None

    def remaining(self):
        if self.deadline is None:
            return None
        return max(0, int(round(self.deadline - self.clock())))

    def set(self, minutes):
        """Start (or restart) for `minutes`; 0 switches it off."""
        self._restore_volume()
        if not minutes:
            self.cancel()
            return
        self.minutes = int(minutes)
        self.deadline = self.clock() + self.minutes * 60
        log.info("Sleep timer: %d min", self.minutes)
        self._schedule()
        self._notify()

    def cycle(self):
        """The next choice after the current one; after the last, off."""
        options = choices()
        if not self.active:
            self.set(options[0])
        elif self.minutes in options and options.index(self.minutes) + 1 < len(options):
            self.set(options[options.index(self.minutes) + 1])
        else:
            self.cancel()
        return self.minutes if self.active else 0

    def cancel(self):
        was_active = self.active
        self._restore_volume()
        self.deadline = None
        self.minutes = 0
        if self._job is not None:
            try:
                self.scheduler.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        if was_active:
            log.info("Sleep timer off")
            self._notify()

    # -- the clock -----------------------------------------------------------------

    def _schedule(self):
        if self._job is None:
            self._job = self.scheduler.after(TICK_MS, self._tick)

    def _tick(self):
        self._job = None
        if not self.active:
            return
        left = self.remaining()
        if left <= 0:
            self._finish()
            return
        if self.fade_sec and left <= self.fade_sec:
            self._fade(left)
        self._schedule()

    def _fade(self, left):
        """Lower both players' level in step with the time left.

        Only the level the players want changes (core/volume.py): the
        next start after the timer gets the remembered level back.
        """
        if self._volume_before_fade is None:
            video = getattr(self.video_player, "volume_target", None)
            self._volume_before_fade = {
                "engine": self.engine.intended_volume(),
                "video": video,
            }
        share = float(left) / self.fade_sec
        self.engine.set_volume(int(self._volume_before_fade["engine"] * share))
        if self._volume_before_fade["video"] is not None:
            self._set_video_volume(int(self._volume_before_fade["video"] * share))

    def _finish(self):
        log.info("Sleep timer: stopping playback")
        try:
            if self.video_player is not None and self.video_player.is_active():
                self.video_player.stop_by_user()
            if self.engine.is_active():
                self.engine.stop()
        finally:
            self._restore_volume()
            self.deadline = None
            self.minutes = 0
            self._notify()

    def _restore_volume(self):
        if self._volume_before_fade is None:
            return
        saved, self._volume_before_fade = self._volume_before_fade, None
        # Usually after playback has stopped: the players keep the value
        # and apply it to the next start (libvlc itself would forget it and
        # start the next track at the faded, near-silent level).
        self.engine.set_volume(saved["engine"])
        if saved["video"] is not None:
            self._set_video_volume(saved["video"])

    def _set_video_volume(self, volume):
        if self.video_player is None:
            return
        try:
            self.video_player.set_volume(volume)
        except Exception:
            log.exception("Could not set the film volume")
