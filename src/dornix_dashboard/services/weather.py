# -*- coding: utf-8 -*-
"""Weather: current conditions, the next hours and the next days.

Where the numbers come from is a provider (see core/plugins.py). Two ship
with the program:

* ``open-meteo`` - open-meteo.com, free for non-commercial use and needs
  no key or account at all. The default when no OpenWeatherMap key is set.
* ``owm`` - OpenWeatherMap, with a free API key.

Every provider returns the same report (WeatherProvider.fetch), so the
status bar, the home screen and the idle screen never know which one is
in use. Condition codes follow OpenWeatherMap's icon codes ("01" clear
... "50" mist), which config.WEATHER_ICONS / WEATHER_LABELS are keyed by.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import collections
import datetime
import threading
import time
from dornix_dashboard.core.compat import urlencode

from dornix_dashboard import config
from dornix_dashboard.core import plugins
from dornix_dashboard.core.i18n import N_, NC_, _, current_language
from dornix_dashboard.core.utils import get_logger
from dornix_dashboard.services.network import HttpError, request_json

log = get_logger("Weather")

AQI_CONTEXT = "air quality"
AQI_LABELS = {
    1: NC_("air quality", "Good"),
    2: NC_("air quality", "Fair"),
    3: NC_("air quality", "Moderate"),
    4: NC_("air quality", "Poor"),
    5: NC_("air quality", "Very poor"),
}

# config.WEATHER_LABELS, listed here so the translation tools see them.
CONDITION_LABELS = (
    N_("Clear"),
    N_("Fair"),
    N_("Cloudy"),
    N_("Overcast"),
    N_("Showers"),
    N_("Rain"),
    N_("Storm"),
    N_("Snow"),
    N_("Mist"),
)

# After a failure, try again sooner than the normal interval, so a router
# that rebooted does not leave the weather missing for an hour.
RETRY_AFTER_FAILURE_SEC = 120


def condition_label(code):
    return _(config.WEATHER_LABELS.get(code, config.WEATHER_LABEL_UNKNOWN))


def condition_icon(code):
    return config.WEATHER_ICONS.get(code, config.WEATHER_ICON_UNKNOWN)


def weather_language():
    """Two-letter code for the provider's descriptions."""
    language = getattr(config, "WEATHER_LANG", "auto") or "auto"
    if language == "auto":
        language = current_language()
    return language.split("_")[0]


# -- providers ---------------------------------------------------------------


class WeatherProvider(object):
    """Interface of a weather source.

    fetch() runs on a worker thread and returns a dict:

        {
          "current": {"temp": 3.4, "code": "04", "description": "..."},
          "hourly": [{"time": epoch, "temp": 2.1, "code": "10", "pop": 60}, ...],
          "daily":  [{"date": datetime.date, "min": -1, "max": 4, "code": "13",
                      "pop": 80}, ...],
          "sunrise": epoch or None, "sunset": epoch or None,
          "aqi": 1..5 or None,
        }

    "pop" is the chance of rain in percent (or None). Raise any exception
    on failure; the worker logs it and tries again later.
    """

    name = ""
    title = ""
    needs_key = False

    def fetch(self, latitude, longitude, units, language):
        raise NotImplementedError


def _daily_from_hourly(entries):
    """3-hourly forecast -> one entry per day (min, max, most common code)."""
    days = collections.OrderedDict()
    for entry in entries:
        day = datetime.date.fromtimestamp(entry["time"])
        days.setdefault(day, []).append(entry)
    daily = []
    for day, items in days.items():
        temps = [item["temp"] for item in items if item.get("temp") is not None]
        if not temps:
            continue
        # The daytime condition describes a day better than the night's.
        daytime = [i for i in items if 9 <= datetime.datetime.fromtimestamp(i["time"]).hour <= 18]
        codes = collections.Counter(item["code"] for item in (daytime or items) if item["code"])
        pops = [item["pop"] for item in items if item.get("pop") is not None]
        daily.append(
            {
                "date": day,
                "min": min(temps),
                "max": max(temps),
                "code": codes.most_common(1)[0][0] if codes else None,
                "pop": max(pops) if pops else None,
            }
        )
    return daily


