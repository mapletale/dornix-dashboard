# Dornix Dashboard guide
Everything about using and configuring the dashboard. Installing,
updating and removing it is in [INSTALL.md](../INSTALL.md).

## Configuration

The easiest way is the **Settings** button at the foot of the menu: it
shows every common setting, checks what you type, and saves it to your
personal settings file (below). Changes apply after a restart, which the
screen offers right away.

`config.py` holds the defaults and is part of the program, so don't edit
it. Your own settings go in a separate file, which only needs the values
you change. The first one found is used:

1. `$DASHBOARD_CONFIG` or `--config FILE`
2. `config.py` in the per-user settings folder:
   - Linux: `~/.config/dornix-dashboard/` (`$XDG_CONFIG_HOME` is honoured)
   - Windows: `%APPDATA%\dornix-dashboard\`
   - macOS: `~/Library/Application Support/dornix-dashboard/`
3. `config_local.py` in the folder of a source checkout started with
   `run.py` (the layout of versions before 3.0)

`dornix-dashboard --paths` shows the exact paths. The first start writes
`~/.config/dornix-dashboard/config.py` with every setting listed and
commented out; remove the `#` in front of a line and change its value.
`dornix-dashboard --init-config` writes it on demand, and
[`docs/config.example.py`](config.example.py) is a short starting point
with the settings people usually change.

When a newer version adds settings, they are appended to your file on
its first start, commented out and with their defaults, under a dated
header; nothing you wrote is changed and a backup is kept next to it
(`config.py.bak-<version>`). Set `CONFIG_AUTO_UPGRADE = False` (or start
with `--no-config-upgrade`) to leave the file alone.

The file is plain Python, so it can also extend a default:
`RSS_FEEDS.append("https://...")`. A mistake in it is reported and the
defaults are used.

