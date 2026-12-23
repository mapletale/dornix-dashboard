# -*- coding: utf-8 -*-
"""Short notification sounds, played through sox.

Deliberately independent of python-vlc so timers keep working even when the
VLC bindings fail to load.

Every sound goes through one worker thread, one sox process at a time:

- A sox process that hangs (the sound server busy or suspended, the audio
  device held by another program) is killed after a few seconds. Before,
  a hung button beep set a "still playing" flag that was never cleared, so
  the beeps first became patchy and then stopped for good.
- Sounds never pile up processes on a slow computer: a button beep is
  dropped while something else plays, and alarms wait their turn instead
  of talking over each other.
- A series of beeps is one sox command (pad + repeat, both in sox 14.3),
  not a process per beep.
"""
import os
import subprocess
import threading
import time

try:
    import Queue as queue
except ImportError:  # Python 3, for development checks
    import queue

from dornix_dashboard.core.utils import get_logger, which
from dornix_dashboard.core.compat import to_fs

log = get_logger("Sfx")

# A sound may run this much longer than it should before it is killed.
HANG_GRACE_SEC = 4.0
# Alarms waiting to play; more than this and the oldest are dropped.
MAX_PENDING = 4


class SoundEffects(object):
    def __init__(self):
        self.sox_bin = which("play")
        if not self.sox_bin:
            log.warning("sox not found; timer sounds are disabled "
                        "(install with: sudo apt-get install sox)")
        self.devnull = open(os.devnull, "wb")
        self._jobs = queue.Queue()
        self._busy = False
        self._stopped = False
        self.killed = 0  # hung sox processes killed (for diagnostics)
        if self.sox_bin:
            thread = threading.Thread(target=self._worker, name="Sfx")
            thread.daemon = True
            thread.start()

    # -- what the program plays -------------------------------------------------

    def play_file(self, path):
        """Play a prepared sound file (the countdown).

        The countdown is one file with its pauses baked in rather than
        separate beeps: spawning a process per beep made the gaps audibly
        uneven, since opening the audio device takes a variable time.
        """
        if not self.sox_bin or not path:
            return
        if not os.path.exists(path):
            log.warning("Sound file missing: %s", path)
            return
        self._submit([self.sox_bin, "-q", path], _file_length(path))

    play_short_file = play_file

    def play_tone(self, freq, duration):
        if not self.sox_bin:
            return
        self._submit(
            [self.sox_bin, "-q", "-n", "synth", str(duration), "sin", str(freq)],
            float(duration))

    def click(self, high=True):
        """A very short beep for a pressed button: higher for "on", lower
        for "off". Dropped while another sound plays or waits, so quick
        taps never queue up a string of beeps."""
        if not self.sox_bin or self._busy or not self._jobs.empty():
            return
        freq, length = (1200, 0.04) if high else (750, 0.05)
        self._submit(
            [self.sox_bin, "-q", "-n", "synth", str(length), "sin", str(freq),
             "vol", "0.4"],
            length)

    def beep(self, kind="start"):
        """The beep of a timer button: "start" high, "stop" lower and a
        little longer. Queued rather than dropped, so a press is always
        heard, if a moment late while an alarm plays."""
        if not self.sox_bin:
            return
        freq, length = (1320, 0.09) if kind == "start" else (660, 0.14)
        self._submit(
            [self.sox_bin, "-q", "-n", "synth", str(length), "sin", str(freq),
             "vol", "0.6"],
            length)

    def play_alarm(self, beeps=3, freq=880, length=0.25, gap=0.2):
        """A few short beeps, synthesised by sox: needs no sound file.

        One process for the whole series: each beep is padded with the gap
        and repeated.
        """
        if not self.sox_bin:
            return
        beeps = max(1, int(beeps))
        command = [self.sox_bin, "-q", "-n", "synth", str(length), "sin", str(freq),
                   "vol", "0.6", "pad", "0", str(gap)]
        if beeps > 1:
            command += ["repeat", str(beeps - 1)]
        self._submit(command, beeps * (length + gap))

    def shutdown(self):
        self._stopped = True
        self._jobs.put(None)
        try:
            self.devnull.close()
        except Exception:
            pass

    # -- the worker --------------------------------------------------------------

    def _submit(self, command, seconds):
        if self._stopped:
            return
        while self._jobs.qsize() >= MAX_PENDING:
            try:
                self._jobs.get_nowait()
            except queue.Empty:
                break
        self._jobs.put((command, seconds))

    def _worker(self):
        while True:
            job = self._jobs.get()
            if job is None or self._stopped:
                return
            command, seconds = job
            self._busy = True
            try:
                self._run(command, seconds)
            except Exception:
                log.exception("Sound failed: %s", " ".join(command[1:]))
            finally:
                self._busy = False

    def _run(self, command, seconds):
        process = subprocess.Popen(
            [to_fs(part) for part in command], stdout=self.devnull, stderr=self.devnull, close_fds=True)
        # Opening the audio device takes a moment, on top of the sound.
        deadline = time.time() + seconds + HANG_GRACE_SEC
        while process.poll() is None:
            if time.time() > deadline:
                self.killed += 1
                log.warning("Sound stuck for %.0f s, stopped it (%d so far): %s",
                            seconds + HANG_GRACE_SEC, self.killed,
                            " ".join(command[1:]))
                try:
                    process.kill()
                    process.wait()
                except EnvironmentError:
                    pass
                return
            time.sleep(0.02)


def _file_length(path):
    """A WAV file's length in seconds from its header; 10 s if unknown."""
    try:
        import wave
        handle = wave.open(path, "rb")
        try:
            return handle.getnframes() / float(handle.getframerate() or 1)
        finally:
            handle.close()
    except Exception:
        return 10.0