class OpenWeatherMap(WeatherProvider):
    name = "owm"
    title = "OpenWeatherMap"
    needs_key = True

    BASE = "https://api.openweathermap.org/data/2.5/"

    def _get(self, endpoint, **params):
        params["appid"] = config.OWM_API_KEY
        return request_json(self.BASE + endpoint + "?" + urlencode(params))

    def fetch(self, latitude, longitude, units, language):
        common = {"lat": latitude, "lon": longitude, "units": units, "lang": language}
        now = self._get("weather", **common)
        condition = (now.get("weather") or [{}])[0]
        report = {
            "current": {
                "temp": float(now["main"]["temp"]),
                # Icon codes look like "01d" or "04n"; the trailing letter
                # is day or night, which the symbols do not distinguish.
                "code": (condition.get("icon") or "")[:2] or None,
                "description": (condition.get("description") or "").capitalize(),
            },
            "hourly": [],
            "daily": [],
            "sunrise": (now.get("sys") or {}).get("sunrise"),
            "sunset": (now.get("sys") or {}).get("sunset"),
            "aqi": None,
        }
        try:
            forecast = self._get("forecast", **common)
            hourly = []
            for entry in forecast.get("list") or []:
                weather = (entry.get("weather") or [{}])[0]
                pop = entry.get("pop")
                hourly.append(
                    {
                        "time": int(entry["dt"]),
                        "temp": float(entry["main"]["temp"]),
                        "code": (weather.get("icon") or "")[:2] or None,
                        "pop": int(round(float(pop) * 100)) if pop is not None else None,
                    }
                )
            report["hourly"] = hourly
            report["daily"] = _daily_from_hourly(hourly)
        except (HttpError, KeyError, TypeError, ValueError, AttributeError) as exc:
            log.warning("Forecast unavailable: %s", exc)
        try:
            air = self._get("air_pollution", lat=latitude, lon=longitude)
            entries = air.get("list") or []
            if entries:
                report["aqi"] = int(entries[0]["main"]["aqi"])
        except (HttpError, KeyError, TypeError, ValueError, AttributeError) as exc:
            log.info("Air quality unavailable: %s", exc)
        return report


# WMO weather interpretation codes (Open-Meteo) -> OpenWeatherMap icon codes.
WMO_CODES = {
    0: "01",
    1: "02",
    2: "03",
    3: "04",
    45: "50",
    48: "50",
    51: "09",
    53: "09",
    55: "09",
    56: "09",
    57: "09",
    61: "10",
    63: "10",
    65: "10",
    66: "10",
    67: "10",
    71: "13",
    73: "13",
    75: "13",
    77: "13",
    80: "09",
    81: "09",
    82: "09",
    85: "13",
    86: "13",
    95: "11",
    96: "11",
    99: "11",
}


def european_aqi_level(value):
    """European AQI (0..100+) -> the 1..5 scale the status bar uses."""
    if value is None:
        return None
    value = float(value)
    for level, limit in ((1, 20), (2, 40), (3, 60), (4, 80)):
        if value <= limit:
            return level
    return 5


def _json_plain_http_too(url):
    """request_json(), and over plain http when no HTTPS connection can be
    made at all (an old system without curl or wget). Open-Meteo answers on
    both and needs no key, so nothing secret travels unencrypted."""
    try:
        return request_json(url)
    except HttpError as exc:
        if exc.status is not None or not url.startswith("https://"):
            raise
        log.warning("No HTTPS connection (%s); trying plain http", exc)
        return request_json("http://" + url[len("https://") :])


