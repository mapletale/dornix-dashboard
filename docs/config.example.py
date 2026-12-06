# Personal settings for dornix-dashboard.
#
# Most of these can also be changed on the Settings screen, which writes
# them to the end of this same file.
#
# Copy this file to ~/.config/dornix-dashboard/config.py (Windows:
# %APPDATA%\dornix-dashboard\config.py) and edit it; "dornix-dashboard
# --paths" prints the exact place. Only the lines you change need to be
# here; everything else keeps the defaults. "dornix-dashboard --init-config"
# writes a longer file that lists every setting, commented out.

# --- Media folders --------------------------------------------------------
VIDEO_DIR = "~/Videos"  # contains Movies/ and Series/
# MOVIES_SUBDIR = "Films"           # other names for the two folders
# SERIES_SUBDIR = "TV"
# MOVIES_DIR = "/mnt/nas/films"     # or point at them directly
# SERIES_DIR = "/mnt/nas/tv"
MUSIC_DIR = "~/Music"
# RECIPES_DIR = "~/Documents/recipes"
# DATA_DIR = "~/dashboard-data"     # default: the per-user data folder

# --- Language -------------------------------------------------------------
# LANGUAGE = "ru"                   # "auto" follows the system; "en", "ru"...
# LOCALE_DIR = "~/my-translations"  # extra or improved .po files

# --- Screen ---------------------------------------------------------------
FULLSCREEN = True
# WINDOW_SIZE = "1280x720"          # used when FULLSCREEN is False
# SCREEN_SIZE = "1920x1080"         # only if the size is detected wrongly
# UI_SCALE = 1.25                   # bigger or smaller than automatic
# ICON_STYLE = "ascii"              # if icons show as empty boxes

# --- Idle and night screens ----------------------------------------------
# IDLE_SCREEN_AFTER_MIN = 10        # big clock (and photos) when nobody touches it
# IDLE_PHOTOS_DIR = "~/Pictures/Frame"
# IDLE_PHOTO_INTERVAL_SEC = 60
# NIGHT_MODE = "schedule"           # "off", "schedule" or "sun" (needs the weather location)
# NIGHT_FROM = "22:30"
# NIGHT_TO = "06:30"
# NIGHT_SCREEN_OFF_AFTER_MIN = 30   # 0 keeps the dim clock on all night

# --- Alarm clock and sleep timer ---------------------------------------------
# ALARMS = [
#     ("07:00", "1-5", "Jazz"),     # weekdays, wake up to this station
#     ("09:00", "6,7", ""),         # weekends, the last station played
# ]
# ALARM_FADE_IN_SEC = 60
# ALARM_SNOOZE_MIN = 9
# SLEEP_TIMER_CHOICES = [15, 30, 60, 90]

# --- Weather --------------------------------------------------------------
# Open-Meteo needs no key and is used by default; with an OpenWeatherMap
# key (https://openweathermap.org/api) that service is used instead.
# WEATHER_CITY = "london"           # a city id from core/cities.py
# WEATHER_COORDS = (51.5074, -0.1278)  # any other place (when WEATHER_CITY is None)
# OWM_API_KEY = "your-key"          # or export OWM_API_KEY=...
# WEATHER_PROVIDER = "open-meteo"   # "auto", "open-meteo", "owm" or a plugin
# WEATHER_UNITS = "metric"
# WEATHER_LANG = "auto"

# --- News -----------------------------------------------------------------
# RSS_FEEDS = ["https://example.com/rss.xml"]
# RSS_FEEDS.append("https://another.example/feed")

# --- Radio ----------------------------------------------------------------
# RADIO_STATIONS = [
#     ("Jazz", "https://example.com/jazz.mp3"),
# ]

# --- Timers ---------------------------------------------------------------
# TIMERS = [3, 5, (4, "Soft eggs"), 10, 20, 45]
# TIMER_QUICK_LABELS = ["Pasta", "Eggs", "Oven", "Tea"]

# --- Playback -------------------------------------------------------------
# VIDEO_AUDIO_LANGUAGE = "ru"       # preferred audio track, when a file has several
# VIDEO_SUBTITLE_LANGUAGE = "en"    # "" = subtitles off unless chosen
# SUBTITLE_ENCODING = "cp1251"      # for old .srt files
# MUSIC_REPEAT = "all"              # "off", "all" or "one"

# --- Network streams (Video > STREAM) ----------------------------------------
# STREAM_URLS = [
#     ("Living room PC", "http://192.168.1.10:8080/stream"),
#     ("Camera", "rtsp://192.168.1.20:554/live"),
# ]
# STREAM_NETWORK_CACHING_MS = 3000  # more buffer for a weak Wi-Fi
# STREAM_HISTORY_SIZE = 10          # recent addresses to keep, 0 = none
# STREAM_VLC_OPTIONS = [":http-reconnect"]

# --- Sound ----------------------------------------------------------------
# PLAYER_VOLUME = 100              # players' own level at every start (0-100)
# VOLUME_CONTROL = False            # hide the volume buttons
# MIXER_CONTROL = "PCM"             # amixer control name on some cards

# --- VLC ------------------------------------------------------------------
# VLC_DIR = "~/vlc-3.0.21"           # an unpacked VLC, if none is installed

# --- Session --------------------------------------------------------------
# EXIT_COMMAND = "i3-msg exit"      # adds an "Exit session" button
# DISABLE_SCREEN_BLANKING = False
# START_VIEW = "video"
# ENABLED_VIEWS = ["home", "video", "music", "timers", "system"]
# PLUGINS_DIR = "~/dashboard-plugins"  # extra providers (see README)

# --- Media servers (optional) -------------------------------------------------
# JELLYFIN_URL = "http://192.168.1.10:8096"
# JELLYFIN_USER = "anna"
# JELLYFIN_PASSWORD = "..."          # or JELLYFIN_API_KEY
# PLEX_URL = "http://192.168.1.10:32400"
# PLEX_TOKEN = "..."

# --- Calendar (optional: pip install ".[calendar]") ----------------------------
# CALENDAR_URLS = ["https://calendar.google.com/calendar/ical/.../basic.ics"]
# CALENDAR_DAYS = 7
