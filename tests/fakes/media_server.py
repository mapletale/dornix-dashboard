"""A tiny in-process Jellyfin + Plex look-alike for the plugin tests.

Answers just the endpoints the plugins use, with fixed data, and records
every request (method, path, query, headers, body) for assertions.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

TOKEN = "jf-token-123"
PLEX_TOKEN = "plex-token-456"

JF_ITEMS = {
    "lib-movies": [
        {
            "Id": "m1",
            "Name": "Arrival",
            "Type": "Movie",
            "ProductionYear": 2016,
            "Overview": "Linguist meets heptapods.",
            "RunTimeTicks": 6960 * 10_000_000,
            "UserData": {"PlaybackPositionTicks": 600 * 10_000_000, "Played": False},
            "ImageTags": {"Primary": "abc"},
        }
    ],
    "lib-shows": [{"Id": "s1", "Name": "Dark", "Type": "Series", "IsFolder": True}],
    "s1": [{"Id": "season1", "Name": "Season 1", "Type": "Season", "IsFolder": True}],
    "season1": [
        {
            "Id": "e1",
            "Name": "Secrets",
            "Type": "Episode",
            "SeriesName": "Dark",
            "ParentIndexNumber": 1,
            "IndexNumber": 1,
            "UserData": {"Played": True},
        }
    ],
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8") if payload is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _record(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        url = urlparse(self.path)
        entry = {
            "method": self.command,
            "path": url.path,
            "query": {k: v[0] for k, v in parse_qs(url.query).items()},
            "headers": dict(self.headers),
            "body": json.loads(body) if body else None,
        }
        self.server.requests.append(entry)
        return entry

    def do_GET(self):
        self._route(self._record())

    def do_POST(self):
        self._route(self._record())

    def do_DELETE(self):
        self._route(self._record())

    def _jf_authorised(self, entry):
        auth = entry["headers"].get("Authorization", "")
        return 'Token="%s"' % TOKEN in auth or 'Token="api-key"' in auth

    def _image(self):
        data = getattr(self.server, "poster", None)
        if not data:
            return self._send(None, 404)
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        return None

    def _route(self, entry):
        path, query = entry["path"], entry["query"]
        if "/Images/Primary" in path or path == "/plex/photo/:/transcode":
            return self._image()
        # -- Jellyfin --
        if path == "/jf/Users/AuthenticateByName":
            if entry["body"] == {"Username": "anna", "Pw": "secret"}:
                return self._send({"AccessToken": TOKEN, "User": {"Id": "u1"}})
            return self._send({"error": "bad"}, 401)
        if path.startswith("/jf/"):
            if not self._jf_authorised(entry):
                return self._send(None, 401)
            if path == "/jf/Users":
                return self._send([{"Name": "Anna", "Id": "u1"}])
            if path == "/jf/UserViews":
                return self._send(
                    {
                        "Items": [
                            {"Id": "lib-movies", "Name": "Movies", "Type": "CollectionFolder"},
                            {"Id": "lib-shows", "Name": "Shows", "Type": "CollectionFolder"},
                        ]
                    }
                )
            if path == "/jf/Items":
                return self._send({"Items": JF_ITEMS.get(query.get("parentId"), [])})
            if path == "/jf/UserItems/Resume":
                return self._send({"Items": JF_ITEMS["lib-movies"]})
            if path.startswith(("/jf/Sessions/Playing", "/jf/UserPlayedItems/")):
                return self._send(None, 204)
        # -- Plex --
        if path.startswith("/plex/"):
            if entry["headers"].get("X-Plex-Token") != PLEX_TOKEN:
                return self._send(None, 401)
            if path == "/plex/library/sections":
                return self._send(
                    {
                        "MediaContainer": {
                            "Directory": [
                                {"key": "1", "title": "Films", "type": "movie"},
                                {"key": "2", "title": "Music", "type": "artist"},
                            ]
                        }
                    }
                )
            if path == "/plex/library/sections/1/all":
                return self._send(
                    {
                        "MediaContainer": {
                            "Metadata": [
                                {
                                    "ratingKey": "42",
                                    "title": "Heat",
                                    "type": "movie",
                                    "year": 1995,
                                    "duration": 10200000,
                                    "viewOffset": 60000,
                                    "thumb": "/library/metadata/42/thumb/1",
                                    "Media": [{"Part": [{"key": "/library/parts/7/file.mkv"}]}],
                                }
                            ]
                        }
                    }
                )
            if path == "/plex/library/onDeck":
                return self._send({"MediaContainer": {"Metadata": []}})
            if path in ("/plex/:/timeline", "/plex/:/scrobble", "/plex/:/unscrobble"):
                return self._send(None, 200)
        return self._send({"error": "not found"}, 404)


class FakeServer:
    def __init__(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.requests = []
        self.httpd.poster = None  # PNG bytes for poster requests (QA screenshots)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def base(self):
        return "http://127.0.0.1:%d" % self.httpd.server_address[1]

    @property
    def requests(self):
        return self.httpd.requests

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()
