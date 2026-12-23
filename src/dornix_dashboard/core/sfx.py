"""Short notification sounds: sox where installed, winsound on Windows.

Deliberately independent of python-vlc so timers keep working even when the
VLC bindings fail to load.
"""

import os
import subprocess
import sys
import threading
import time

from dornix_dashboard.core.utils import get_logger, which

log = get_logger("Sfx")

# A sound player that hangs (a busy or vanished audio device) is killed this
# long after its sound should have ended: it used to silence every beep after.
HANG_GRACE_SEC = 4
MAX_FILE_SEC = 60


class SoundEffects:
    def __init__(self):
        self.sox_bin = which("play")
        self._clicking = False
        self.winsound = None
        if not self.sox_bin and sys.platform == "win32":
            import winsound  # standard library, Windows only

            self.winsound = winsound
        elif not self.sox_bin:
            log.warning(
                "sox not found; timer sounds are disabled "
                "(Debian/Ubuntu: sudo apt install sox; "
                "macOS: brew install sox)"
            )

    def play_file(self, path):
        """Play a prepared sound file in the background.

        The countdown is one file with its pauses baked in rather than
        separate beeps: spawning a process per beep made the gaps audibly
        uneven, since opening the audio device takes a variable time.
        """
        if not (self.sox_bin or self.winsound) or not path:
            return
        if not os.path.exists(path):
            log.warning("Sound file missing: %s", path)
            return
        if self.winsound:
            if path.lower().endswith(".wav"):
                self.winsound.PlaySound(path, self.winsound.SND_FILENAME | self.winsound.SND_ASYNC)
            return

        def worker():
            try:
                subprocess.call(
                    [self.sox_bin, path],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=MAX_FILE_SEC,
                )
            except Exception:
                pass

        thread = threading.Thread(target=worker)
        thread.daemon = True
        thread.start()

    play_short_file = play_file

    def play_tone(self, freq, duration):
        if self.winsound:
            self._background(lambda: self.winsound.Beep(int(freq), int(float(duration) * 1000)))
            return
        if not self.sox_bin:
            return

        def worker():
            try:
                subprocess.call(
                    [self.sox_bin, "-n", "synth", str(duration), "sin", str(freq)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=float(duration) + HANG_GRACE_SEC,
                )
            except Exception:
                pass

        thread = threading.Thread(target=worker)
        thread.daemon = True
        thread.start()

    def click(self, high=True):
        """A very short beep for a pressed button: higher for "on", lower
        for "off". Skipped while the previous one still plays, so quick
        taps do not pile up sound processes on a slow computer."""
        if self._clicking:
            return
        freq, length = (1200, 0.04) if high else (750, 0.05)
        if self.winsound:
            self._background(lambda: self.winsound.Beep(freq, int(length * 1000)))
            return
        if not self.sox_bin:
            return
        self._clicking = True

        def worker():
            try:
                subprocess.call(
                    [
                        self.sox_bin,
                        "-q",
                        "-n",
                        "synth",
                        str(length),
                        "sin",
                        str(freq),
                        "vol",
                        "0.4",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=length + HANG_GRACE_SEC,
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
        if self.winsound:

            def beeps_worker():
                for _beep in range(beeps):
                    self.winsound.Beep(int(freq), int(length * 1000))
                    time.sleep(gap)

            self._background(beeps_worker)
            return
        if not self.sox_bin:
            return

        def worker():
            for _beep in range(beeps):
                try:
                    subprocess.call(
                        [
                            self.sox_bin,
                            "-q",
                            "-n",
                            "synth",
                            str(length),
                            "sin",
                            str(freq),
                            "vol",
                            "0.6",
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=length + HANG_GRACE_SEC,
                    )
                except Exception:
                    return
                time.sleep(gap)

        thread = threading.Thread(target=worker)
        thread.daemon = True
        thread.start()

    @staticmethod
    def _background(work):
        def run():
            try:
                work()
            except Exception:
                pass

        threading.Thread(target=run, daemon=True).start()

    def shutdown(self):
        """Nothing to release: kept so callers need not know that."""
