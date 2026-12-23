"""Jellyfin (10.9 and later) as a media-server plugin.

Signs in with a user name and password (POST /Users/AuthenticateByName),
or uses an API key together with the user name. Paths follow the 10.9+
API, where the user is a query parameter (/Items?userId=...) rather than
part of the path. Files are played directly (/Videos/{id}/stream?static=true),
so the server never transcodes and the dashboard's own player handles
every format libVLC knows.
"""

from __future__ import annotations

import json
import threading
import uuid
from urllib.parse import quote, urlencode

from dornix_dashboard import config
from dornix_dashboard.core import plugins, state
from dornix_dashboard.core.utils import get_logger
from dornix_dashboard.services.media_servers.base import MediaServer, episode_label, make_item
from dornix_dashboard.services.network import HttpError, request, request_json

log = get_logger("Jellyfin")

TICKS_PER_SECOND = 10_000_000
CLIENT = "dornix-dashboard"
VERSION = "2.1"
ITEM_FIELDS = "Overview,ProductionYear,RunTimeTicks,UserData,ParentIndexNumber,IndexNumber"
MAX_ITEMS = 2000


def device_id() -> str:
    """A random id for this installation, kept across restarts."""
    saved = state.load("media_servers.json", {})
    if not isinstance(saved, dict):
        saved = {}
    if not saved.get("device_id"):
        saved["device_id"] = uuid.uuid4().hex
        state.save("media_servers.json", saved)
    return saved["device_id"]