| Setting | Meaning |
|---|---|
| `VIDEO_DIR`, `MOVIES_SUBDIR`, `SERIES_SUBDIR` | where the video library is |
| `MOVIES_DIR`, `SERIES_DIR` | the two folders directly (e.g. on two shares) |
| `MUSIC_DIR`, `RECIPES_DIR` | music, recipes |
| `DATA_DIR`, `STATE_DIR`, `CACHE_DIR` | where the program keeps its own files (see [INSTALL.md](../INSTALL.md#where-everything-lives)) |
| `FULLSCREEN`, `WINDOW_SIZE`, `SCREEN_SIZE` | window mode and layout size |
| `UI_SCALE` | `"auto"` or a number such as `1.25` |
| `TK_SCALING` | font DPI; the default makes text look the same on every PC |
| `ICON_STYLE` | `"ascii"` if icons render as empty boxes |
| `LANGUAGE`, `LOCALE_DIR` | interface language (`"auto"` = the system's) |
| `WEATHER_CITY` or `WEATHER_COORDS`, `WEATHER_PROVIDER`, `OWM_API_KEY` | weather: place (one of 229 cities, or coordinates), source, key (OpenWeatherMap only) |
| `HOME_SHOW_FORECAST` | the forecast strip on the news screen |
| `IDLE_SCREEN_AFTER_MIN`, `IDLE_PHOTOS_DIR` | idle clock, and photos behind it |
| `NIGHT_MODE`, `NIGHT_FROM`, `NIGHT_TO`, `NIGHT_SCREEN_OFF_AFTER_MIN` | night clock and screen off |
| `ALARMS`, `ALARM_*`, `SLEEP_TIMER_CHOICES` | alarm clock and sleep timer |
| `TIMERS`, `TIMER_QUICK_LABELS` | timer tiles (`(4, "Soft eggs")` names one) and the names offered |
| `STREAM_URLS`, `STREAM_HISTORY_SIZE`, `STREAM_NETWORK_CACHING_MS`, `STREAM_RTSP_TCP`, `STREAM_VLC_OPTIONS` | network streams |
| `VIDEO_AUDIO_LANGUAGE`, `VIDEO_SUBTITLE_LANGUAGE`, `SUBTITLE_ENCODING` | track choice |
| `MUSIC_REPEAT`, `MUSIC_RESUME`, `MUSIC_SHOW_COVERS` | music player |
| `JELLYFIN_*`, `PLEX_URL`, `PLEX_TOKEN` | media servers |
| `CALENDAR_URLS`, `CALENDAR_DAYS` | calendar feeds |
| `PLUGINS_DIR` | your own plugins |
| `RSS_FEEDS`, `RADIO_STATIONS` | news and radio |
| `VOLUME_CONTROL` | `"auto"` (shown if a mixer tool exists), `True`, `False` |
| `MIXER_BACKENDS` | order to try: `wpctl`, `pactl`, `amixer`, `osascript` |
| `HOTKEYS`, `GLOBAL_HOTKEYS` | keyboard shortcuts |
| `DISABLE_SCREEN_BLANKING` | keep the display on while running (default on) |
| `EXIT_COMMAND` | adds an "Exit session" button (e.g. `"i3-msg exit"`) |
| `ENABLED_VIEWS`, `START_VIEW` | which screens, in which order |
| `VLC_DIR` | an unpacked VLC to use instead of the installed one |

Paths may use `~`; a relative path is relative to the settings file's
folder. Where the program keeps its database, thumbnails, favourites and
log is listed in [INSTALL.md](../INSTALL.md#where-everything-lives).

**Never put a key, password or token in `config.py` or commit it.** Use
the personal file (or `OWM_API_KEY` in the environment). The log never
shows them.

## Languages

The interface follows `LANGUAGE`: `"auto"` takes the system's language,
or name one (`"ru"`). English, Russian, Ukrainian, German, French, Spanish, Italian,
Portuguese and Polish ship in `src/dornix_dashboard/core/locale/` (the
last seven are machine-assisted translations: corrections are welcome). A
translation is a plain gettext `.po` file read directly, so a new language
needs no build step:

```bash
python tools/i18n.py update de     # creates or refreshes src/dornix_dashboard/core/locale/de.po
# translate it in any editor or Poedit, then:
python tools/i18n.py check de      # untranslated lines and broken {placeholders}
```

Put a `.po` file in `LOCALE_DIR` to add or override a language without
touching the program. Untranslated lines are shown in English.

## Media servers

Set `JELLYFIN_URL` with `JELLYFIN_USER` and either `JELLYFIN_PASSWORD` or
an API key (`JELLYFIN_API_KEY`, from the Jellyfin dashboard), and/or
`PLEX_URL` with `PLEX_TOKEN` (see "Finding an authentication token" in
the Plex help). A **Servers** screen then appears. Files play directly
from the server with the dashboard's own player; progress and "watched"
go back to the server (`MEDIA_SERVER_REPORT_PROGRESS`). Jellyfin 10.9 or
later is needed.

## Calendar

`pip install ".[calendar]"`, then list your feeds in `CALENDAR_URLS`:
Google Calendar's "secret address in iCal format", a Nextcloud, Outlook
or iCloud share link (`webcal://` works), or a local `.ics` file. The
coming days appear beside the news; repeating events are expanded.

## Plugins

Weather, media servers and calendars are providers. Built-in ones:
`open-meteo`, `owm`, `jellyfin`, `plex`, `ics`. To add one, drop a `.py`
file in `PLUGINS_DIR` (default: `~/.local/share/dornix-dashboard/plugins`). Plugins written for
versions before 3.0 (`from core import plugins`) keep working:

```python
from dornix_dashboard.core import plugins
from dornix_dashboard.services.weather import WeatherProvider


class MyWeather(WeatherProvider):
    name = "my-weather"
    title = "My weather station"

    def fetch(self, latitude, longitude, units, language):
        return {
            "current": {"temp": 21.5, "code": "01", "description": "Clear"},
            "hourly": [],
            "daily": [],
            "sunrise": None,
            "sunset": None,
            "aqi": None,
        }


plugins.register("weather", MyWeather)
```

and set `WEATHER_PROVIDER = "my-weather"`. The interfaces are documented
in `src/dornix_dashboard/services/weather.py`, `src/dornix_dashboard/services/media_servers/base.py` and
`src/dornix_dashboard/services/calendar_ics.py`. A plugin that fails to load is reported on
the System screen and never stops the dashboard.

## Network streams

Video > STREAM plays what another computer streams. Type the address and
press Play, or tap one from the saved or recent list. Any address VLC opens
works: `http://`/`https://` (including HLS `.m3u8`), `rtsp://`,
`udp://@:1234` and multicast `udp://@239.0.0.1:1234`, `rtp://`, `rtmp://`,
`srt://`, `mms://`, `ftp://`, `smb://`, `sftp://`. A bare
`192.168.1.10:8080/stream` is taken as http.

On the other computer, VLC's *Media > Stream* (HTTP output, MPEG-TS) or
ffmpeg does the serving, e.g.:

```bash
ffmpeg -re -i film.mkv -c copy -f mpegts udp://DASHBOARD_IP:1234   # then play udp://@:1234
```

Addresses to keep go in `STREAM_URLS` (or Settings > Streams). Passwords
in an address are hidden on screen and in the log. Over Wi-Fi a larger
`STREAM_NETWORK_CACHING_MS` (2000-5000) gives smoother playback; RTSP uses
TCP unless `STREAM_RTSP_TCP = False`.

## Media layout

```
Videos/                     VIDEO_DIR
  Movies/                   MOVIES_SUBDIR (or MOVIES_DIR anywhere)
    Some Film (2011)/
      film.mkv
      poster.jpg            optional; any image in the folder works
      movie.json            optional TMDB-style metadata
  Series/                   SERIES_SUBDIR (or SERIES_DIR anywhere)
    Some Series/
      poster.jpg
      Season 1/
        S01E01 - Pilot.mkv
```

Each folder under `Series/` is one series. Seasons and episodes are read
from folder and file names (`Season 2` or its Russian form, `S02E05`, `2x05`).
Files without a season are shown under "Other". In `MUSIC_DIR`, each
top-level folder is a playlist.

A missing media folder (an unmounted share) is reported on screen and
never created, and a scan that suddenly finds most files gone refuses to
delete their watch history.

## Recipes

JSON, one file per recipe, in `RECIPES_DIR`:

```json
{
  "title": "Borscht",
  "time": "90 min",
  "serves": 6,
  "tags": ["soup"],
  "ingredients": [
    {"amount": 3, "name": "beetroots"},
    {"amount": 300, "unit": "g", "name": "cabbage"},
    {"name": "salt to taste"}
  ],
  "steps": ["Boil the stock.", "Add the vegetables."],
  "notes": "Better the next day."
}
```

Only `title` is required. A file with a JSON mistake shows the line and
column on the card. Old plain-text recipes still open, and
`dornix-dashboard-convert-recipes` turns them into JSON, keeping the originals.
`dornix-dashboard-recipes` is a text-mode
editor for use over SSH; on Windows it needs `pip install ".[tui]"`.

## Shortcuts

| Key | Action |
|---|---|
| `Ctrl+Space` | pause / resume (video, else music or radio) |
| `Ctrl+Q` | stop |
| `Ctrl+Left` / `Ctrl+Right` | seek |
| `Ctrl+Up` / `Ctrl+Down` | volume |
| `Ctrl+A` / `Ctrl+S` | next audio / subtitle track |
| `Esc` | stop the video |
| Media keys Play / Stop / Next / Prev | play-pause, stop, next / previous track or station |

The actions `next`, `prev` and `sleep` (cycles the sleep timer: 15, 30,
45... minutes, off) have no keyboard shortcut by default; add one to
`HOTKEYS` in your settings file, for example `("Control+t", "sleep", "sleep timer")`.

Inside the dashboard window these are normal key bindings, on every OS.
On X11 with `xbindkeys` installed they also work while the VLC window has
focus. Each one touches a flag file, so a script or an SSH session can do
the same (`dornix-dashboard --paths` shows the folder):

```bash
touch "$XDG_RUNTIME_DIR/dornix-dashboard/dashboard_pause.flag"
```

## Troubleshooting

- **`No module named tkinter`**: install `python3-tk` (Debian/Ubuntu) or
  `python3-tkinter` (Fedora), then recreate the venv.
- **No sound or video, the log says libVLC was not found**: install VLC;
  on Windows it must match Python's bitness (both 64-bit).
- **Icons are boxes**: set `ICON_STYLE = "ascii"`, or install a font with
  symbols (`fonts-dejavu`, `fonts-noto`).
- **Everything too big or too small**: `UI_SCALE = 0.9` (or `1.2`).
- **The idle screen never comes**: a ringing timer or a playing film keeps
  it away; `IDLE_SCREEN_AFTER_MIN = 0` switches it off on purpose.
- **The layout spans both monitors**: `SCREEN_SIZE = "1920x1080"`.
- **No volume buttons**: none of `wpctl`, `pactl`, `amixer` was found;
  install one, or set `VOLUME_CONTROL = False` to stop looking.
- **Weather or sound does not work**: `dornix-dashboard --check-weather`
  and `dornix-dashboard --check-sound` print what they find, step by step;
  attach their output to a bug report.
- **Anything else**: read the log (its path is on the System screen and
  in `dornix-dashboard --paths`) and run `dornix-dashboard-selftest`, which checks the
  logic without a display.

