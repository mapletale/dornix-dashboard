# -*- coding: utf-8 -*-
"""Manual announcement playback: play every file in the folder, in order.

Advancing happens on the engine's end-of-track event rather than by polling
a process, so it is both accurate and idle between tracks.
"""
import os

from dornix_dashboard import config
from dornix_dashboard.core.utils import get_logger
from dornix_dashboard.core.compat import list_names

log = get_logger("Announces")


class AnnouncePlayer(object):
    def __init__(self, engine, folder=None, on_state_change=None):
        self.engine = engine
        self.folder = folder or config.ANNOUNCES_DIR
        self.on_state_change = on_state_change
        self.queue = []
        self.index = -1
        self.active = False
        # Notice when music or radio takes the engine over, so the NOTICE
        # button does not stay lit for something that has stopped.
        if hasattr(engine, "add_listener"):
            engine.add_listener(self._on_engine_change)

    def _on_engine_change(self, source, owner, _title):
        if self.active and owner != "announce":
            self.active = False
            self.index = -1
            self._notify(False, None)

    def list_files(self):
        """Sorted audio files, skipping dotfiles.

        Skipping names that start with a dot lets you copy a file in over
        the network as .tmp_name and rename it when complete, so a partial
        file is never picked up.
        """
        if not os.path.exists(self.folder):
            return []
        try:
            names = sorted(list_names(self.folder))
        except EnvironmentError:
            log.exception("Cannot read announcements folder: %s", self.folder)
            return []

        files = []
        for name in names:
            if name.startswith("."):
                continue
            if not name.lower().endswith(config.AUDIO_EXTENSIONS):
                continue
            full = os.path.join(self.folder, name)
            if os.path.isfile(full):
                files.append(full)
        return files

    def count(self):
        return len(self.list_files())

    def is_active(self):
        return self.active

    def start(self):
        self.queue = self.list_files()
        if not self.queue:
            log.info("Announcements folder is empty: %s", self.folder)
            return False
        if not self.engine.is_available():
            log.error("Audio engine unavailable; cannot play announcements")
            return False

        self.active = True
        self.index = -1
        log.info("Playing %d announcement(s)", len(self.queue))
        return self._play_next()

    def stop(self):
        if not self.active:
            return
        self.active = False
        self.index = -1
        if getattr(self.engine, "owner", "announce") == "announce":
            self.engine.stop()
        self._notify(False, None)

    def _play_next(self):
        if not self.active:
            return False

        self.index += 1
        if self.index >= len(self.queue):
            self.active = False
            self.index = -1
            self.engine.stop()
            self._notify(False, None)
            return False

        path = self.queue[self.index]
        name = os.path.basename(path)
        # The engine runs on_finished on the Tk thread, so starting the next
        # file from it is safe (it used to run on libvlc's thread and
        # deadlock inside player.stop()).
        ok = self.engine.play_music(path, title=name,
                                    on_finished=self._on_track_finished,
                                    owner="announce")
        if not ok:
            log.warning("Skipping unplayable file: %s", name)
            return self._play_next()

        self._notify(True, name)
        return True

    def _on_track_finished(self):
        if self.active:
            self._play_next()
        else:
            self.engine.stop()

    def _notify(self, playing, name):
        if not self.on_state_change:
            return
        try:
            self.on_state_change(playing, name,
                                 self.index + 1 if playing else 0,
                                 len(self.queue))
        except Exception:
            log.exception("Announcement state handler raised")
