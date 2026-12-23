"""System (master) volume, whichever sound stack the machine runs.

Backends are tried in the order of ``config.MIXER_BACKENDS``; the first
whose tool is installed *and* answers is used for the rest of the session.

* ``wpctl``     PipeWire (default on current Fedora, Ubuntu, Debian 12+)
* ``pactl``     PulseAudio, or PipeWire's Pulse compatibility layer
* ``amixer``    plain ALSA (alsa-utils)
* ``osascript`` macOS

Windows has no command-line mixer worth spawning every few seconds, so
there the volume buttons are hidden and the keyboard's volume keys or the
TV remote are expected instead.

All calls block (they run a process), so call them from a worker thread.
"""

from __future__ import annotations

import logging
import re
import sys
import threading
import time
from typing import Callable

from dornix_dashboard import config
from dornix_dashboard.core.utils import get_logger, run_with_timeout, which

log = get_logger("Mixer")

TIMEOUT_SEC = 3


class Backend:
    name = ""
    tool = ""

    def available(self) -> bool:
        return bool(which(self.tool))

    def get(self) -> int | None:
        raise NotImplementedError

    def set(self, percent: int) -> bool:
        raise NotImplementedError

    def _run(self, *args: str) -> str | None:
        code, out = run_with_timeout([self.tool, *args], TIMEOUT_SEC)
        if code != 0:
            return None
        return out.decode("utf-8", "ignore")


class WpctlBackend(Backend):
    name = tool = "wpctl"
    SINK = "@DEFAULT_AUDIO_SINK@"

    def get(self):
        out = self._run("get-volume", self.SINK)  # "Volume: 0.40 [MUTED]"
        match = re.search(r"([\d.]+)", out or "")
        return int(round(float(match.group(1)) * 100)) if match else None

    def set(self, percent):
        return self._run("set-volume", self.SINK, f"{percent}%") is not None


class PactlBackend(Backend):
    name = tool = "pactl"
    SINK = "@DEFAULT_SINK@"

    def get(self):
        out = self._run("get-sink-volume", self.SINK)
        match = re.search(r"(\d+)%", out or "")
        return int(match.group(1)) if match else None

    def set(self, percent):
        return self._run("set-sink-volume", self.SINK, f"{percent}%") is not None


class AmixerBackend(Backend):
    name = tool = "amixer"

    def __init__(self):
        self._device: list | None = None

    def _devices(self):
        devices = [list(d) for d in config.MIXER_DEVICES]
        if self._device in devices:
            devices.remove(self._device)
            devices.insert(0, self._device)
        return devices

    def _mixer(self, *args):
        for device in self._devices():
            out = self._run(*(device + list(args)))
            if out is not None:
                self._device = device
                return out
        return None

    def get(self):
        out = self._mixer("get", config.MIXER_CONTROL)
        match = re.search(r"\[(\d+)%\]", out or "")
        return int(match.group(1)) if match else None

    def set(self, percent):
        return self._mixer("sset", config.MIXER_CONTROL, f"{percent}%") is not None


class OsascriptBackend(Backend):
    name = tool = "osascript"

    def available(self):
        return sys.platform == "darwin" and super().available()

    def get(self):
        out = self._run("-e", "output volume of (get volume settings)")
        try:
            return int(out.strip()) if out else None
        except ValueError:
            return None

    def set(self, percent):
        return self._run("-e", f"set volume output volume {int(percent)}") is not None


BACKENDS: dict[str, Callable[[], Backend]] = {
    "wpctl": WpctlBackend,
    "pactl": PactlBackend,
    "amixer": AmixerBackend,
    "osascript": OsascriptBackend,
}

_lock = threading.Lock()
_chosen: Backend | None = None
_retry_at = None
# None answered: the sound server may only be starting. Ask again later.
RETRY_SEC = 60


def installed_backends() -> list[str]:
    """Names of the configured backends whose tool is on this machine.

    Cheap (a PATH lookup each), so the UI can decide on the Tk thread
    whether to show volume buttons at all.
    """
    names = []
    for name in config.MIXER_BACKENDS:
        factory = BACKENDS.get(name)
        if factory is None:
            log.warning("Unknown mixer backend %r in MIXER_BACKENDS", name)
            continue
        if factory().available():
            names.append(name)
    return names


def _backend() -> Backend | None:
    """The first installed backend that actually answers (worker thread)."""
    global _chosen, _retry_at
    with _lock:
        if _chosen is not None or (_retry_at is not None and time.monotonic() < _retry_at):
            return _chosen
        for name in installed_backends():
            backend = BACKENDS[name]()
            if backend.get() is not None:
                _chosen = backend
                log.info("System volume via %s", name)
                break
        else:
            # Said once, not every minute.
            log.log(
                logging.DEBUG if _retry_at is not None else logging.WARNING,
                "No working volume control found (tried: %s)",
                ", ".join(config.MIXER_BACKENDS),
            )
            _retry_at = time.monotonic() + RETRY_SEC
        return _chosen


def get_volume() -> int | None:
    backend = _backend()
    return backend.get() if backend else None


def set_volume(percent: int) -> int | None:
    """Set the volume, then read it back (the stack may clamp it)."""
    backend = _backend()
    if backend is None:
        return None
    backend.set(max(0, min(100, int(percent))))
    return backend.get()


def reset() -> None:
    """Forget the chosen backend (tests; or after audio hardware changes)."""
    global _chosen, _retry_at
    with _lock:
        _chosen, _retry_at = None, None
