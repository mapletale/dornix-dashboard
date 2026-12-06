# -*- coding: utf-8 -*-
"""Short notification sounds, played through sox.

Deliberately independent of python-vlc so timers keep working even when the
VLC bindings fail to load.
"""
import os
import subprocess
import threading
import time

from dornix_dashboard.core.utils import get_logger, which

log = get_logger("Sfx")


class SoundEffects(object):
    def __init__(self):
        self.sox_bin = which("play")
        self._clicking = False
        if not self.sox_bin:
            log.warning("sox not found; timer sounds are disabled "
                        "(install with: sudo apt-get install sox)")
        self.devnull = open(os.devnull, "wb")

    def play_file(self, path):
        """Play a prepared sound file in the background.

        The countdown is one file with its pauses baked in rather than
        separate beeps: spawning a process per beep made the gaps audibly
        uneven, since opening the audio device takes a variable time.
        """
        if not self.sox_bin or not path:
            return
        if not os.path.exists(path):
            log.warning("Sound file missing: %s", path)
            return

        def worker():
            try:
                subprocess.call([self.sox_bin, path],
                                stdout=self.devnull, stderr=self.devnull)
            except Exception:
                pass

        thread = threading.Thread(target=worker)
        thread.daemon = True
        thread.start()

    play_short_file = play_file

    def play_tone(self, freq, duration):
        if not self.sox_bin:
            return

        def worker():
            try:
                subprocess.call(
                    [self.sox_bin, "-n", "synth", str(duration), "sin", str(freq)],
                    stdout=self.devnull, stderr=self.devnull)
            except Exception:
                pass

        thread = threading.Thread(target=worker)
        thread.daemon = True
        thread.start()

    def click(self, high=True):
        """A very short beep for a pressed button: higher for "on", lower
        for "off". Skipped while the previous one still plays, so quick
        taps do not pile up sound processes on a slow computer."""
        if self._clicking or not self.sox_bin:
            return
        freq, length = (1200, 0.04) if high else (750, 0.05)
        self._clicking = True

        def worker():
            try:
                subprocess.call(
                    [self.sox_bin, "-q", "-n", "synth", str(length), "sin", str(freq), "vol", "0.4"],
                    stdout=self.devnull,
                    stderr=self.devnull,
                )
            except Exception:
                pass
            finally:
                self._clicking = False

        thread = threading.Thread(target=worker)
        thread.daemon = True
        thread.start()

    def play_alarm(self, beeps=3, freq=880, length=0.25, gap=0.2):
        """A few short beeps, synthesised by sox: needs no sound file.

        Used when a timer ends, so the end is audible even when the
        prepared countdown file is missing.
        """
        if not self.sox_bin:
            return

        def worker():
            for _ in range(beeps):
                try:
                    subprocess.call(
                        [self.sox_bin, "-q", "-n", "synth", str(length),
                         "sin", str(freq), "vol", "0.6"],
                        stdout=self.devnull, stderr=self.devnull)
                except Exception:
                    return
                time.sleep(gap)

        thread = threading.Thread(target=worker)
        thread.daemon = True
        thread.start()

    def shutdown(self):
        try:
            self.devnull.close()
        except Exception:
            pass
