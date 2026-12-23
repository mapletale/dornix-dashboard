"""The interface every media-server plugin implements.

A server is browsed as a tree of items: libraries at the top, then films,
series, seasons and episodes (or plain folders). Each item is a plain
dict so the screen does not care which server it came from:

    {
        "id": "...",                 server's own id (opaque)
        "kind": "library" | "folder" | "movie" | "series" | "season" | "episode" | "video",
        "title": "...",
        "subtitle": "...",           e.g. "S01E02" or the series name
        "year": 2021 or None,
        "overview": "...",
        "duration": seconds or None,
        "position": seconds watched so far (0 = not started),
        "watched": bool,
        "playable": bool,            True for films, episodes, videos
        "image": URL of a poster or None (already includes the token),
        "server": the provider's name,
    }

A provider class has `name`, `title`, and:

    from_config(config) -> instance, or None when it is not set up
    libraries()                 -> [item]
    children(item)              -> [item]
    resume()                    -> [item]   (unfinished, most recent first)
    stream_url(item)            -> URL libVLC can open directly
    report_progress(item, position, state)   state: "playing" | "paused" | "stopped"
    set_watched(item, watched)

It registers itself with core.plugins.register("media_server", cls).
Every network call runs on a worker thread (see ServerWorker) and raises
services.network.HttpError on failure.
"""

from __future__ import annotations

import threading

from dornix_dashboard import config
from dornix_dashboard.core import mainthread, plugins
from dornix_dashboard.core.utils import get_logger

log = get_logger("MediaServers")

PLAYABLE_KINDS = ("movie", "episode", "video")


def make_item(server: str, item_id: str, kind: str, title: str, **extra) -> dict:
    item = {
        "id": str(item_id),
        "kind": kind,
        "title": title or "",
        "subtitle": "",
        "year": None,
        "overview": "",
        "duration": None,
        "position": 0,
        "watched": False,
        "playable": kind in PLAYABLE_KINDS,
        "image": None,
        "server": server,
    }
    item.update(extra)
    return item


def episode_label(season, episode) -> str:
    if season is not None and episode is not None:
        return "S%02dE%02d" % (int(season), int(episode))
    if episode is not None:
        return "E%02d" % int(episode)
    return ""


class MediaServer:
    """Base class: shared plumbing, no network code."""

    name = ""
    title = ""

    @classmethod
    def from_config(cls, settings=config):  # pragma: no cover - overridden
        return None

    def libraries(self) -> list[dict]:
        raise NotImplementedError

    def children(self, item: dict) -> list[dict]:
        raise NotImplementedError

    def resume(self) -> list[dict]:
        return []

    def stream_url(self, item: dict) -> str:
        raise NotImplementedError

    def report_progress(self, item: dict, position: float, state: str) -> None:
        """Best effort; a failure here must never interrupt playback."""

    def set_watched(self, item: dict, watched: bool) -> None:
        raise NotImplementedError


def configured_servers(settings=config) -> list[MediaServer]:
    """An instance of every provider the settings set up."""
    servers = []
    for provider in plugins.available("media_server"):
        try:
            server = provider.from_config(settings)
        except Exception:
            log.exception("Media server %s could not be set up", provider.name)
            continue
        if server is not None:
            servers.append(server)
    return servers


class ServerWorker:
    """Runs server calls one at a time off the Tk thread.

    call(fn, args, on_done, on_error): fn(*args) runs on a worker thread,
    then on_done(result) or on_error(exception) on the Tk thread. Calls
    queued while one runs replace each other, so a fast double tap does not
    load a folder twice; those with keep=True (a change on the server)
    always run, in order.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._queue = []
        self._busy = False

    def call(self, fn, args=(), on_done=None, on_error=None, keep=False):
        with self._lock:
            if not keep:
                self._queue = [job for job in self._queue if job[-1]]
            self._queue.append((fn, args, on_done, on_error, keep))
            if self._busy:
                return
            self._busy = True
        thread = threading.Thread(target=self._run, name="MediaServer")
        thread.daemon = True
        thread.start()

    def _run(self):
        while True:
            with self._lock:
                if not self._queue:
                    self._busy = False
                    return
                fn, args, on_done, on_error, _keep = self._queue.pop(0)
            try:
                result = fn(*args)
            except Exception as exc:
                log.warning("Media server call failed: %s", exc)
                if on_error:
                    mainthread.post(on_error, exc)
                continue
            if on_done:
                mainthread.post(on_done, result)


def report_async(server: MediaServer, item: dict, position: float, state: str) -> None:
    """Fire-and-forget progress report on its own thread."""
    if not getattr(config, "MEDIA_SERVER_REPORT_PROGRESS", True):
        return

    def run():
        try:
            server.report_progress(item, position, state)
        except Exception as exc:
            log.info("Progress report to %s failed: %s", server.name, exc)

    thread = threading.Thread(target=run, name="MediaServerReport")
    thread.daemon = True
    thread.start()
