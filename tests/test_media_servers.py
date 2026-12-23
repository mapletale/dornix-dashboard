"""Jellyfin and Plex plugins against an in-process look-alike server."""

import types

import pytest
from media_server import PLEX_TOKEN, TOKEN, FakeServer

from dornix_dashboard.services.media_servers import base
from dornix_dashboard.services.media_servers.base import (
    ServerWorker,
    configured_servers,
    episode_label,
)
from dornix_dashboard.services.media_servers.jellyfin import Jellyfin
from dornix_dashboard.services.media_servers.plex import Plex
from dornix_dashboard.services.network import HttpError
from helpers import wait_for


@pytest.fixture
def server(sandbox, monkeypatch):
    # Talk to 127.0.0.1 directly even when a proxy is configured.
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    with FakeServer() as fake:
        yield fake


def jellyfin(server, **kwargs):
    values = dict(url=server.base + "/jf/", user="anna", password="secret")
    values.update(kwargs)
    return Jellyfin(**values)


def test_episode_label():
    assert episode_label(1, 2) == "S01E02" and episode_label(None, 7) == "E07"
    assert episode_label(None, None) == ""


def test_from_config():
    settings = types.SimpleNamespace(
        JELLYFIN_URL="http://jf:8096",
        JELLYFIN_USER="",
        PLEX_URL="http://plex:32400",
        PLEX_TOKEN="t",
        MEDIA_SERVER_TIMEOUT_SEC=5,
    )
    assert Jellyfin.from_config(settings) is None  # no user: off, with a warning
    plex = Plex.from_config(settings)
    assert plex.base == "http://plex:32400" and plex.timeout == 5
    assert [s.name for s in configured_servers(settings)] == ["plex"]
    assert configured_servers(types.SimpleNamespace()) == []


def test_jellyfin_browse_play_and_report(server):
    jf = jellyfin(server)
    libraries = jf.libraries()
    assert [(i["title"], i["kind"]) for i in libraries] == [
        ("Movies", "library"),
        ("Shows", "library"),
    ]
    login = server.requests[0]
    assert login["path"] == "/jf/Users/AuthenticateByName"
    assert 'Client="dornix-dashboard"' in login["headers"]["Authorization"]
    assert server.requests[1]["query"]["userId"] == "u1"

    (film,) = jf.children(libraries[0])
    assert film["kind"] == "movie" and film["playable"] and film["year"] == 2016
    assert film["duration"] == 6960 and film["position"] == 600 and not film["watched"]
    assert "ApiKey=" + TOKEN in film["image"]
    browse = server.requests[-1]["query"]
    assert browse["recursive"] == "true" and "Movie" in browse["includeItemTypes"]

    (show,) = jf.children(libraries[1])
    (season,) = jf.children(show)
    (episode,) = jf.children(season)
    assert episode["subtitle"] == "Dark S01E01" and episode["watched"]
    assert "ParentIndexNumber" in server.requests[-1]["query"]["sortBy"]

    assert [i["id"] for i in jf.resume()] == ["m1"]
    url = jf.stream_url(film)
    assert url.startswith(server.base + "/jf/Videos/m1/stream?") and "static=true" in url

    jf.report_progress(film, 61.5, "paused")
    report = server.requests[-1]
    assert report["path"] == "/jf/Sessions/Playing/Progress"
    assert report["body"]["PositionTicks"] == 615_000_000 and report["body"]["IsPaused"]
    jf.report_progress(film, 70, "stopped")
    assert server.requests[-1]["path"] == "/jf/Sessions/Playing/Stopped"
    jf.set_watched(film, True)
    assert server.requests[-1]["method"] == "POST"
    jf.set_watched(film, False)
    assert server.requests[-1]["method"] == "DELETE"
    assert server.requests[-1]["path"] == "/jf/UserPlayedItems/m1"
    # Signed in once for the whole session.
    assert sum(r["path"].endswith("AuthenticateByName") for r in server.requests) == 1


def test_jellyfin_signs_in_again_when_the_token_expires(server):
    jf = jellyfin(server)
    jf.libraries()
    jf.token = "expired"
    jf.libraries()
    assert sum(r["path"].endswith("AuthenticateByName") for r in server.requests) == 2
    assert jf.token == TOKEN


def test_jellyfin_wrong_password_and_api_key(server):
    with pytest.raises(HttpError) as failure:
        jellyfin(server, password="wrong").libraries()
    assert failure.value.status == 401
    del server.requests[:]
    jf = jellyfin(server, password="", api_key="api-key")
    assert len(jf.libraries()) == 2 and jf.user_id == "u1"
    assert not any(r["path"].endswith("AuthenticateByName") for r in server.requests)
    with pytest.raises(HttpError):
        jellyfin(server, user="nobody", api_key="api-key").libraries()