class OpenMeteo(WeatherProvider):
    name = "open-meteo"
    title = "Open-Meteo"
    needs_key = False

    URL = "https://api.open-meteo.com/v1/forecast"
    AIR_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"

    def fetch(self, latitude, longitude, units, language):
        params = {
            "latitude": latitude,
            "longitude": longitude,
            "current": "temperature_2m,weather_code",
            "hourly": "temperature_2m,weather_code,precipitation_probability",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
            "precipitation_probability_max,sunrise,sunset",
            "timezone": "auto",
            "timeformat": "unixtime",
            "forecast_days": 6,
        }
        if units == "imperial":
            params["temperature_unit"] = "fahrenheit"
        data = _json_plain_http_too(self.URL + "?" + urlencode(params))
        return self.parse(data, self._air(latitude, longitude))

    def _air(self, latitude, longitude):
        try:
            query = urlencode(
                {"latitude": latitude, "longitude": longitude, "current": "european_aqi"}
            )
            data = _json_plain_http_too(self.AIR_URL + "?" + query)
            return european_aqi_level((data.get("current") or {}).get("european_aqi"))
        except (HttpError, TypeError, ValueError, AttributeError) as exc:
            log.info("Air quality unavailable: %s", exc)
            return None

    @staticmethod
    def parse(data, aqi=None):
        current = data["current"]
        code = WMO_CODES.get(int(current.get("weather_code", -1)))
        report = {
            "current": {
                "temp": float(current["temperature_2m"]),
                "code": code,
                "description": condition_label(code),
            },
            "hourly": [],
            "daily": [],
            "sunrise": None,
            "sunset": None,
            "aqi": aqi,
        }
        hourly = data.get("hourly") or {}
        now = time.time() - 3600
        for stamp, temp, wmo, pop in zip(
            hourly.get("time") or [],
            hourly.get("temperature_2m") or [],
            hourly.get("weather_code") or [],
            hourly.get("precipitation_probability") or [],
        ):
            if stamp < now or temp is None:
                continue
            report["hourly"].append(
                {
                    "time": int(stamp),
                    "temp": float(temp),
                    "code": WMO_CODES.get(int(wmo)) if wmo is not None else None,
                    "pop": int(pop) if pop is not None else None,
                }
            )
        daily = data.get("daily") or {}
        rows = zip(
            daily.get("time") or [],
            daily.get("temperature_2m_min") or [],
            daily.get("temperature_2m_max") or [],
            daily.get("weather_code") or [],
            daily.get("precipitation_probability_max") or [],
        )
        for stamp, low, high, wmo, pop in rows:
            if low is None or high is None:
                continue
            report["daily"].append(
                {
                    "date": datetime.date.fromtimestamp(stamp + 12 * 3600),
                    "min": float(low),
                    "max": float(high),
                    "code": WMO_CODES.get(int(wmo)) if wmo is not None else None,
                    "pop": int(pop) if pop is not None else None,
                }
            )
        sunrise, sunset = daily.get("sunrise") or [], daily.get("sunset") or []
        # None in the polar day and night.
        if sunrise and sunset and sunrise[0] is not None and sunset[0] is not None:
            report["sunrise"], report["sunset"] = int(sunrise[0]), int(sunset[0])
        return report


plugins.register("weather", OpenMeteo)
plugins.register("weather", OpenWeatherMap)


def choose_provider():
    """The provider config asks for, or None (with the reason logged)."""
    name = getattr(config, "WEATHER_PROVIDER", "auto") or "auto"
    if name == "auto":
        name = "owm" if getattr(config, "OWM_API_KEY", "") else "open-meteo"
        if name == "owm":
            first = plugins.get("weather", "owm")
            second = plugins.get("weather", "open-meteo")
            if first and second:
                return _WithFallback(first(), second())
    provider = plugins.get("weather", name)
    if provider is None:
        log.error(
            "Unknown weather provider %r (known: %s)", name, ", ".join(plugins.names("weather"))
        )
        return None
    if provider.needs_key and name == "owm" and not getattr(config, "OWM_API_KEY", ""):
        log.error("The OpenWeatherMap provider needs OWM_API_KEY")
        return None
    return provider()


