# -*- coding: utf-8 -*-
"""Video playback through libvlc.

VLC draws its own window rather than being embedded in ours. Embedding via
set_xwindow is possible but proved fragile across window managers, and the
events we rely on work either way because the player object lives in our
process.

Threading rules, which the earlier version broke:

* libvlc event callbacks run on libvlc's own thread. They only record
  what happened and post() to the Tk thread; they never call back into
  the player (stop/play from a callback deadlocks libvlc) and never touch
  Tk directly.
* The checkpoint timer is driven by Tk's after(), not threading.Timer, so
  it cannot outlive a stop() or race with it.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import re

from dornix_dashboard import config
from dornix_dashboard.core import mainthread
from dornix_dashboard.core.i18n import _
from dornix_dashboard.core.utils import get_logger, redact_url
from dornix_dashboard.core.vlc_support import HAS_VLC, video_args, vlc
from dornix_dashboard.core.volume import VolumeGuard
from dornix_dashboard.core.compat import to_text

log = get_logger("VideoPlayer")

SEEK_INITIAL_DELAY_MS = 500
SEEK_MAX_ATTEMPTS = 8
SEEK_RETRY_DELAY_MS = 400
SEEK_TOLERANCE_SEC = 5
# Tracks are only listed once the demuxer has opened the file.
TRACKS_POLL_MS = 500
TRACKS_MAX_POLLS = 20


def preference_args():
    """libvlc options for the preferred audio / subtitle languages."""
    args = []
    for setting, option in (
        ("VIDEO_AUDIO_LANGUAGE", "--audio-language"),
        ("VIDEO_SUBTITLE_LANGUAGE", "--sub-language"),
        ("SUBTITLE_ENCODING", "--subsdec-encoding"),
    ):
        value = to_text(getattr(config, setting, "") or "").strip()
        if not value:
            continue
        if re.match(r"^[A-Za-z0-9_,.-]+$", value):
            args.append('{}={}'.format(option, value))
        else:
            log.warning("Ignoring %s=%r", setting, value)
    return args


def track_language(name):
    """The language part of a libvlc track description, lowercased.

    libvlc describes tracks as "Track 1 - [English]" or
    "Commentary - [Русский]": the bracketed tail is the language.
    """
    name = (name or "").strip()
    if name.endswith("]") and "[" in name:
        return name[name.rindex("[") + 1 : -1].strip().lower()
    return ""


def match_track(tracks, wanted):
    """The id in [(id, name)] that best matches the name `wanted`.

    An exact name wins; otherwise the same language (a different episode
    may number its tracks differently). None when nothing fits.
    """
    if not wanted:
        return None
    for track_id, name in tracks:
        if name == wanted:
            return track_id
    language = track_language(wanted)
    if language:
        for track_id, name in tracks:
            if track_language(name) == language:
                return track_id
    return None


def _states(*names):
    """vlc.State members by name; bindings differ between versions."""
    if not HAS_VLC:
        return ()
    found = []
    for name in names:
        state = getattr(vlc.State, name, None)
        if state is not None:
            found.append(state)
    return tuple(found)


class VideoController(object):
    def __init__(self, tk_root):
        # tk_root is only used for after(): every caller is on the Tk thread.
        self.tk_root = tk_root
        self.instance = None
        self.player = None

        self.current_path = None
        self._on_finished = None
        self._on_checkpoint = None
        self._checkpoint_job = None
        self._seek_target = None
        self._seek_attempts = 0
        self._finished_fired = True
        self._pending_user_stop_elapsed = None
        self._track_prefs = None
        self._on_track_change = None
        self._track_polls = 0
        # Bumped on every play()/stop(): an event that arrives late for an
        # earlier file is recognised and ignored.
        self._generation = 0
        # The level films play at; see core/volume.py.
        self.volume = VolumeGuard(None, self._later)
        # True when the last file or stream ended with a libvlc error
        # (a stream that could not be opened, or dropped): the screen says so.
        self.last_failed = False

        self._active_states = _states("Opening", "Buffering", "Playing", "Paused")

        if HAS_VLC:
            try:
                base = list(config.VLC_INSTANCE_ARGS) + list(config.VLC_VIDEO_ARGS) + list(preference_args())
                extra = video_args()
                self.instance = vlc.Instance(*(base + extra))
                if self.instance is None and extra:
                    # libVLC refuses unknown options outright; rather play
                    # without the speed-ups than not at all.
                    log.warning("libVLC refused %s; starting without them", " ".join(extra))
                    self.instance = vlc.Instance(*base)
                self.player = self.instance.media_player_new()
                self.volume.player = self.player
                events = self.player.event_manager()
                events.event_attach(vlc.EventType.MediaPlayerEndReached, self._on_end_reached)
                events.event_attach(vlc.EventType.MediaPlayerStopped, self._on_stopped)
                events.event_attach(vlc.EventType.MediaPlayerEncounteredError, self._on_error)
                log.info("libvlc ready (bindings %s)", getattr(vlc, "__version__", "?"))
            except Exception:
                log.exception("Could not initialise libvlc")
                self.instance = self.player = None

    # -- state -------------------------------------------------------------

    def is_available(self):
        return HAS_VLC and self.player is not None

    def is_playing(self):
        """True only while frames are moving (False when paused)."""
        if not self.is_available():
            return False
        try:
            return bool(self.player.is_playing())
        except Exception:
            return False

    def is_active(self):
        """True while a file is open, playing or paused.

        is_playing() is False during a pause, and every control used to
        check it - so once paused, a video could be neither resumed nor
        stopped, while its fullscreen window covered the interface.
        """
        if not self.is_available() or self.current_path is None:
            return False
        try:
            return self.player.get_state() in self._active_states
        except Exception:
            return False

    is_showing = is_active

    def is_paused(self):
        if not self.is_available():
            return False
        try:
            return self.player.get_state() in _states("Paused")
        except Exception:
            return False

    # -- playback ----------------------------------------------------------

    def play(
        self,
        path,
        start_time=0,
        on_checkpoint=None,
        on_finished=None,
        track_prefs=None,
        on_track_change=None,
        media_options=None,
    ):
        """on_finished(elapsed, natural_end, duration) runs on the Tk thread.

        natural_end means the file genuinely reached its end, which is
        what drives series auto-advance.

        track_prefs ({"audio": name, "subtitle": name or ""}) chooses the
        tracks once the file is open; on_track_change(kind, name) reports
        a track picked by the viewer, so it can be remembered.

        media_options are libvlc per-media options (":network-caching=1000")
        for this one address; a network stream passes them.
        """
        if not self.is_available():
            log.error("play() called but libvlc is unavailable")
            return False

        self.stop()
        # A media-server address carries its access token: never log it.
        log.info("Playing %r (start %ss)", redact_url(path), start_time)

        self._generation += 1
        self.current_path = path
        self._on_finished = on_finished
        self._on_checkpoint = on_checkpoint
        self._finished_fired = False
        self._pending_user_stop_elapsed = None
        self._track_prefs = track_prefs or None
        self._on_track_change = on_track_change
        self._track_polls = 0
        self.last_failed = False

        try:
            media = self.instance.media_new(path)
            for option in media_options or ():
                media.add_option(option)
            self.player.set_media(media)
            self.player.set_fullscreen(True)
            self.player.play()
            self.volume.started()
        except Exception:
            log.exception("Playback failed: %r", redact_url(path))
            self.current_path = None
            self._finished_fired = True
            return False

        if start_time and start_time > 0:
            self._seek_target = start_time
            self._seek_attempts = 0
            self.tk_root.after(SEEK_INITIAL_DELAY_MS, self._try_seek, self._generation)

        self._schedule_checkpoint()
        if self._track_prefs and (
            self._track_prefs.get("audio") or self._track_prefs.get("subtitle") is not None
        ):
            self.tk_root.after(TRACKS_POLL_MS, self._apply_track_prefs, self._generation)
        return True

    def _apply_track_prefs(self, generation):
        """Choose the remembered tracks, once libvlc has listed them."""
        if generation != self._generation or not self.is_active():
            return
        prefs = self._track_prefs or {}
        try:
            audio = self._describe(self.player.audio_get_track_description)
        except Exception:
            audio = []
        if not audio:
            self._track_polls += 1
            if self._track_polls < TRACKS_MAX_POLLS:
                self.tk_root.after(TRACKS_POLL_MS, self._apply_track_prefs, generation)
            return
        try:
            wanted = match_track([t for t in audio if t[0] >= 0], prefs.get("audio"))
            if wanted is not None and wanted != self.player.audio_get_track():
                self.player.audio_set_track(wanted)
                log.info("Audio track restored: %s", prefs.get("audio"))
            subtitle = prefs.get("subtitle")
            if subtitle == "":
                self.player.video_set_spu(-1)
            elif subtitle:
                spu = self._describe(self.player.video_get_spu_description)
                wanted = match_track([t for t in spu if t[0] >= 0], subtitle)
                if wanted is not None:
                    self.player.video_set_spu(wanted)
                    log.info("Subtitles restored: %s", subtitle)
        except Exception:
            log.exception("Could not restore the track choice")

    @staticmethod
    def _describe(describe):
        tracks = []
        for track_id, name in describe() or []:
            if isinstance(name, bytes):
                name = name.decode("utf-8", "ignore")
            tracks.append((track_id, name or ""))
        return tracks

    def _try_seek(self, generation):
        """Seek with retries: a seek issued before the demuxer is ready is
        silently ignored, which used to make resume start from zero."""
        if self._seek_target is None or generation != self._generation:
            return
        self._seek_attempts += 1
        try:
            self.player.set_time(int(self._seek_target * 1000))
        except Exception:
            log.exception("Seek attempt %d failed", self._seek_attempts)

        if self._seek_attempts < SEEK_MAX_ATTEMPTS:
            self.tk_root.after(SEEK_RETRY_DELAY_MS, self._verify_seek, generation)
        else:
            log.warning("Resume seek not confirmed after %d attempts", self._seek_attempts)
            self._seek_target = None

    def _verify_seek(self, generation):
        if self._seek_target is None or generation != self._generation:
            return
        current = self.get_time()
        if abs(current - self._seek_target) > SEEK_TOLERANCE_SEC:
            self._try_seek(generation)
        else:
            log.info("Seek confirmed at %.1fs", current)
            self._seek_target = None

    def stop(self):
        """Internal stop; does not fire the finished callback."""
        self._generation += 1
        self.volume.stopped()
        self._seek_target = None
        self._cancel_checkpoint()
        self._finished_fired = True
        self._on_finished = None
        self._on_checkpoint = None
        self.current_path = None
        if self.is_available():
            try:
                self.player.stop()
            except Exception:
                pass

    def stop_by_user(self):
        """Explicit stop that still saves progress. Works while paused."""
        if not self.is_active():
            return False
        elapsed = self.get_time()
        duration = self.get_media_duration()
        log.info("Stopped by user at %.1fs", elapsed)
        # Capture the position first: after stop() the player no longer
        # reports a meaningful time.
        self._pending_user_stop_elapsed = elapsed
        try:
            self.player.stop()
        except Exception:
            pass
        # Some libvlc builds deliver the Stopped event late or not at all
        # for a paused player, so finish here; the event is then ignored.
        self._finish(self._generation, False, elapsed, duration)
        return True

    def toggle_pause(self):
        if not self.is_active():
            return
        try:
            self.player.pause()
        except Exception:
            log.exception("Pause toggle failed")

    def seek_relative(self, delta_sec):
        if not self.is_active():
            return
        try:
            current = self.get_time()
            target = max(0, current + delta_sec)
            duration = self.get_media_duration()
            if duration and target > duration - 1:
                target = max(0, duration - 1)
            self.player.set_time(int(target * 1000))
        except Exception:
            log.exception("Relative seek failed")

    @property
    def volume_target(self):
        """The level films are kept at (0-100)."""
        return self.volume.target

    def set_volume(self, volume):
        """Set the level now and for every later film."""
        self.volume.set(volume)

    def volume_relative(self, delta):
        if not self.is_active():
            return None
        return self.volume.change(delta)

    def _later(self, delay, callback):
        self.tk_root.after(int(delay * 1000), callback)

    def cycle_audio_track(self):
        """Step to the next audio track, reporting what was chosen."""
        if not self.is_active():
            return None
        return self._cycle_track(
            self.player.audio_get_track_description,
            self.player.audio_get_track,
            self.player.audio_set_track,
            allow_none=False,
            kind="audio",
        )

    def cycle_subtitles(self):
        """Step to the next subtitle track, including 'off'."""
        if not self.is_active():
            return None
        return self._cycle_track(
            self.player.video_get_spu_description,
            self.player.video_get_spu,
            self.player.video_set_spu,
            allow_none=True,
            kind="subtitle",
        )

    def _cycle_track(self, describe, getter, setter, allow_none, kind):
        try:
            tracks = describe() or []
            if not tracks:
                log.info("No %s tracks in this file", kind)
                return None

            ids = []
            names = {}
            for track_id, name in tracks:
                if not allow_none and track_id < 0:
                    continue
                ids.append(track_id)
                if isinstance(name, bytes):
                    name = name.decode("utf-8", "ignore")
                names[track_id] = name

            if not ids:
                return None

            current = getter()
            try:
                position = ids.index(current)
            except ValueError:
                position = -1

            chosen = ids[(position + 1) % len(ids)]
            setter(chosen)
            label = names.get(chosen) or _("track {n}").format(n=chosen)
            log.info("Switched %s track to %s", kind, label)
            if self._on_track_change:
                try:
                    # A subtitle id below zero is "off": remembered as "".
                    self._on_track_change(kind, names.get(chosen, "") if chosen >= 0 else "")
                except Exception:
                    log.exception("Track change handler raised")
            return label
        except Exception:
            log.exception("Could not cycle %s track", kind)
            return None

    def get_time(self):
        if not self.is_available():
            return 0
        try:
            return max(0, self.player.get_time()) / 1000.0
        except Exception:
            return 0

    def get_media_duration(self):
        if not self.is_available():
            return None
        try:
            duration = self.player.get_length()
            if duration and duration > 0:
                return duration / 1000.0
            media = self.player.get_media()
            if media:
                duration = media.get_duration()
                if duration and duration > 0:
                    return duration / 1000.0
        except Exception:
            pass
        return None

    # -- checkpoints (Tk thread) ------------------------------------------

    def _schedule_checkpoint(self):
        self._cancel_checkpoint()
        self._checkpoint_job = self.tk_root.after(
            int(config.CHECKPOINT_INTERVAL_SEC * 1000), self._on_checkpoint_tick, self._generation
        )

    def _cancel_checkpoint(self):
        if self._checkpoint_job is not None:
            try:
                self.tk_root.after_cancel(self._checkpoint_job)
            except Exception:
                pass
            self._checkpoint_job = None

    def _on_checkpoint_tick(self, generation):
        self._checkpoint_job = None
        if generation != self._generation or not self.is_active():
            return
        elapsed = self.get_time()
        callback = self._on_checkpoint
        if callback and elapsed > 0:
            try:
                callback(elapsed)
            except Exception:
                log.exception("Checkpoint handler raised")
        self._schedule_checkpoint()

    # -- libvlc events (libvlc thread: record and post only) ---------------

    def _on_end_reached(self, _event):
        mainthread.post(self._finish, self._generation, True, None, None)

    def _on_stopped(self, _event):
        mainthread.post(
            self._finish, self._generation, False, self._pending_user_stop_elapsed, None
        )

    def _on_error(self, _event):
        log.error("libvlc reported a playback error")
        mainthread.post(self._finish, self._generation, False, None, None, True)

    # -- finishing (Tk thread) ---------------------------------------------

    def _finish(self, generation, natural_end, elapsed, duration, failed=False):
        if generation != self._generation or self._finished_fired:
            return
        self._finished_fired = True
        self.last_failed = bool(failed)

        if duration is None:
            duration = self.get_media_duration()
        if elapsed is None:
            elapsed = duration if (natural_end and duration) else self.get_time()
        if natural_end:
            log.info("Reached end of file")

        callback = self._on_finished
        self._on_finished = None
        self._on_checkpoint = None
        self._cancel_checkpoint()
        self._seek_target = None
        self.current_path = None

        # Close the player before telling anyone it finished: reaching the
        # end leaves libvlc's fullscreen window on screen holding focus, so
        # the interface would sit behind a dead black window.
        self._close_window()

        if callback:
            try:
                callback(elapsed, natural_end, duration)
            except Exception:
                log.exception("Finished handler raised")

    def _close_window(self):
        """Take libvlc's window off the screen and return focus."""
        if not self.is_available():
            return
        try:
            self.player.set_fullscreen(False)
        except Exception:
            pass
        try:
            self.player.stop()
        except Exception:
            log.exception("Could not stop the player")
        try:
            self.tk_root.lift()
            self.tk_root.focus_force()
        except Exception:
            log.debug("Could not restore focus to the interface")
