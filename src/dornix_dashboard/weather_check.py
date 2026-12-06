# -*- coding: utf-8 -*-
"""Check why the weather does not show, step by step.

Prints the Python and TLS versions, the place the weather is for, which
service the dashboard picks, and then tries each way of reaching each
service: Python's own HTTPS, curl, wget and plain http. Runs on Python
2.7 and 3. API keys are never printed.

    python tools/weather_check.py   (python2 in the 2.7 edition)
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import os
import ssl
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dornix_dashboard import config  # noqa: E402
from dornix_dashboard.core.utils import redact_url  # noqa: E402
from dornix_dashboard.services import http_tools, network, weather  # noqa: E402

try:
    from urllib import urlencode  # Python 2
except ImportError:
    from urllib.parse import urlencode


def say(text=""):
    text = text + "\n"
    if sys.version_info[0] == 2:  # a terminal over SSH may not be UTF-8
        text = text.encode("utf-8", "replace")
    sys.stdout.write(text)
    sys.stdout.flush()


def attempt(label, fetch):
    start = time.time()
    try:
        body = fetch()
        say("  OK    %-22s %d bytes, %.1f s" % (label, len(body or b""), time.time() - start))
        return body
    except Exception as exc:
        try:
            text = "%s" % (exc,)
        except Exception:
            text = repr(exc)
        text = redact_url(text)
        say("  FAIL  %-22s %s" % (label, text[:300]))
        return None


def python_only(url):
    # Python's own HTTPS, without the curl/wget fallback.
    request = network.urllib_request.Request(url, headers={"User-Agent": network.USER_AGENT})
    return network.urllib_request.urlopen(request, timeout=15).read()


def tool(name, url):
    fetch = http_tools._curl if name == "curl" else http_tools._wget

    def run():
        try:
            return fetch(url, {"User-Agent": network.USER_AGENT}, 15, True)
        except http_tools.ToolError as exc:
            if exc.status != "cert":
                raise
            say("        %s: certificate not verifiable, retrying without the check" % name)
            return fetch(url, {"User-Agent": network.USER_AGENT}, 15, False)

    return run


def main():
    say("Python %s" % sys.version.split()[0])
    say("TLS    %s; SNI %s" % (ssl.OPENSSL_VERSION, getattr(ssl, "HAS_SNI", False)))
    say("Tools  %s" % (", ".join(http_tools.available()) or "neither curl nor wget"))
    say("")
    say("Weather enabled:  %s" % config.WEATHER_ENABLED)
    say("City:             %r" % getattr(config, "WEATHER_CITY", None))
    say("Own coordinates:  %r" % (getattr(config, "WEATHER_COORDS", None),))
    say("Used location:    %r" % (getattr(config, "WEATHER_LOCATION", None),))
    say("Service setting:  %r" % getattr(config, "WEATHER_PROVIDER", "auto"))
    say("OpenWeatherMap key set: %s" % bool(getattr(config, "OWM_API_KEY", "")))
    if not config.WEATHER_ENABLED:
        say("The weather is switched off (WEATHER_ENABLED = False).")
        return 1
    provider = weather.choose_provider()
    say("Chosen:           %s" % (getattr(provider, "title", None) or "none"))
    say("")
    location = getattr(config, "WEATHER_LOCATION", None)
    if not location:
        say("No location: choose a city or set own coordinates in Settings > Weather.")
        return 1
    lat, lon = location

    meteo = "https://api.open-meteo.com/v1/forecast?" + urlencode(
        {"latitude": lat, "longitude": lon, "current": "temperature_2m"}
    )
    say("Open-Meteo:")
    attempt("Python HTTPS", lambda: python_only(meteo))
    for name in http_tools.available():
        attempt(name + " HTTPS", tool(name, meteo))
    attempt("Python plain http", lambda: python_only("http://" + meteo[len("https://") :]))

    key = getattr(config, "OWM_API_KEY", "")
    if key:
        owm = "https://api.openweathermap.org/data/2.5/weather?" + urlencode(
            {"lat": lat, "lon": lon, "appid": key}
        )
        say("")
        say("OpenWeatherMap (HTTP 401 = the key is wrong, revoked or not active yet):")
        attempt("Python HTTPS", lambda: python_only(owm))
        for name in http_tools.available():
            attempt(name + " HTTPS", tool(name, owm))

    say("")
    say("What the dashboard itself gets:")
    if provider is None:
        say("  no service chosen (see the messages above)")
        return 1
    worker = weather.WeatherWorker(provider=provider, start_thread=False)
    if worker.update_once():
        say("  OK    %s (from %s)" % (worker.data, provider.name))
        return 0
    say("  FAIL  see the warnings above")
    return 1


if __name__ == "__main__":
    sys.exit(main())
