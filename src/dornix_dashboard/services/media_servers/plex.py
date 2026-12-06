"""Plex Media Server as a media-server plugin.

Talks to the server directly on the local network with a token (see
"Finding an authentication token" in the Plex help) - no plex.tv account
calls. Files are played directly from their part URL, so nothing is
transcoded; progress and watched state go back through the timeline and
scrobble endpoints, as the Plex apps do.
"""

from __future__ import annotations

from urllib.parse import quote, urlencode

from dornix_dashboard import config
from dornix_dashboard.core import plugins
from dornix_dashboard.core.utils import get_logger
from dornix_dashboard.services.media_servers.base import MediaServer, episode_label, make_item
from dornix_dashboard.services.media_servers.jellyfin import device_id
from dornix_dashboard.services.network import request, request_json

log = get_logger("Plex")

LIBRARY_ID = "com.plexapp.plugins.library"
SECTION_TYPES = ("movie", "show")


class Plex(MediaServer):
    name = "plex"
    title = "Plex"

    def __init__(self, url, token, timeout=10):
        self.base = url.rstrip("/")
        self.token = token
        self.timeout = timeout

    @classmethod
    def from_config(cls, settings=config):
        url = (getattr(settings, "PLEX_URL", "") or "").strip()
        token = (getattr(settings, "PLEX_TOKEN", "") or "").strip()
        if not url:
            return None
        if not token:
            log.warning("PLEX_URL is set but PLEX_TOKEN is not; Plex is off")
            return None
        return cls(url, token, int(getattr(settings, "MEDIA_SERVER_TIMEOUT_SEC", 10) or 10))

    def _headers(self):
        return {
            "X-Plex-Token": self.token,
            "X-Plex-Client-Identifier": device_id(),
            "X-Plex-Product": "dornix-dashboard",
            "X-Plex-Device-Name": "dornix-dashboard",
        }

    def _url(self, path, **query):
        query = {k: v for k, v in query.items() if v is not None}
        return self.base + path + ("?" + urlencode(query) if query else "")

    def _get(self, path, **query):
        answer = request_json(self._url(path, **query), self._headers(), timeout=self.timeout)
        return (answer or {}).get("MediaContainer") or {}

    def _call(self, path, **query):
        request(self._url(path, **query), self._headers(), timeout=self.timeout)

    def _image(self, raw):
        thumb = raw.get("thumb") or raw.get("grandparentThumb") or raw.get("parentThumb")
        if not thumb:
            return None
        return self._url(
            "/photo/:/transcode",
            width=600,
            height=900,
            minSize=1,
            url=thumb,
            **{"X-Plex-Token": self.token},
        )

    def to_item(self, raw: dict) -> dict:
        kinds = {
            "movie": "movie",
            "show": "series",
            "season": "season",
            "episode": "episode",
            "clip": "video",
        }
        kind = kinds.get(raw.get("type"), "folder")
        duration = raw.get("duration")
        subtitle = ""
        if kind == "episode":
            subtitle = " ".join(
                part
                for part in (
                    raw.get("grandparentTitle") or "",
                    episode_label(raw.get("parentIndex"), raw.get("index")),
                )
                if part
            )
        item = make_item(
            self.name,
            raw.get("ratingKey") or raw.get("key"),
            kind,
            raw.get("title") or "",
            subtitle=subtitle,
            year=raw.get("year"),
            overview=raw.get("summary") or "",
            duration=duration / 1000.0 if duration else None,
            position=(raw.get("viewOffset") or 0) / 1000.0,
            watched=bool(raw.get("viewCount")),
            image=self._image(raw),
        )
        if kind in ("series", "season"):
            leaves, viewed = raw.get("leafCount") or 0, raw.get("viewedLeafCount") or 0
            item["watched"] = bool(leaves) and viewed >= leaves
        parts = [part for media in raw.get("Media") or [] for part in media.get("Part") or []]
        if parts:
            item["part"] = parts[0].get("key")
        return item

    def libraries(self):
        sections = self._get("/library/sections").get("Directory") or []
        return [
            make_item(self.name, section["key"], "library", section.get("title") or "")
            for section in sections
            if section.get("type") in SECTION_TYPES
        ]

    def children(self, item):
        if item["kind"] == "library":
            path = "/library/sections/%s/all" % quote(item["id"])
        else:
            path = "/library/metadata/%s/children" % quote(item["id"])
        metadata = self._get(path).get("Metadata") or []
        return [self.to_item(raw) for raw in metadata]

    def resume(self):
        metadata = self._get("/library/onDeck").get("Metadata") or []
        return [self.to_item(raw) for raw in metadata]

    def _part(self, item):
        if item.get("part"):
            return item["part"]
        metadata = self._get("/library/metadata/%s" % quote(item["id"])).get("Metadata") or []
        for raw in metadata:
            part = self.to_item(raw).get("part")
            if part:
                return part
        raise ValueError("Plex item %s has no file" % item["id"])

    def stream_url(self, item):
        return self._url(self._part(item), **{"X-Plex-Token": self.token})

    def report_progress(self, item, position, state):
        plex_state = {"started": "playing", "playing": "playing"}.get(state, state)
        if plex_state not in ("playing", "paused", "stopped"):
            plex_state = "playing"
        self._call(
            "/:/timeline",
            ratingKey=item["id"],
            key="/library/metadata/%s" % item["id"],
            state=plex_state,
            time=int(max(0, position) * 1000),
            duration=int((item.get("duration") or 0) * 1000),
        )

    def set_watched(self, item, watched):
        self._call(
            "/:/scrobble" if watched else "/:/unscrobble",
            key=item["id"],
            identifier=LIBRARY_ID,
        )


plugins.register("media_server", Plex)
