# -*- coding: utf-8 -*-
"""Network streams for the Video screen: "Open network stream", as in VLC.

A stronger PC can serve a film over the network (VLC's own "Stream"
output, ffmpeg, OBS, a camera, an IPTV playlist) and the dashboard plays
it with its own player. This module holds the part that needs no
interface: checking an address, the list of recent addresses, and the
libvlc options that apply to a network stream.

Addresses are what VLC accepts: http(s), HLS (.m3u8), RTSP, RTP/UDP
(including multicast "udp://@239.0.0.1:1234"), RTMP, SRT, MMS, FTP, SMB
and SFTP. A bare "host:port/path" is taken as http. Local files are not
streams and are refused here: they belong in the library.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import re
import threading
import time

try:
    from urlparse import urlsplit, urlunsplit
except ImportError:  # Python 3, for development checks
    from urllib.parse import urlsplit, urlunsplit

from dornix_dashboard import config
from dornix_dashboard.core import state
from dornix_dashboard.core.i18n import _
from dornix_dashboard.core.compat import string_types, to_text
from dornix_dashboard.core.utils import get_logger, redact_url

log = get_logger("Streams")

STATE_FILE = "streams.json"
MAX_URL = 2000
MAX_NAME = 80

# Schemes libvlc 3 opens through its network access modules.
SCHEMES = (
    "http",
    "https",
    "rtsp",
    "rtsps",
    "rtp",
    "udp",
    "rtmp",
    "rtmps",
    "srt",
    "mms",
    "mmsh",
    "ftp",
    "ftps",
    "smb",
    "sftp",
)

# Options a settings file may pass to libvlc for each stream: the
# ":name=value" form libvlc takes per media, a conservative character set.
_OPTION_RE = re.compile(r"^:[a-z0-9][a-z0-9-]*(=[A-Za-z0-9_.,:/@+-]*)?$")
_SCHEME_RE = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*)://")
_BARE_HOST_RE = re.compile(r"^[A-Za-z0-9.-]+(:\d{1,5})?(/.*)?$")


class StreamError(ValueError):
    """An address that cannot be played; to_text() is a message for the user."""


def normalize_url(text):
    """The address ready for libvlc, or StreamError with a readable reason.

    Spaces around it are dropped, a bare "192.168.1.5:8080/live" becomes
    "http://192.168.1.5:8080/live", and the scheme is lowercased.
    """
    url = to_text(text).strip()
    if not url:
        raise StreamError(_("Type the address of a stream"))
    if len(url) > MAX_URL:
        raise StreamError(_("The address is too long"))
    if any(character.isspace() for character in url):
        raise StreamError(_("An address cannot contain spaces"))

    match = _SCHEME_RE.match(url)
    if match is None:
        if url.lower().startswith(("file:", "/", "~", "\\")) or re.match(r"^[A-Za-z]:\\", url):
            raise StreamError(_("This is a file, not a stream: add it to the library instead"))
        if not _BARE_HOST_RE.match(url):
            raise StreamError(_("Not a stream address, e.g. http://192.168.1.5:8080/live"))
        url = "http://" + url
        match = _SCHEME_RE.match(url)

    scheme = match.group(1).lower()
    if scheme == "file":
        raise StreamError(_("This is a file, not a stream: add it to the library instead"))
    if scheme not in SCHEMES:
        raise StreamError(_("Unsupported address type: {scheme}://").format(scheme=scheme))
    url = scheme + url[len(match.group(1)) :]

    rest = url[len(scheme) + 3 :]
    # udp://@:1234 and rtp://@239.0.0.1:5004 have no host before the @:
    # that is how VLC spells "listen" and is fine.
    if not rest or rest in ("@", "/"):
        raise StreamError(_("The address has no host"))
    return url


def display_url(url):
    """The address for the screen and the log: passwords and tokens hidden."""
    url = to_text(url)
    try:
        parts = urlsplit(url)
    except ValueError:
        return redact_url(url)
    netloc = parts.netloc
    if "@" in netloc:
        userinfo, _sep, host = netloc.rpartition("@")
        if ":" in userinfo:
            user = userinfo.split(":", 1)[0]
            netloc = "%s:***@%s" % (user, host)
            url = urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
    return redact_url(url)


def default_name(url):
    """A short label for an address: host and the last part of the path."""
    try:
        parts = urlsplit(to_text(url))
    except ValueError:
        return to_text(url)[:MAX_NAME]
    try:
        port = parts.port
    except ValueError:
        port = None
    host = parts.hostname or ""
    if port:
        host = "%s:%d" % (host, port)
    tail = [piece for piece in parts.path.split("/") if piece]
    label = host + ("/" + tail[-1] if tail else "")
    if label and parts.scheme not in ("http", "https"):
        # "RTSP cam/live", "UDP :1234": the kind of stream says a lot.
        label = "%s %s" % (parts.scheme.upper(), label)
    return (label or display_url(url))[:MAX_NAME]


def caching_ms():
    """STREAM_NETWORK_CACHING_MS, kept within what libvlc accepts."""
    try:
        value = int(getattr(config, "STREAM_NETWORK_CACHING_MS", 1000))
    except (TypeError, ValueError):
        log.warning("STREAM_NETWORK_CACHING_MS is not a number; using 1000")
        return 1000
    return max(0, min(60000, value))


def valid_option(option):
    """True for a per-media libvlc option such as ":http-reconnect"."""
    return bool(_OPTION_RE.match(to_text(option).strip()))


def media_options(url):
    """libvlc per-media options for one stream."""
    options = [":network-caching=%d" % caching_ms()]
    if url.startswith(("rtsp://", "rtsps://")) and getattr(config, "STREAM_RTSP_TCP", True):
        # Over Wi-Fi, RTP over UDP loses packets and the picture breaks up;
        # interleaving it in the TCP connection is what VLC users switch on.
        options.append(":rtsp-tcp")
    for option in getattr(config, "STREAM_VLC_OPTIONS", None) or ():
        option = to_text(option).strip()
        if valid_option(option):
            options.append(option)
        else:
            log.warning("Ignoring STREAM_VLC_OPTIONS entry %r", option)
    return options


def saved_streams():
    """STREAM_URLS from the settings: [(name, url)], invalid ones skipped."""
    found = []
    for entry in getattr(config, "STREAM_URLS", None) or ():
        if isinstance(entry, (tuple, list)) and len(entry) == 2:
            name, url = entry
        else:
            name, url = None, entry
        if not isinstance(url, string_types):
            log.warning("Ignoring STREAM_URLS entry %r: not an address", entry)
            continue
        try:
            url = normalize_url(url)
        except StreamError as error:
            log.warning("Ignoring STREAM_URLS entry %r: %s", display_url(url), error)
            continue
        found.append((to_text(name).strip()[:MAX_NAME] if name else default_name(url), url))
    return found


class StreamHistory(object):
    """Recently played addresses, newest first, in DATA_DIR/streams.json."""

    def __init__(self, persist=True, limit=None):
        self.persist = persist
        self._lock = threading.Lock()
        self.items = []
        self._limit = limit
        if persist:
            self._load()

    @property
    def limit(self):
        value = self._limit
        if value is None:
            value = getattr(config, "STREAM_HISTORY_SIZE", 10)
        try:
            return max(0, int(value))
        except (TypeError, ValueError):
            return 10

    def _load(self):
        data = state.load(STATE_FILE, {})
        items = []
        for raw in data.get("recent", []) if isinstance(data, dict) else []:
            if not isinstance(raw, dict):
                continue
            try:
                url = normalize_url(raw.get("url"))
            except StreamError:
                continue
            items.append(
                {
                    "url": url,
                    "name": to_text(raw.get("name") or default_name(url))[:MAX_NAME],
                    "played": float(raw.get("played") or 0),
                }
            )
        self.items = items[: self.limit]

    def _save(self):
        if self.persist:
            with self._lock:
                data = [dict(item) for item in self.items]
            state.save(STATE_FILE, {"recent": data})

    def recent(self):
        with self._lock:
            return [dict(item) for item in self.items]

    def remember(self, url, name=None, now=None):
        """Put an address at the top of the list (moving it if present)."""
        limit = self.limit
        with self._lock:
            previous = None
            for item in self.items:
                if item["url"] == url:
                    previous = item
                    break
            if previous is not None:
                self.items.remove(previous)
            label = to_text(name).strip() if name else ""
            if not label:
                label = previous["name"] if previous else default_name(url)
            self.items.insert(
                0,
                {"url": url, "name": label[:MAX_NAME], "played": now or time.time()},
            )
            del self.items[limit:]
        self._save()

    def forget(self, url):
        with self._lock:
            before = len(self.items)
            self.items = [item for item in self.items if item["url"] != url]
            changed = len(self.items) != before
        if changed:
            self._save()
        return changed

    def clear(self):
        with self._lock:
            self.items = []
        self._save()
