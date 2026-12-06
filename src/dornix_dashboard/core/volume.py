# -*- coding: utf-8 -*-
"""Keeping a libVLC player at the volume the dashboard wants.

Both players (music/radio and films) use one VolumeGuard each; nothing
else touches libVLC's volume or mute.

Why a plain audio_set_volume() is not enough:

* libVLC 3 takes a volume only once the audio output exists, a moment
  after play(). Before that audio_get_volume() returns -1 and a volume set
  is lost.
* libVLC 2.0 takes a volume at any time, but when the audio output opens,
  the sound server (PulseAudio's stream-restore) hands it the level and the
  mute state it remembered from the last run, and those replace ours. A
  sleep-timer fade that ended near 0 then silences every later start,
  whatever the system volume.

So after every start the guard checks the player for a few seconds and,
whenever libVLC reports a different level or "muted", sets the wanted
level again and unmutes. Changing the level (keys, sleep timer, alarm)
only changes what the guard wants, so nothing fights it.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import time

from dornix_dashboard.core.utils import get_logger, player_volume

log = get_logger("Volume")

CHECK_SEC = 0.15  # how often the guard looks after a start
SETTLE_SEC = 3.0  # how long it keeps looking once playback is under way
GIVE_UP_SEC = 30.0  # longest watch for one start (a stream slow to open)


def clamp(volume):
    return int(max(0, min(100, int(volume))))


class VolumeGuard(object):
    """The wanted volume of one libVLC player, kept on it after each start.

    schedule(seconds, callback) must run callback on the Tk thread later.
    """

    def __init__(self, player, schedule, target=None, clock=time.time):
        self.player = player
        self._schedule = schedule
        self._clock = clock
        self.target = player_volume() if target is None else clamp(target)
        self._watch = 0  # bumped by started()/stopped(): ends older watches

    # -- what the rest of the dashboard calls -------------------------------

    def set(self, volume):
        """Make `volume` (0-100) the player's level, now and on later starts."""
        self.target = clamp(volume)
        self._push()
        return self.target

    def change(self, delta):
        """Step the level by delta; returns the new level."""
        return self.set(self.target + delta)

    def started(self):
        """Call right after player.play(): watch the new audio output."""
        self._watch += 1
        self._push()
        self._check(self._watch, self._clock(), None)

    def stopped(self):
        self._watch += 1

    def reported(self):
        """libVLC's own level (0-100), or None while it has no audio output."""
        try:
            volume = self.player.audio_get_volume()
        except Exception:
            return None
        return volume if volume is not None and volume >= 0 else None

    # -- internals ----------------------------------------------------------

    def _push(self):
        if self.player is None:
            return
        try:
            self.player.audio_set_volume(self.target)
            self.player.audio_set_mute(False)
        except Exception:
            log.debug("Volume not applied", exc_info=True)

    def _wrong(self):
        """True when libVLC has an output whose level or mute is not ours."""
        volume = self.reported()
        if volume is None:
            return False
        try:
            muted = self.player.audio_get_mute()
        except Exception:
            muted = 0
        # libVLC rounds through its own scale: allow one step either way.
        return abs(volume - self.target) > 1 or muted is True or muted == 1

    def _check(self, watch, started_at, playing_since):
        if watch != self._watch or self.player is None:
            return
        if self._wrong():
            log.info("Player volume was %s; setting %s%%", self.reported(), self.target)
            self._push()
        now = self._clock()
        try:
            playing = bool(self.player.is_playing())
        except Exception:
            playing = False
        if playing and playing_since is None:
            playing_since = now
        if playing_since is not None and now - playing_since >= SETTLE_SEC:
            return
        if now - started_at >= GIVE_UP_SEC:
            return
        self._schedule(CHECK_SEC, lambda: self._check(watch, started_at, playing_since))
