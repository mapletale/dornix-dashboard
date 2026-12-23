# -*- coding: utf-8 -*-
"""Shared helpers: logging, process control, media probing, formatting."""
import logging
import logging.handlers
import os
import re
import subprocess
import time

from dornix_dashboard.core.compat import CLOSE_FDS, to_fs, to_text, which as _which

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"


class LogFormatter(logging.Formatter):
    """Writes the message whatever it is made of.

    On Python 2 one byte string with a Cyrillic file name among the
    arguments made the whole line fail, with a traceback in its place.
    """

    def format(self, record):
        try:
            return logging.Formatter.format(self, record)
        except UnicodeError:
            args = record.args
            if isinstance(args, dict):
                args = dict((key, to_text(value)) for key, value in args.items())
            elif args:
                args = tuple(
                    value if isinstance(value, (int, float)) else to_text(value) for value in args
                )
            record.msg, record.args = to_text(record.msg), args
            return logging.Formatter.format(self, record)


logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
for _handler in logging.getLogger().handlers:
    if type(_handler) is logging.StreamHandler:
        _handler.setFormatter(LogFormatter(LOG_FORMAT))

_file_logging = False


def get_logger(name):
    return logging.getLogger(name)


def enable_file_logging(path, max_bytes=512 * 1024, backups=2):
    """Also log to a small rotating file.

    The dashboard runs on a kiosk with no terminal in reach, so stderr is
    usually lost. The file is capped so it cannot fill a small disk.
    """
    global _file_logging
    if _file_logging:
        return True
    try:
        folder = os.path.dirname(path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        handler = logging.handlers.RotatingFileHandler(
            path, maxBytes=max_bytes, backupCount=backups)
        handler.setFormatter(LogFormatter(LOG_FORMAT))
        logging.getLogger().addHandler(handler)
        _file_logging = True
        return True
    except Exception:
        logging.getLogger("Utils").exception("Could not open log file %s", path)
        return False


_DEVNULL = None


def devnull():
    """One shared handle on /dev/null for subprocess output."""
    global _DEVNULL
    if _DEVNULL is None:
        _DEVNULL = open(os.devnull, "wb")
    return _DEVNULL


def run_with_timeout(cmd, timeout, capture=True):
    """subprocess with a deadline (Python 2.7 has no timeout argument).

    Returns (returncode, stdout bytes); returncode is None on timeout or
    when the program could not be started.
    """
    try:
        proc = subprocess.Popen(
            [to_fs(part) for part in cmd],
            stdout=subprocess.PIPE if capture else devnull(),
            stderr=devnull(), close_fds=CLOSE_FDS)
    except (EnvironmentError, ValueError, TypeError):
        return None, b""

    if not capture:
        if not _wait(proc, timeout):
            return None, b""
        return proc.returncode, b""

    # Read in a helper thread so a chatty process cannot block on a full
    # pipe while we wait for it.
    import threading
    result = {}

    def reader():
        try:
            result["out"] = proc.stdout.read()
        except Exception:
            result["out"] = b""

    thread = threading.Thread(target=reader)
    thread.daemon = True
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        _kill(proc)
        thread.join(1.0)
        return None, b""
    proc.stdout.close()
    # A program may close its output and still hang; never wait for ever.
    if not _wait(proc, 2.0):
        return None, b""
    return proc.returncode, result.get("out") or b""


def _wait(proc, timeout):
    """Wait for `proc`, at most `timeout` seconds; then kill it. True when
    it ended by itself. Counts naps instead of reading the clock, which
    jumps when the network time arrives."""
    nap = 0.01
    waited = 0.0
    while proc.poll() is None:
        if waited >= timeout:
            _kill(proc)
            return False
        time.sleep(nap)
        waited += nap
        nap = min(0.05, nap * 2)
    return True


def _kill(proc):
    try:
        proc.kill()
        proc.wait()
    except Exception:
        pass


def which(cmd):
    """Locate an executable on PATH (PATHEXT too, on Windows)."""
    return _which(cmd)


_FFPROBE = None
_FFPROBE_CHECKED = False
PROBE_TIMEOUT_SEC = 20


def probe_duration(path):
    """Media duration in seconds via ffprobe, or None when unavailable.

    Without ffprobe the app cannot tell that a file was watched to the end,
    so auto-marking and series auto-advance stop working.
    """
    global _FFPROBE, _FFPROBE_CHECKED
    if not _FFPROBE_CHECKED:
        _FFPROBE = which("ffprobe")
        _FFPROBE_CHECKED = True

    if not _FFPROBE or not path:
        return None

    # stderr goes to /dev/null: a warning mixed into stdout used to make
    # float() fail. The timeout matters on a network share, where a damaged
    # file can keep ffprobe busy for minutes.
    code, out = run_with_timeout(
        [_FFPROBE, "-v", "error", "-show_format", path],
        timeout=PROBE_TIMEOUT_SEC)
    if code != 0 or not out:
        return None
    # "duration=25.000000" among other lines. Asking for this one value
    # (-show_entries) is shorter, but the ffprobe of 2012 (0.8) refuses it.
    match = re.search(r"^duration=\s*([0-9.]+)", to_text(out), re.M)
    try:
        value = float(match.group(1)) if match else 0
    except ValueError:
        return None
    return value if value > 0 else None


def has_ffprobe():
    global _FFPROBE, _FFPROBE_CHECKED
    if not _FFPROBE_CHECKED:
        _FFPROBE = which("ffprobe")
        _FFPROBE_CHECKED = True
    return bool(_FFPROBE)


def format_duration(seconds):
    """3725 -> '1:02:05', 125 -> '2:05'."""
    try:
        seconds = int(seconds)
    except (TypeError, ValueError):
        return "0:00"
    seconds = max(0, seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return "%d:%02d:%02d" % (hours, minutes, secs)
    return "%d:%02d" % (minutes, secs)


def format_short_duration(seconds):
    """Compact form for badges: '45s', '12m', '1h02m'."""
    try:
        seconds = int(seconds)
    except (TypeError, ValueError):
        return ""
    # Imported here: core.i18n itself imports this module for logging.
    from dornix_dashboard.core.i18n import _

    if seconds < 60:
        return _(u"{s}s").format(s=seconds)
    if seconds < 3600:
        return _(u"{m}m").format(m=seconds // 60)
    return _(u"{h}h{m:02d}m").format(h=seconds // 3600, m=(seconds % 3600) // 60)


# Never write an API key or token to the log file.
_SECRET_RE = re.compile(
    r"((?:appid|apikey|api_key|key|token|X-Plex-Token|Pw|password)=)[^&\s]+", re.I)


def player_volume():
    """PLAYER_VOLUME: the players' own volume, 0-100 (100 when unset or invalid)."""
    from dornix_dashboard import config  # here, so the helpers above never load the settings file

    try:
        return int(max(0, min(100, int(getattr(config, "PLAYER_VOLUME", 100)))))
    except (TypeError, ValueError):
        return 100


def redact_url(url):
    """The URL with every key, token or password replaced by ***."""
    return _SECRET_RE.sub(r"\1***", url or u"")


_MIXER_DEVICE = None


def run_mixer(args, devices, capture=False, timeout=3):
    """Run amixer against the first device that responds.

    PulseAudio is tried first, then bare ALSA, because minimal installs may
    not have Pulse at all. The device that worked is remembered, so the
    periodic volume poll costs one process instead of two.
    """
    global _MIXER_DEVICE
    order = list(devices)
    if _MIXER_DEVICE is not None and _MIXER_DEVICE in order:
        order.remove(_MIXER_DEVICE)
        order.insert(0, _MIXER_DEVICE)

    for device in order:
        cmd = ["amixer"] + list(device) + list(args)
        code, out = run_with_timeout(cmd, timeout, capture=True)
        if code == 0:
            _MIXER_DEVICE = device
            if capture:
                return out.decode("utf-8", "ignore") if out else None
            return True
    return None if capture else False