def test_plex_browse_play_and_report(server):
    plex = Plex(server.base + "/plex", PLEX_TOKEN)
    libraries = plex.libraries()
    assert [i["title"] for i in libraries] == ["Films"]  # music sections are left out
    (film,) = plex.children(libraries[0])
    assert film["title"] == "Heat" and film["duration"] == 10200 and film["position"] == 60
    assert film["image"].startswith(server.base + "/plex/photo/:/transcode?")
    assert plex.stream_url(film) == (
        server.base + "/plex/library/parts/7/file.mkv?X-Plex-Token=" + PLEX_TOKEN
    )
    assert plex.resume() == []
    plex.report_progress(film, 12.3, "started")
    timeline = server.requests[-1]
    assert timeline["path"] == "/plex/:/timeline"
    assert timeline["query"]["state"] == "playing" and timeline["query"]["time"] == "12300"
    plex.set_watched(film, True)
    assert server.requests[-1]["path"] == "/plex/:/scrobble"
    assert server.requests[-1]["query"]["key"] == "42"
    plex.set_watched(film, False)
    assert server.requests[-1]["path"] == "/plex/:/unscrobble"


def test_plex_bad_token(server):
    with pytest.raises(HttpError) as failure:
        Plex(server.base + "/plex", "wrong").libraries()
    assert failure.value.status == 401


def test_tokens_never_reach_the_log(server, caplog):
    jf = jellyfin(server)
    jf.libraries()
    with pytest.raises(HttpError):
        Plex(server.base + "/plex", "wrong-secret-token").libraries()
    text = caplog.text
    assert TOKEN not in text and "secret" not in text and "wrong-secret-token" not in text


def test_worker_runs_off_thread_and_reports_on_tk_thread():
    worker, results, errors = ServerWorker(), [], []
    worker.call(lambda x: x * 2, (21,), results.append, errors.append)
    assert wait_for(lambda: results == [42])

    def fail():
        raise HttpError("down")

    worker.call(fail, (), results.append, errors.append)
    assert wait_for(lambda: len(errors) == 1)


def test_report_async_can_be_switched_off(monkeypatch):
    calls = []
    fake = types.SimpleNamespace(name="x", report_progress=lambda *a: calls.append(a))
    monkeypatch.setattr(base.config, "MEDIA_SERVER_REPORT_PROGRESS", False, raising=False)
    base.report_async(fake, {}, 1, "playing")
    assert calls == []
    monkeypatch.setattr(base.config, "MEDIA_SERVER_REPORT_PROGRESS", True, raising=False)
    base.report_async(fake, {}, 1, "playing")
    assert wait_for(lambda: calls == [({}, 1, "playing")])


def test_a_change_is_sent_again_after_a_new_sign_in(server):
    jf = jellyfin(server)
    film = jf.children(jf.libraries()[0])[0]
    jf.token = "expired"
    jf.set_watched(film, True)
    assert jf.token == TOKEN


def test_worker_never_drops_a_change():
    import threading

    worker, done, gate = ServerWorker(), [], threading.Event()
    worker.call(gate.wait, (5,))
    worker.call(done.append, ("folder 1",))
    worker.call(done.append, ("watched",), keep=True)
    worker.call(done.append, ("folder 2",))
    gate.set()
    assert wait_for(lambda: len(done) == 2)
    assert done == ["watched", "folder 2"]


class _Player:
    last_failed = False

    def play(self, _url, **kwargs):
        self.finish = kwargs["on_finished"]
        return True


@pytest.fixture
def screen(monkeypatch):
    import tkinter

    from dornix_dashboard.ui.views import servers_view

    reports, marks = [], []
    monkeypatch.setattr(
        servers_view, "report_async", lambda _s, _i, at, what: reports.append((what, at))
    )
    fake = types.SimpleNamespace(
        name="x",
        title="X",
        libraries=list,
        stream_url=lambda item: "http://nas/film",
        set_watched=lambda item, watched: marks.append(watched),
    )
    view = servers_view.ServersView(tkinter.Tk(), [fake], _Player())
    item = base.make_item("x", "1", "movie", "Film", position=600, duration=3600)
    view.show_detail(item)
    return view, fake, item, reports, marks


def test_a_film_that_does_not_open_keeps_its_place(screen):
    view, fake, item, reports, marks = screen
    view._start(fake, item, "http://nas/film", 600)
    view.player.last_failed = True
    view.player.finish(0, False, 0)
    assert item["position"] == 600 and not item["watched"] and not marks
    assert reports[-1] == ("stopped", 600)
    # The same when libVLC calls it the end of a file without a length.
    view.player.last_failed = False
    view._start(fake, item, "http://nas/film", 600)
    view.player.finish(0, True, 0)
    assert item["position"] == 600 and not item["watched"]


def test_play_can_be_pressed_again_after_an_error(screen):
    view, _fake, _item, _reports, _marks = screen
    view.btn_play.set_enabled(False)
    view._failed_action("down")
    assert view.btn_play.enabled


def test_a_late_poster_is_not_shown_for_another_item(screen):
    view, _fake, _item, _reports, _marks = screen
    view._poster_for = "1"
    view.show_detail(None)
    view._show_poster("1", object())
    assert view._poster is None