class Jellyfin(MediaServer):
    name = "jellyfin"
    title = "Jellyfin"

    def __init__(self, url, user, password="", api_key="", timeout=10):
        self.base = url.rstrip("/")
        self.user = user
        self.password = password
        self.api_key = api_key
        self.timeout = timeout
        self.token = api_key or None
        self.user_id = None
        self._lock = threading.Lock()

    @classmethod
    def from_config(cls, settings=config):
        url = (getattr(settings, "JELLYFIN_URL", "") or "").strip()
        user = (getattr(settings, "JELLYFIN_USER", "") or "").strip()
        if not url:
            return None
        if not user:
            log.warning("JELLYFIN_URL is set but JELLYFIN_USER is not; Jellyfin is off")
            return None
        return cls(
            url,
            user,
            getattr(settings, "JELLYFIN_PASSWORD", "") or "",
            getattr(settings, "JELLYFIN_API_KEY", "") or "",
            int(getattr(settings, "MEDIA_SERVER_TIMEOUT_SEC", 10) or 10),
        )

    # -- requests ------------------------------------------------------------

    def _auth_header(self) -> dict:
        parts = [
            'Client="%s"' % CLIENT,
            'Device="%s"' % CLIENT,
            'DeviceId="%s"' % device_id(),
            'Version="%s"' % VERSION,
        ]
        if self.token:
            parts.append('Token="%s"' % self.token)
        return {"Authorization": "MediaBrowser " + ", ".join(parts)}

    def _get(self, path, **query):
        self._ensure_login()
        url = self.base + path
        if query:
            url += "?" + urlencode({k: v for k, v in query.items() if v is not None})
        return self._signed_in(lambda: request_json(url, self._auth_header(), timeout=self.timeout))

    def _signed_in(self, send):
        """send(), and once more after a new sign-in if the token expired."""
        try:
            return send()
        except HttpError as exc:
            if exc.status != 401 or self.api_key:
                raise
        with self._lock:
            self.token = None
            self.user_id = None
        self._ensure_login()
        return send()

    def _post(self, path, body=None, method="POST", **query):
        self._ensure_login()
        url = self.base + path
        if query:
            url += "?" + urlencode(query)
        data = json.dumps(body or {}).encode("utf-8")

        def send():
            headers = self._auth_header()
            headers["Content-Type"] = "application/json"
            return request(url, headers, data=data, method=method, timeout=self.timeout)

        return self._signed_in(send)

    def _ensure_login(self):
        with self._lock:
            if self.user_id:
                return
            if self.api_key:
                users = request_json(
                    self.base + "/Users", self._auth_header(), timeout=self.timeout
                )
                for user in users or []:
                    if (user.get("Name") or "").lower() == self.user.lower():
                        self.user_id = user["Id"]
                        return
                raise HttpError("Jellyfin has no user named %r" % self.user)
            headers = self._auth_header()
            headers["Content-Type"] = "application/json"
            body = json.dumps({"Username": self.user, "Pw": self.password}).encode("utf-8")
            answer = request_json(
                self.base + "/Users/AuthenticateByName",
                headers,
                data=body,
                timeout=self.timeout,
            )
            self.token = answer["AccessToken"]
            self.user_id = answer["User"]["Id"]
            log.info("Signed in to Jellyfin as %s", self.user)

    # -- items ---------------------------------------------------------------

    def _image(self, raw) -> str | None:
        tags = raw.get("ImageTags") or {}
        if "Primary" in tags:
            item_id = raw["Id"]
        elif raw.get("SeriesPrimaryImageTag") and raw.get("SeriesId"):
            item_id = raw["SeriesId"]
        else:
            return None
        return "%s/Items/%s/Images/Primary?%s" % (
            self.base,
            quote(item_id),
            urlencode({"maxHeight": 900, "quality": 85, "ApiKey": self.token or ""}),
        )

    def to_item(self, raw: dict) -> dict:
        kinds = {
            "Movie": "movie",
            "Series": "series",
            "Season": "season",
            "Episode": "episode",
            "Video": "video",
            "MusicVideo": "video",
            "CollectionFolder": "library",
            "UserView": "library",
            "Folder": "folder",
            "BoxSet": "folder",
        }
        kind = kinds.get(raw.get("Type"), "folder")
        if raw.get("IsFolder") is False and kind == "folder":
            kind = "video"
        data = raw.get("UserData") or {}
        ticks = raw.get("RunTimeTicks")
        subtitle = ""
        if kind == "episode":
            subtitle = " ".join(
                part
                for part in (
                    raw.get("SeriesName") or "",
                    episode_label(raw.get("ParentIndexNumber"), raw.get("IndexNumber")),
                )
                if part
            )
        return make_item(
            self.name,
            raw["Id"],
            kind,
            raw.get("Name") or "",
            subtitle=subtitle,
            year=raw.get("ProductionYear"),
            overview=raw.get("Overview") or "",
            duration=(ticks / TICKS_PER_SECOND) if ticks else None,
            position=(data.get("PlaybackPositionTicks") or 0) / TICKS_PER_SECOND,
            watched=bool(data.get("Played")),
            image=self._image(raw),
        )

    def libraries(self):
        self._ensure_login()
        answer = self._get("/UserViews", userId=self.user_id)
        return [self.to_item(raw) for raw in (answer or {}).get("Items") or []]

    def children(self, item):
        self._ensure_login()
        query = {
            "userId": self.user_id,
            "parentId": item["id"],
            "fields": ITEM_FIELDS,
            "sortBy": "SortName",
            "limit": MAX_ITEMS,
        }
        if item["kind"] == "season":
            query["sortBy"] = "ParentIndexNumber,IndexNumber,SortName"
        elif item["kind"] == "library":
            # Films and series themselves, not their files and seasons.
            query["recursive"] = "true"
            query["includeItemTypes"] = "Movie,Series,Video,MusicVideo"
        answer = self._get("/Items", **query)
        return [self.to_item(raw) for raw in (answer or {}).get("Items") or []]

    def resume(self):
        self._ensure_login()
        answer = self._get(
            "/UserItems/Resume",
            userId=self.user_id,
            fields=ITEM_FIELDS,
            mediaTypes="Video",
            limit=24,
        )
        return [self.to_item(raw) for raw in (answer or {}).get("Items") or []]

    def stream_url(self, item):
        self._ensure_login()
        return "%s/Videos/%s/stream?%s" % (
            self.base,
            quote(item["id"]),
            urlencode({"static": "true", "ApiKey": self.token or ""}),
        )

    def report_progress(self, item, position, state):
        body = {
            "ItemId": item["id"],
            "PositionTicks": int(max(0, position) * TICKS_PER_SECOND),
            "IsPaused": state == "paused",
            "CanSeek": True,
            "PlayMethod": "DirectPlay",
        }
        path = {
            "playing": "/Sessions/Playing/Progress",
            "paused": "/Sessions/Playing/Progress",
            "started": "/Sessions/Playing",
            "stopped": "/Sessions/Playing/Stopped",
        }.get(state, "/Sessions/Playing/Progress")
        self._post(path, body)

    def set_watched(self, item, watched):
        self._ensure_login()
        self._post(
            "/UserPlayedItems/%s" % quote(item["id"]),
            method="POST" if watched else "DELETE",
            userId=self.user_id,
        )


plugins.register("media_server", Jellyfin)
