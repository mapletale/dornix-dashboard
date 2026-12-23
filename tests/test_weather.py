# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

import time

import pytest

from dornix_dashboard import config
from dornix_dashboard.services import weather
from dornix_dashboard.services.weather import OpenMeteo, choose_provider, european_aqi_level


def payload():
    now = int(time.time()) // 3600 * 3600
    return {
        "current": {"temperature_2m": -3.4, "weather_code": 71},
        "hourly": {
            "time": [now - 7200, now, now + 3600],
            "temperature_2m": [1, -2.5, None],
            "weather_code": [0, 3, 61],
            "precipitation_probability": [0, 20, 80],
        },
        "daily": {
            "time": [now - now % 86400],
            "temperature_2m_min": [-8],
            "temperature_2m_max": [-1],
            "weather_code": [71],
            "precipitation_probability_max": [90],
            "sunrise": [now - 3600],
            "sunset": [now + 3600],
        },
    }


def test_open_meteo_parse():
    report = OpenMeteo.parse(payload(), aqi=2)
    assert report["current"]["temp"] == -3.4 and report["current"]["code"]
    assert report["current"]["description"]
    # The hour already gone and the one without a temperature are skipped.
    assert [h["temp"] for h in report["hourly"]] == [-2.5]
    assert report["daily"][0]["min"] == -8 and report["daily"][0]["pop"] == 90
    assert report["aqi"] == 2 and report["sunrise"] < report["sunset"]


def test_aqi_levels():
    assert [european_aqi_level(v) for v in (None, 0, 20, 21, 55, 80, 81, 400)] == [
        None,
        1,
        1,
        2,
        3,
        4,
        5,
        5,
    ]


def test_choose_provider(monkeypatch):
    monkeypatch.setattr(config, "WEATHER_PROVIDER", "auto", raising=False)
    monkeypatch.setattr(config, "OWM_API_KEY", "", raising=False)
    assert isinstance(choose_provider(), OpenMeteo)
    monkeypatch.setattr(config, "OWM_API_KEY", "abc", raising=False)
    assert choose_provider().name == "owm"
    monkeypatch.setattr(config, "WEATHER_PROVIDER", "owm", raising=False)
    monkeypatch.setattr(config, "OWM_API_KEY", "", raising=False)
    assert choose_provider() is None
    monkeypatch.setattr(config, "WEATHER_PROVIDER", "nonsense", raising=False)
    assert choose_provider() is None


def test_weather_language(monkeypatch):
    monkeypatch.setattr(config, "WEATHER_LANG", "de_AT", raising=False)
    assert weather.weather_language() == "de"


def test_auto_falls_back_to_open_meteo_when_owm_fails(monkeypatch):
    monkeypatch.setattr(config, "WEATHER_PROVIDER", "auto", raising=False)
    monkeypatch.setattr(config, "OWM_API_KEY", "revoked", raising=False)
    provider = choose_provider()

    def refused(*args):
        raise weather.HttpError("HTTP 401", 401)

    monkeypatch.setattr(provider.first, "fetch", refused)
    monkeypatch.setattr(provider.second, "fetch", lambda *args: {"current": {"temp": 1.0}})
    assert provider.fetch(1, 2, "metric", "en") == {"current": {"temp": 1.0}}
    assert provider.name == "open-meteo"


def test_open_meteo_tries_plain_http_without_any_https(monkeypatch):
    asked = []

    def fake(url):
        asked.append(url)
        if url.startswith("https:"):
            raise weather.HttpError("handshake failure")
        return {"ok": True}

    monkeypatch.setattr(weather, "request_json", fake)
    assert weather._json_plain_http_too("https://api.open-meteo.com/v1/x?a=1") == {"ok": True}
    assert asked[-1] == "http://api.open-meteo.com/v1/x?a=1"

    def refused(url):
        raise weather.HttpError("HTTP 400", 400)

    monkeypatch.setattr(weather, "request_json", refused)
    with pytest.raises(weather.HttpError):
        weather._json_plain_http_too("https://api.open-meteo.com/v1/x")


def test_polar_day_has_no_sunrise():
    report = OpenMeteo.parse({
        "current": {"temperature_2m": 1, "weather_code": 0},
        "daily": {"sunrise": [None], "sunset": [None]},
    })
    assert report["sunrise"] is None and report["sunset"] is None


def test_news_thread_survives_a_bad_setting(monkeypatch):
    from dornix_dashboard.services import news

    monkeypatch.setattr(config, "NEWS_ENABLED", False)
    worker = news.NewsWorker()
    monkeypatch.setattr(config, "RSS_FEEDS", [None])
    naps = []

    def sleep(seconds):
        naps.append(seconds)
        if len(naps) == 2:
            raise SystemExit

    monkeypatch.setattr(news.time, "sleep", sleep)
    with pytest.raises(SystemExit):
        worker._loop()
    assert len(naps) == 2
