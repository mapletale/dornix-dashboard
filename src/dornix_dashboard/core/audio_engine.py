# -*- coding: utf-8 -*-
"""Music, radio and announcement playback through libvlc.

One player instance serves all three: they are mutually exclusive anyway,
and sharing it makes two simultaneous sources structurally impossible.

libvlc events arrive on libvlc's own thread. They are only posted to the
Tk thread (core.mainthread); the old version ran the end-of-track handler
right there, and the announcement player started the next file from it -
calling player.stop() from inside a libvlc callback, which deadlocks.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import threading
import time

from dornix_dashboard import config
from dornix_dashboard.core import mainthread
from dornix_dashboard.core.i18n import _
from dornix_dashboard.core.utils import get_logger
from dornix_dashboard.core.vlc_support import HAS_VLC, release_media, vlc
from dornix_dashboard.core.volume import VolumeGuard, clamp

log = get_logger("AudioEngine")

RADIO_RECONNECT_ATTEMPTS = getattr(config, "RADIO_RECONNECT_ATTEMPTS", 3)
RADIO_RECONNECT_DELAY_SEC = getattr(config, "RADIO_RECONNECT_DELAY_SEC", 4)


class AudioEngine(object):
    SOURCE_NONE = None
    SOURCE_MUSIC = "music"
    SOURCE_RADIO = "radio"

    def __init__(self, on_source_change=None):
        # Listeners are told (source, owner, title) whenever what is playing
        # changes, including to nothing. "owner" tells music apart from
        # announcements, which both play files.
        self._listeners = []
        if on_source_change:
            self._listeners.append(on_source_change)

        self.instance = None
        self.player = None
        self.source = self.SOURCE_NONE
        self.owner = None
        self.current_path = None
        self.current_title = None
        self.status = ""  # e.g. "Reconnecting..." for the radio
        # What the station says is on air ("Artist - Song"), if it says.
        self.stream_title = ""
        # Why playback last ended by itself: a file that would not play,
        # a station lost for good. A stop asked for sets neither.
        self.last_failed = False
        self.stream_lost = False
        # (elapsed, total) seconds of the file that ended last.
        self.last_end = (0.0, 0.0)

        self._on_finished = None
        self._generation = 0
        self._reconnects = 0
        self._last_loss = 0.0
        self._paused = False
        # The level this player should have; see core/volume.py.
        self.volume = VolumeGuard(None, self._later)

        if HAS_VLC:
            try:
                args = list(list(config.VLC_INSTANCE_ARGS)) + ['--no-video']
                self.instance = vlc.Instance(*args)
                self.player = self.instance.media_player_new()
                self.volume.player = self.player
                events = self.player.event_manager()
                events.event_attach(vlc.EventType.MediaPlayerEndReached, self._on_end_reached)
                events.event_attach(vlc.EventType.MediaPlayerEncounteredError, self._on_error)
                log.info("Audio engine ready")
            except Exception:
                log.exception("Could not initialise audio engine")
                self.instance = self.player = None

    def add_listener(self, callback):
        if callback not in self._listeners:
            self._listeners.append(callback)

    def is_available(self):
        return HAS_VLC and self.player is not None

    # -- starting ----------------------------------------------------------

    def play_music(
        self, path, title=None, on_finished=None, volume=None, owner="music", start_time=0
    ):
        """on_finished() runs on the Tk thread when the file ends.

        start_time (seconds) continues a file part-way through.
        """
        if not self.is_available():
            return False
        return self._play(
            path, self.SOURCE_MUSIC, owner, title or path, on_finished, volume, start_time
        )

    def play_radio(self, url=None, label=None, volume=None):
        if not self.is_available():
            return False
        url = url or config.RADIO_URL
        self._reconnects = 0
        return self._play(
            url, self.SOURCE_RADIO, "radio", label or config.RADIO_LABEL, None, volume
        )

    def _play(self, path, source, owner, title, on_finished, volume, start_time=0):
        previous = self.source
        # Silent stop: a change of source is not the end of playback, and
        # reporting an intermediate "nothing" makes the buttons flicker.
        self.stop(notify=False)

        # A network stream does not stop the instant it is asked to; new
        # media handed over while it winds down is dropped. Only streams
        # need the wait, so switching tracks stays instant.
        if previous == self.SOURCE_RADIO:
            self._await_stop()

        self._generation += 1
        self._on_finished = on_finished
        self.source = source
        self.owner = owner
        self.current_path = path
        self.current_title = title
        self.status = ""
        self.stream_title = ""
        self._paused = False
        self.last_failed = False
        self.stream_lost = False
        try:
            media = self.instance.media_new(path)
            if start_time and start_time > 0:
                # Applied by libvlc as it opens the file: a seek issued
                # right after play() is ignored until the file is open.
                media.add_option(":start-time=%.1f" % float(start_time))
            self.player.set_media(media)
            release_media(media)
            if volume is not None:
                self.volume.target = clamp(volume)
            self.player.play()
            self.volume.started()
        except Exception:
            log.exception("Playback failed: %r", path)
            self._clear()
            self._notify()
            return False
        self._notify()
        return True

    # States that mean the player is still busy with the previous media.
    # Looked up by name because the bindings differ between versions.
    BUSY_STATE_NAMES = ("Opening", "Buffering", "Playing", "Stopping")

    def _busy_states(self):
        states = []
        for name in self.BUSY_STATE_NAMES:
            state = getattr(vlc.State, name, None)
            if state is not None:
                states.append(state)
        return states

    def _await_stop(self):
        """Wait for libvlc to finish with the previous stream, briefly."""
        busy = self._busy_states()
        if not busy:
            return
        deadline = time.time() + config.AUDIO_STOP_TIMEOUT_SEC
        while time.time() < deadline:
            try:
                if self.player.get_state() not in busy:
                    return
            except Exception:
                return
            time.sleep(0.02)
        log.warning("Player still busy after %ss; starting anyway", config.AUDIO_STOP_TIMEOUT_SEC)

    # -- stopping and control ----------------------------------------------

    def _clear(self):
        self._generation += 1
        self.volume.stopped()
        self._on_finished = None
        self.source = self.SOURCE_NONE
        self.owner = None
        self.current_path = None
        self.current_title = None
        self.status = ""
        self.stream_title = ""
        self._paused = False

    def stop(self, notify=True):
        if not self.is_available():
            return
        was_active = self.source is not self.SOURCE_NONE
        self._clear()
        try:
            self.player.stop()
        except Exception:
            pass
        if notify and was_active:
            self._notify()

    def _notify(self):
        for listener in list(self._listeners):
            try:
                listener(self.source, self.owner, self.current_title)
            except Exception:
                log.exception("Source-change listener raised")

    def toggle_pause(self):
        """Pause or resume. Returns True when now paused."""
        if not (self.is_available() and self.is_active()):
            return False
        try:
            if self.source == self.SOURCE_RADIO:
                # Pausing a live stream only buffers it; stop/start is what
                # a listener expects. It also ends a pending reconnect.
                self.status = ""
                if self._paused:
                    self.player.play()
                    self.volume.started()
                else:
                    self.player.stop()
            else:
                self.player.pause()
            self._paused = not self._paused
        except Exception:
            log.exception("Pause toggle failed")
        # Screens show play or pause from this, whoever pressed the key.
        self._notify()
        return self._paused

    def is_paused(self):
        return self.is_active() and self._paused

    def is_playing(self):
        if not self.is_available():
            return False
        try:
            return bool(self.player.is_playing())
        except Exception:
            return False

    def is_active(self):
        return self.source is not self.SOURCE_NONE

    def get_position(self):
        """Return (elapsed, total) in seconds; total is 0 for streams."""
        if not self.is_available():
            return 0.0, 0.0
        try:
            elapsed = max(0, self.player.get_time()) / 1000.0
            total = max(0, self.player.get_length()) / 1000.0
            return elapsed, total
        except Exception:
            return 0.0, 0.0

    def seek_relative(self, delta_sec):
        if not (self.is_available() and self.source == self.SOURCE_MUSIC):
            return
        try:
            elapsed, total = self.get_position()
            target = max(0, elapsed + delta_sec)
            if total and target > total - 1:
                target = max(0, total - 1)
            self.player.set_time(int(target * 1000))
        except Exception:
            log.exception("Seek failed")

    @property
    def volume_target(self):
        """The level playback is kept at (0-100)."""
        return self.volume.target

    def intended_volume(self):
        """The level playback should be at (what a fade starts from)."""
        return self.volume.target

    def get_volume(self):
        """libvlc's own volume (0-100) for this player, or None."""
        if not self.is_available():
            return None
        return self.volume.reported()

    def poll_stream_title(self):
        """Read the station's "now playing" text. True when it changed.

        Internet radio sends the current song in its stream (ICY
        metadata); libvlc exposes it as the media's NowPlaying field. Read
        on a timer rather than through an event: the event is missing
        from some libvlc builds, the field is not.
        """
        if self.source != self.SOURCE_RADIO or not self.is_available():
            return False
        title = ""
        try:
            media = self.player.get_media()
            meta = getattr(getattr(vlc, "Meta", None), "NowPlaying", None)
            if media is not None and meta is not None:
                title = media.get_meta(meta) or ""
            release_media(media)
        except Exception:
            title = ""
        if isinstance(title, bytes):
            title = title.decode("utf-8", "replace")
        title = " ".join(title.split())[:200]
        if title == self.stream_title:
            return False
        self.stream_title = title
        self._notify()
        return True

    def set_volume(self, volume):
        """Set the level now and for every later start."""
        self.volume.set(volume)

    @staticmethod
    def _later(delay, callback, *args):
        """callback(*args) on the Tk thread after `delay` seconds."""
        timer = threading.Timer(delay, lambda: mainthread.post(callback, *args))
        timer.daemon = True
        timer.start()

    def shutdown(self):
        self.stop(notify=False)

    # -- libvlc events: libvlc thread, post only ---------------------------

    def _on_end_reached(self, _event):
        mainthread.post(self._handle_end, self._generation, False)

    def _on_error(self, _event):
        mainthread.post(self._handle_end, self._generation, True)

    # -- Tk thread ---------------------------------------------------------

    def _handle_end(self, generation, error):
        if generation != self._generation or not self.is_active():
            return

        if self.source == self.SOURCE_RADIO:
            self._stream_lost(error)
            return

        # libVLC reports "end reached", not an error, for a file it could
        # not open or understand; such a file has neither time nor length.
        self.last_end = self.get_position()
        self.last_failed = bool(error) or self.last_end == (0.0, 0.0)
        if self.last_failed:
            log.error("Could not play %r", self.current_path)
        callback = self._on_finished
        self._on_finished = None
        if callback:
            try:
                callback()
                return
            except Exception:
                log.exception("End-of-track handler raised")
        # Nobody queued anything after this file.
        self.stop()

    def _stream_lost(self, error):
        """A radio stream ended: the network dropped or the station hung up.

        The old version left "ON AIR" lit over silence. Now it retries a
        few times, then reports that it stopped.
        """
        now = time.time()
        if now - self._last_loss > 120:
            # The previous drop was long ago: this is a new outage.
            self._reconnects = 0
        self._last_loss = now
        if self._reconnects < RADIO_RECONNECT_ATTEMPTS:
            self._reconnects += 1
            self.status = _("Reconnecting ({n}/{total})...").format(
                n=self._reconnects, total=RADIO_RECONNECT_ATTEMPTS
            )
            log.warning(
                "Radio stream lost; reconnect %d of %d", self._reconnects, RADIO_RECONNECT_ATTEMPTS
            )
            self._notify()
            generation = self._generation
            timer = threading.Timer(
                RADIO_RECONNECT_DELAY_SEC, lambda: mainthread.post(self._reconnect, generation)
            )
            timer.daemon = True
            timer.start()
            return

        log.error("Radio stream lost; giving up after %d attempts", RADIO_RECONNECT_ATTEMPTS)
        self.stream_lost = True
        self.stop()

    def _reconnect(self, generation):
        if generation != self._generation or self.source != self.SOURCE_RADIO:
            return
        if self._paused or not self.status:
            return  # paused, or paused and started again, in the meantime
        try:
            media = self.instance.media_new(self.current_path)
            self.player.set_media(media)
            release_media(media)
            self.player.play()
            self.volume.started()
            self.status = ""
            self._notify()
        except Exception:
            log.exception("Reconnect failed")
            self._stream_lost(True)
