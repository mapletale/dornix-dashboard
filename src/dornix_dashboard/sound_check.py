# -*- coding: utf-8 -*-
"""Check that the dashboard's player makes sound, and say why not.

Plays a three-second tone through the same player the dashboard uses
(core.audio_engine) and prints what libVLC and the sound server report
while it plays: versions, state, the player's volume and mute, and the
sound server's view of the stream. Runs on Python 2.7 and 3.

    python tools/sound_check.py   (python2 in the 2.7 edition)

It runs the test in a child process with libVLC's log switched on and
prints the log lines about audio output at the end: which output module
VLC chose (PulseAudio, ALSA...) and why one failed.
"""
from __future__ import absolute_import, division, print_function, unicode_literals

import math
import os
import struct
import subprocess
import sys
import tempfile
import time
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dornix_dashboard import config  # noqa: E402
from dornix_dashboard.core.compat import print_any_text  # noqa: E402

CHILD = str("--child") in sys.argv
if CHILD:
    config.VLC_INSTANCE_ARGS = [a for a in config.VLC_INSTANCE_ARGS if a != "--quiet"] + ["-vv"]


def interesting(line):
    """Log lines that say which audio output VLC used, or why none."""
    low = line.lower()
    if "configured with" in low:
        return False
    if " error" in low or "failed" in low or "cannot" in low or "no audio" in low:
        return True
    if "pulse" in low or "alsa" in low:
        return True
    if "audio output" in low or "aout" in low:
        return any(word in low for word in ("using", "looking", "trying", "volume", "mute", "device"))
    return False


from dornix_dashboard.core import mainthread  # noqa: E402
from dornix_dashboard.core.audio_engine import AudioEngine  # noqa: E402
from dornix_dashboard.core.vlc_support import HAS_VLC, VLC_ERROR, vlc  # noqa: E402


def tone(path, seconds=3, frequency=440):
    rate = 44100
    out = wave.open(path, "wb")  # noqa: SIM115 - not a context manager on Python 2.7
    out.setnchannels(1)
    out.setsampwidth(2)
    out.setframerate(rate)
    frames = b"".join(
        # b"": Python 2.7.3 rejects a unicode format string.
        struct.pack(b"<h", int(12000 * math.sin(2 * math.pi * frequency * n / rate)))
        for n in range(int(rate * seconds))
    )
    out.writeframes(frames)
    out.close()


def command(args):
    try:
        output = subprocess.check_output(args, stderr=subprocess.STDOUT)
        return output.decode("utf-8", "replace").strip()
    except OSError:
        return "(not installed)"
    except subprocess.CalledProcessError as error:
        return "(failed: %s)" % error.output.decode("utf-8", "replace").strip()


def parent():
    """Run the test in a child with libVLC's log on; show the audio lines."""
    for name in ("USER", "DISPLAY", "XDG_RUNTIME_DIR", "PULSE_SERVER", "SSH_CONNECTION"):
        print("%-14s %s" % (name, os.environ.get(name, "(not set)")))
    print("uid           ", os.getuid() if hasattr(os, "getuid") else "?")
    child = subprocess.Popen(
        [sys.executable, os.path.abspath(__file__), "--child"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    out, err = child.communicate()
    sys.stdout.write(out.decode("utf-8", "replace"))
    lines = err.decode("utf-8", "replace").splitlines()
    audio = [line for line in lines if interesting(line)]
    print("\nlibVLC log, audio lines (%d of %d):" % (len(audio), len(lines)))
    for line in audio[:80]:
        print("  " + line[:200])
    return child.returncode


def main():
    print_any_text()
    print("Python        ", sys.version.split()[0])
    if not HAS_VLC:
        print("libVLC        NOT AVAILABLE:", VLC_ERROR)
        return 1
    print("python-vlc    ", getattr(vlc, "__version__", "?"), "from", getattr(vlc, "__file__", "?"))
    print("libVLC        ", vlc.libvlc_get_version().decode("utf-8", "replace"))
    print("PLAYER_VOLUME ", getattr(config, "PLAYER_VOLUME", "(not set)"))
    print("VLC options   ", " ".join(config.VLC_INSTANCE_ARGS))
    print("Sound server  ", command(["pactl", "info"]).splitlines()[:3])

    path = os.path.join(tempfile.gettempdir(), "dashboard_sound_check.wav")
    tone(path)
    engine = AudioEngine()
    print("\nPlaying a 3-second tone through the dashboard's player...")
    if not engine.play_music(path, title="sound check"):
        print("play() FAILED: see the messages above")
        return 1
    streams = ""
    end = time.time() + 3.5
    next_report = 0
    while time.time() < end:
        mainthread.drain()
        if time.time() >= next_report:
            next_report = time.time() + 0.7
            player = engine.player
            print(
                "  state=%s  time=%.1fs  volume=%s  mute=%s"
                % (
                    player.get_state(),
                    max(0, player.get_time()) / 1000.0,
                    player.audio_get_volume(),
                    player.audio_get_mute(),
                )
            )
            if not streams and player.get_time() > 1000:
                streams = command(["pactl", "list", "sink-inputs"])
        time.sleep(0.05)
    engine.stop()

    print("\nSound server streams while playing:")
    wanted = ("application.name", "Volume:", "Mute:", "Sink:", "Corked:")
    lines = [line.strip() for line in streams.splitlines() if line.strip().startswith(wanted)]
    print("  " + ("\n  ".join(lines) if lines else streams or "(none)"))
    print("\nALSA cards:\n  " + "\n  ".join(command(["aplay", "-l"]).splitlines()[:6]))
    print("\nDid you hear a tone? Send this whole output if not.")
    return 0


if __name__ == "__main__":
    sys.exit(main() if CHILD else parent())
