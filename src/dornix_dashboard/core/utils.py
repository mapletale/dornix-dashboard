"""Shared helpers: logging, process control, media probing, formatting."""

import logging
import logging.handlers
import os
import re
import shutil
import subprocess

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"

logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)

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
            path, maxBytes=max_bytes, backupCount=backups
        )
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        logging.getLogger().addHandler(handler)
        _file_logging = True
        return True
    except Exception:
        logging.getLogger("Utils").exception("Could not open log file %s", path)
        return False


def run_with_timeout(cmd, timeout, capture=True):
    """Run *cmd* with a deadline.

    Returns ``(returncode, stdout bytes)``; returncode is ``None`` on
    timeout or when the program could not be started. Never raises.
    """
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None, b""
    except (OSError, ValueError, TypeError):
        return None, b""
    return proc.returncode, (proc.stdout or b"") if capture else b""


def which(cmd):
    """Locate an executable on PATH."""
    return shutil.which(cmd)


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
        [
            _FFPROBE,
            "-v",
            "error",
            "-show_format",
            path,
        ],
        timeout=PROBE_TIMEOUT_SEC,
    )
    if code != 0 or not out:
        return None
    # "duration=25.000000" among other lines. Asking for this one value
    # (-show_entries) is shorter, but an ffprobe from 2012 (0.8) refuses it.
    match = re.search(r"^duration=\s*([0-9.]+)", out.decode("utf-8", "replace"), re.M)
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
        return _("{s}s").format(s=seconds)
    if seconds < 3600:
        return _("{m}m").format(m=seconds // 60)
    return _("{h}h{m:02d}m").format(h=seconds // 3600, m=(seconds % 3600) // 60)


# Never write an API key or token to the log file.
_SECRET_RE = re.compile(
    r"((?:appid|apikey|api_key|key|token|X-Plex-Token|Pw|password)=)[^&\s]+", re.I
)


def player_volume():
    """PLAYER_VOLUME: the players' own volume, 0-100 (100 when unset or invalid)."""
    from dornix_dashboard import config  # here, so the helpers above never load the settings file

    try:
        return int(max(0, min(100, int(getattr(config, "PLAYER_VOLUME", 100)))))
    except (TypeError, ValueError):
        return 100


def redact_url(url):
    """The URL with every key, token or password replaced by ***."""
    return _SECRET_RE.sub(r"\1***", url or "")
