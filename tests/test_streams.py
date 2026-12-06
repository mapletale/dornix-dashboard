# -*- coding: utf-8 -*-
"""Network streams: address checks, recent list, libvlc options, the STREAM tab."""

from __future__ import absolute_import, division, print_function, unicode_literals

import pytest

from dornix_dashboard import config
from dornix_dashboard.core import mainthread, streams
from dornix_dashboard.core.streams import StreamError, StreamHistory, normalize_url
from dornix_dashboard.core.compat import to_text


@pytest.mark.parametrize(
    "typed, expected",
    [
        ("http://192.168.1.10:8080/stream", "http://192.168.1.10:8080/stream"),
        ("  HTTPS://tv.example/live.m3u8 ", "https://tv.example/live.m3u8"),
        ("rtsp://cam.local:554/h264", "rtsp://cam.local:554/h264"),
        ("udp://@239.0.0.1:1234", "udp://@239.0.0.1:1234"),
        ("udp://@:1234", "udp://@:1234"),
        ("rtp://@:5004", "rtp://@:5004"),
        ("srt://10.0.0.2:9000", "srt://10.0.0.2:9000"),
        ("192.168.1.5:8080/live", "http://192.168.1.5:8080/live"),
        ("pc.local", "http://pc.local"),
        ("smb://nas/Films/a.mkv", "smb://nas/Films/a.mkv"),
    ],
)
def test_addresses_vlc_accepts(typed, expected):
    assert normalize_url(typed) == expected


@pytest.mark.parametrize(
    "typed",
    [
        "",
        "   ",
        "http://host/a b",
        "file:///home/me/film.mkv",
        "/home/me/film.mkv",
        "C:\\Films\\a.mkv",
        "javascript://alert",
        "http://",
        "udp://@",
        "not an address",
        "http://x/" + "a" * 3000,
    ],
)
def test_addresses_refused_with_a_reason(typed):
    with pytest.raises(StreamError) as error:
        normalize_url(typed)
    assert to_text(error.value)


def test_display_hides_passwords_and_tokens():
    shown = streams.display_url("rtsp://admin:s3cret@cam:554/live?token=abc")
    assert "s3cret" not in shown and "abc" not in shown
    assert shown.startswith("rtsp://admin:***@cam:554/live")


def test_default_names():
    assert streams.default_name("http://192.168.1.10:8080/stream") == "192.168.1.10:8080/stream"
    assert streams.default_name("udp://@239.0.0.1:1234") == "UDP 239.0.0.1:1234"
    assert streams.default_name("udp://@:1234") == "UDP :1234"


def test_media_options(monkeypatch):
    monkeypatch.setattr(config, "STREAM_NETWORK_CACHING_MS", 3000, raising=False)
    monkeypatch.setattr(config, "STREAM_RTSP_TCP", True, raising=False)
    monkeypatch.setattr(
        config, "STREAM_VLC_OPTIONS", [":http-reconnect", "--evil; rm -rf /"], raising=False
    )
    assert streams.media_options("http://h/x") == [":network-caching=3000", ":http-reconnect"]
    assert ":rtsp-tcp" in streams.media_options("rtsp://h/x")
    monkeypatch.setattr(config, "STREAM_NETWORK_CACHING_MS", "lots", raising=False)
    assert streams.media_options("http://h/x")[0] == ":network-caching=1000"
    monkeypatch.setattr(config, "STREAM_NETWORK_CACHING_MS", 10**9, raising=False)
    assert streams.media_options("http://h/x")[0] == ":network-caching=60000"


def test_saved_streams_skip_bad_entries(monkeypatch):
    monkeypatch.setattr(
        config,
        "STREAM_URLS",
        [("PC", "http://pc:8080/s"), "rtsp://cam/live", ("Bad", "file:///x"), 42],
        raising=False,
    )
    assert streams.saved_streams() == [
        ("PC", "http://pc:8080/s"),
        ("RTSP cam/live", "rtsp://cam/live"),
    ]


def test_history_order_limit_and_persistence(sandbox):
    history = StreamHistory(limit=3)
    for index in range(5):
        history.remember("http://h/%d" % index, now=index)
    assert [item["url"] for item in history.recent()] == ["http://h/4", "http://h/3", "http://h/2"]
    history.remember("http://h/2", name="Kitchen", now=9)
    assert history.recent()[0] == {"url": "http://h/2", "name": "Kitchen", "played": 9}
    # A name given once is kept when the address is played again unnamed.
    history.remember("http://h/2", now=10)
    assert history.recent()[0]["name"] == "Kitchen"

    again = StreamHistory(limit=3)
    assert [item["url"] for item in again.recent()] == ["http://h/2", "http://h/4", "http://h/3"]
    assert again.forget("http://h/4") and not again.forget("http://h/4")
    again.clear()
    assert StreamHistory().recent() == []


def test_history_zero_keeps_nothing(sandbox):
    history = StreamHistory(limit=0)
    history.remember("http://h/1")
    assert history.recent() == []


def test_history_survives_a_damaged_file(sandbox):
    from dornix_dashboard.core import state

    state.save(streams.STATE_FILE, {"recent": [{"url": "file:///x"}, "junk", {"url": "pc:80"}]})
    assert [item["url"] for item in StreamHistory().recent()] == ["http://pc:80"]


def test_player_passes_options_and_reports_failure(sandbox):
    from test_videoplayer import FakeRoot

    from dornix_dashboard.core.videoplayer import VideoController

    controller = VideoController(FakeRoot())
    got = []
    assert controller.play(
        "http://h/live",
        on_finished=lambda *a: got.append(a),
        media_options=[":network-caching=500"],
    )
    assert controller.player.media.options == [":network-caching=500"]
    controller.player.em.fire("error")
    mainthread.drain()
    assert got and controller.last_failed
    controller.play("http://h/live", on_finished=lambda *a: None)
    assert controller.last_failed is False