class _WithFallback(WeatherProvider):
    """Automatic choice with a key: OpenWeatherMap, and Open-Meteo whenever
    that fails (a revoked key, a new key not active yet, an outage)."""

    def __init__(self, first, second):
        self.first, self.second = first, second
        self.name = first.name
        self.title = first.title
        self.needs_key = False
        self._failing = False

    def fetch(self, latitude, longitude, units, language):
        try:
            report = self.first.fetch(latitude, longitude, units, language)
            self.name = self.first.name
            self._failing = False
            return report
        except Exception as exc:
            if not self._failing:
                log.warning("%s failed (%s); using %s", self.first.title, exc, self.second.title)
            self._failing = True
            self.name = self.second.name
            return self.second.fetch(latitude, longitude, units, language)


# -- the worker --------------------------------------------------------------


class WeatherWorker(object):
    """Polls the provider in the background; the screens read its fields."""

    def __init__(self, provider=None, start_thread=True):
        self.data = ""
        self.temperature = None
        self.description = ""
        self.icon_code = None
        self.aqi = None
        self.aqi_label = ""
        self.hourly = []
        self.daily = []
        self.sunrise = None
        self.sunset = None
        # When the numbers above were last refreshed (time.time()), so the
        # screen can tell a current reading from one hours old.
        self.updated_at = None
        self.provider = None
        self._listeners = []

        if not config.WEATHER_ENABLED:
            return
        self.provider = provider or choose_provider()
        if self.provider is None or not start_thread:
            return
        thread = threading.Thread(target=self._loop, name="Weather")
        thread.daemon = True
        thread.start()

    @property
    def enabled(self):
        return self.provider is not None

    def add_listener(self, callback):
        """callback() after each successful update, on the worker thread."""
        self._listeners.append(callback)

    def age(self):
        """Seconds since the last successful update, or None."""
        if self.updated_at is None:
            return None
        return max(0, time.time() - self.updated_at)

    def is_stale(self):
        """True when the reading is older than two refresh intervals."""
        age = self.age()
        return age is not None and age > 2 * max(60, config.WEATHER_REFRESH_SEC)

    def unit_symbol(self):
        return "°C" if config.WEATHER_UNITS == "metric" else "°F"

    def upcoming_hours(self, count=6, step_hours=3):
        """Forecast points from now on, at least `step_hours` apart."""
        result, last = [], None
        now = time.time()
        for entry in self.hourly:
            if entry["time"] < now - 1800:
                continue
            if last is not None and entry["time"] - last < step_hours * 3600 - 60:
                continue
            result.append(entry)
            last = entry["time"]
            if len(result) >= count:
                break
        return result

    def upcoming_days(self, count=4):
        today = datetime.date.today()
        return [day for day in self.daily if day["date"] >= today][:count]

    def update_once(self):
        """Fetch one report and publish it. Returns True on success."""
        try:
            lat, lon = config.WEATHER_LOCATION
            report = self.provider.fetch(lat, lon, config.WEATHER_UNITS, weather_language())
            self.apply(report)
            return True
        except Exception as exc:
            log.warning("Weather update failed (%s): %s", self.provider.name, exc)
            return False

    def apply(self, report):
        current = report["current"]
        self.temperature = int(round(current["temp"]))
        self.icon_code = current.get("code")
        self.description = current.get("description") or condition_label(self.icon_code)
        self.hourly = list(report.get("hourly") or [])
        self.daily = list(report.get("daily") or [])
        self.sunrise = report.get("sunrise")
        self.sunset = report.get("sunset")
        aqi = report.get("aqi")
        if aqi:
            self.aqi = aqi
            self.aqi_label = AQI_LABELS.get(aqi, "")
        self.data = "%d%s  %s" % (self.temperature, self.unit_symbol(), self.description)
        self.updated_at = time.time()
        for callback in list(self._listeners):
            try:
                callback()
            except Exception:
                log.exception("Weather listener raised")

    def _loop(self):
        while True:
            if self.update_once():
                time.sleep(config.WEATHER_REFRESH_SEC)
            else:
                time.sleep(min(RETRY_AFTER_FAILURE_SEC, config.WEATHER_REFRESH_SEC))
