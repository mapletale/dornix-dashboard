# -*- coding: utf-8 -*-
"""Minimal stand-in for python-vlc: records calls, fires events on demand."""

from __future__ import absolute_import, division, print_function, unicode_literals


class _S(object):
    def __init__(self, n):
        self.n = n

    def __repr__(self):
        return self.n


class State(object):
    NothingSpecial = _S("NothingSpecial")
    Opening = _S("Opening")
    Buffering = _S("Buffering")
    Playing = _S("Playing")
    Paused = _S("Paused")
    Stopped = _S("Stopped")
    Ended = _S("Ended")
    Error = _S("Error")


class EventType(object):
    MediaPlayerEndReached = "end"
    MediaPlayerStopped = "stopped"
    MediaPlayerEncounteredError = "error"


class _EM(object):
    def __init__(self):
        self.h = {}

    def event_attach(self, t, cb):
        self.h[t] = cb

    def fire(self, t):
        self.h[t](None)


class Media(object):
    def __init__(self, p):
        self.p = p

    def add_option(self, option):
        self.options = list(getattr(self, 'options', [])) + [option]

    def get_meta(self, key):
        return None

    def release(self):
        self.released = getattr(self, "released", 0) + 1

    def get_duration(self):
        return 100000


class Player(object):
    def __init__(self):
        self.em = _EM()
        self.state = State.NothingSpecial
        self.media = None
        self.time = 0
        self.length = 100000
        self.volume = 50
        self.log = []

    def event_manager(self):
        return self.em

    def set_media(self, m):
        self.media = m
        self.log.append(("media", m.p))

    def play(self):
        self.state = State.Playing
        self.log.append("play")
        return 0

    def stop(self):
        self.state = State.Stopped
        self.log.append("stop")

    def pause(self):
        self.state = State.Paused if self.state is State.Playing else State.Playing

    def is_playing(self):
        return self.state is State.Playing

    def get_state(self):
        return self.state

    def get_time(self):
        return self.time

    def set_time(self, t):
        self.time = t

    def get_length(self):
        return self.length

    def audio_set_volume(self, v):
        self.volume = v

    def audio_get_volume(self):
        return self.volume

    def audio_set_mute(self, muted):
        self.muted = bool(muted)

    def audio_get_mute(self):
        return getattr(self, "muted", False)

    def set_fullscreen(self, f):
        pass

    def set_xwindow(self, *a):
        pass

    def get_media(self):
        return self.media

    def __getattr__(self, name):
        return lambda *a, **k: None


class Instance(object):
    def __init__(self, *a):
        pass

    def media_player_new(self):
        return Player()

    def media_new(self, p):
        return Media(p)
