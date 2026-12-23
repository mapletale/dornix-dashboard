# -*- coding: utf-8 -*-
"""The settings people change, described once, for the Settings screen.

Every field knows how to show its value as text, how to read it back
(with a clear message when the text is wrong) and where it belongs. The
values are saved into the personal settings file - never config.py - as
one block between two marker lines, which this module rewrites as a whole:

    # >>> dornix-dashboard settings (written by the Settings screen) >>>
    VIDEO_DIR = '/mnt/media'
    # <<< dornix-dashboard settings <<<

The block goes at the end of the file, so it wins over anything above it,
and only holds values that differ from what the rest of the file already
produces. Hand-written lines, comments and code above it are kept as they
are. Changes take effect on the next start.

No tkinter here: the screen is in ui/views/settings_view.py.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import copy
import os
import re
import shutil

from dornix_dashboard import config
from dornix_dashboard.core import cities, plugins, streams
from dornix_dashboard.core.ambient import parse_clock
from dornix_dashboard.core.i18n import N_, _, available_languages, current_language
from dornix_dashboard.core.compat import (
    expanduser,
    python_source,
    replace_file,
    string_types,
    to_fs,
    to_text,
)
from dornix_dashboard.core.utils import get_logger

log = get_logger("Settings")

BLOCK_START = "# >>> dornix-dashboard settings (written by the Settings screen) >>>"
BLOCK_END = "# <<< dornix-dashboard settings <<<"

NEW_FILE_HEADER = (
    "# -*- coding: utf-8 -*-\n"
    "# Personal settings for dornix-dashboard. Only values that differ from\n"
    '# config.py need to be here ("dornix-dashboard --init-config" writes a\n'
    "# file listing all of them); the Settings screen writes its block at\n"
    "# the end of this file.\n"
)

# Labels are marked with N_() and translated when shown, so a change of
# language needs no rebuild of this table.
VIEW_CHOICES = [
    ("home", N_("News")),
    ("video", N_("Video")),
    ("radio", N_("Radio")),
    ("music", N_("Music")),
    ("recipes", N_("Recipes")),
    ("shopping", N_("Shopping list")),
    ("timers", N_("Timers")),
    ("system", N_("System")),
]

KEY_MODIFIERS = ("Control", "Shift", "Alt", "Mod1", "Super", "Mod4")


class Field(object):
    """One setting.

    kind decides the widget and the parser:
      text, path, secret   one line of text
      bool                 on / off
      choice               one of `choices` [(value, label), ...]
      multichoice          any of `choices`, kept in their order
      int                  whole number in [minimum, maximum]
      scale                "auto" or a number in [minimum, maximum]
      size, size_auto      "1280x720" (size_auto also takes "auto")
      coords               "51.5, -0.12" or empty
      lines                one item per line (urls=True checks them)
      int_list             numbers separated by commas or spaces
      stations             "Name | URL" per line
      hotkeys              "Control+q = stop" per line
      presets              timer tiles: "10" or "4 | Soft eggs" per line
      alarms               "07:00 | 1-5 | Station" per line
      clock                "22:30"
      colour               "#7A3B32"
      languages            ISO codes, "ru,en" (empty allowed)

    label, help and choice labels are English, marked with N_(); the
    screen translates them. `empty` is the value an empty optional field
    saves (None unless the setting's default is "").
    """

    def __init__(
        self,
        key,
        kind,
        label,
        help="",
        optional=False,
        choices=None,
        minimum=None,
        maximum=None,
        urls=False,
        placeholder="",
        empty=None,
        dropdown=False,
        search=None,
    ):
        self.key = key
        self.kind = kind
        self.label = label
        self.help = help
        self.optional = optional  # empty text means None (the default)
        # A list, or a function returning one (labels that depend on the
        # interface language, read when the screen is built).
        self._choices = choices or []
        self.dropdown = dropdown  # a drop-down list instead of buttons
        # Optional function: {value: extra words its filter box matches},
        # e.g. the English city names on a Russian screen.
        self.search = search
        self.minimum = minimum
        self.maximum = maximum
        self.urls = urls
        self.placeholder = placeholder
        self.empty = "" if kind in ("secret", "languages") else empty

    @property
    def choices(self):
        return self._choices() if callable(self._choices) else self._choices

    @property
    def multiline(self):
        return self.kind in (
            "lines",
            "stations",
            "streams",
            "vlc_options",
            "hotkeys",
            "presets",
            "alarms",
        )


def _language_choices():
    return [('auto', N_('System language'))] + list(available_languages())


def _city_choices():
    own = [(None, N_("Own coordinates (below)"))]
    return own + cities.choices(current_language())


def _weather_choices():
    titles = {"open-meteo": "Open-Meteo", "owm": "OpenWeatherMap"}
    choices = [("auto", N_("Automatic"))]
    for name in plugins.names("weather"):
        choices.append((name, titles.get(name, name)))
    return choices


def _sections():
    volume_choices = [("auto", N_("Automatic")), (True, N_("Show")), (False, N_("Hide"))]
    sections = [
        (
            N_("Folders"),
            [
                Field(
                    "VIDEO_DIR",
                    "path",
                    N_("Video folder"),
                    N_(
                        "The main folder of your videos. Inside it the dashboard "
                        "looks for two subfolders: one with films and one with "
                        "series (their names are set below). Usually this is the "
                        "only video folder you need to set."
                    ),
                ),
                Field(
                    "MOVIES_SUBDIR",
                    "text",
                    N_("Films subfolder"),
                    N_(
                        "Name of the films subfolder inside the video folder, "
                        "e.g. Movies. A film is a video file, or a folder with "
                        "the file and its poster."
                    ),
                ),
                Field(
                    "SERIES_SUBDIR",
                    "text",
                    N_("Series subfolder"),
                    N_(
                        "Name of the series subfolder inside the video folder, "
                        "e.g. Series: one folder per series, seasons as folders "
                        "inside it."
                    ),
                ),
                Field(
                    "MOVIES_DIR",
                    "path",
                    N_("Films folder elsewhere"),
                    N_(
                        "Only when the films are not inside the video folder, "
                        "e.g. on another disk or a network share. If set, it is "
                        "used instead of video folder + films subfolder. "
                        "Leave empty otherwise."
                    ),
                    optional=True,
                ),
                Field(
                    "SERIES_DIR",
                    "path",
                    N_("Series folder elsewhere"),
                    N_(
                        "The same for series: only when they are kept outside "
                        "the video folder. Leave empty otherwise."
                    ),
                    optional=True,
                ),
                Field(
                    "MUSIC_DIR",
                    "path",
                    N_("Music folder"),
                    N_(
                        "Your music. Each folder directly inside it becomes a "
                        "playlist on the Music screen."
                    ),
                ),
                Field(
                    "RECIPES_DIR",
                    "path",
                    N_("Recipes folder"),
                    N_(
                        "Where recipes are kept, one file per recipe. Empty = "
                        "a recipes folder inside the program data folder."
                    ),
                    optional=True,
                ),
                Field(
                    "DATA_DIR",
                    "path",
                    N_("Program data folder"),
                    N_(
                        "The dashboard's own files: the video library database, "
                        "poster thumbnails, favourites, timers and the log. "
                        "Empty = automatic (a folder in your home folder)."
                    ),
                    optional=True,
                ),
            ],
        ),
        (
            N_("Screen"),
            [
                Field(
                    "LANGUAGE",
                    "choice",
                    N_("Language"),
                    N_("Add a language by putting a translated .po file in the locale folder."),
                    choices=_language_choices,
                    dropdown=True,
                ),
                Field("FULLSCREEN", "bool", N_("Fullscreen")),
                Field(
                    "WINDOW_SIZE",
                    "size",
                    N_("Window size"),
                    N_("Used when fullscreen is off, e.g. 1280x720."),
                ),
                Field(
                    "SCREEN_SIZE",
                    "size_auto",
                    N_("Layout size"),
                    N_("auto = measure the window. Set it only if detection is wrong."),
                ),
                Field(
                    "UI_SCALE",
                    "scale",
                    N_("Interface scale"),
                    N_("auto, or a number such as 1.25 for everything bigger."),
                    minimum=0.5,
                    maximum=4.0,
                ),
                Field(
                    "ICON_STYLE",
                    "choice",
                    N_("Icons"),
                    N_("Use ASCII if icons show as empty boxes."),
                    choices=[("shapes", N_("Symbols")), ("ascii", "ASCII")],
                ),
                Field("CLOCK_FORMAT_24H", "bool", N_("24-hour clock")),
                Field("SHOW_SECONDS_ON_CLOCK", "bool", N_("Seconds on the clock")),
                Field(
                    "ENABLED_VIEWS",
                    "multichoice",
                    N_("Screens"),
                    N_("Which screens appear in the menu."),
                    choices=VIEW_CHOICES,
                ),
                Field("START_VIEW", "choice", N_("Start screen"), choices=VIEW_CHOICES),
            ],
        ),
        (
            N_("Idle and night"),
            [
                Field(
                    "IDLE_SCREEN_ENABLED",
                    "bool",
                    N_("Idle screen"),
                    N_("A large clock, the weather and photos when nobody touches the screen."),
                ),
                Field(
                    "IDLE_SCREEN_AFTER_MIN",
                    "int",
                    N_("Show after, minutes"),
                    minimum=1,
                    maximum=240,
                ),
                Field(
                    "IDLE_PHOTOS_DIR",
                    "path",
                    N_("Photos folder"),
                    N_("jpg and png, subfolders too. Empty = just the clock."),
                    optional=True,
                ),
                Field(
                    "IDLE_PHOTO_INTERVAL_SEC",
                    "int",
                    N_("Next photo after, seconds"),
                    minimum=5,
                    maximum=3600,
                ),
                Field(
                    "IDLE_PHOTO_FIT",
                    "choice",
                    N_("Photo size"),
                    choices=[("contain", N_("Whole photo")), ("cover", N_("Fill the screen"))],
                ),
                Field(
                    "NIGHT_MODE",
                    "choice",
                    N_("Night clock"),
                    N_("A dim clock at night. By the sun needs the weather location."),
                    choices=[
                        ("off", N_("Off")),
                        ("schedule", N_("By the hours below")),
                        ("sun", N_("Sunset to sunrise")),
                    ],
                ),
                Field("NIGHT_FROM", "clock", N_("Night from")),
                Field("NIGHT_TO", "clock", N_("Night until")),
                Field(
                    "NIGHT_SCREEN_AFTER_MIN",
                    "int",
                    N_("Night clock after, minutes"),
                    minimum=0,
                    maximum=120,
                ),
                Field(
                    "NIGHT_SCREEN_OFF_AFTER_MIN",
                    "int",
                    N_("Switch the monitor off after, minutes"),
                    N_("0 = never. A ringing timer or alarm switches it back on."),
                    minimum=0,
                    maximum=600,
                ),
                Field("NIGHT_CLOCK_COLOR", "colour", N_("Night clock colour")),
            ],
        ),
        (
            N_("Weather"),
            [
                Field(
                    "WEATHER_CITY",
                    "choice",
                    N_("City"),
                    N_(
                        "Where the weather and the sunset for the night clock are "
                        "for. Not in the list? Choose own coordinates."
                    ),
                    choices=_city_choices,
                    dropdown=True,
                    search=cities.search_words,
                ),
                Field(
                    "WEATHER_COORDS",
                    "coords",
                    N_("Own coordinates"),
                    N_(
                        'Used when the city is "Own coordinates": latitude, '
                        "longitude, e.g. 48.8566, 2.3522. Any map shows them "
                        "(in Google Maps: right-click the place)."
                    ),
                    optional=True,
                ),
                Field(
                    "WEATHER_PROVIDER",
                    "choice",
                    N_("Weather service"),
                    N_("Open-Meteo needs no key. Automatic uses OpenWeatherMap when a key is set."),
                    choices=_weather_choices(),
                ),
                Field(
                    "OWM_API_KEY",
                    "secret",
                    N_("OpenWeatherMap key"),
                    N_(
                        "Free key from openweathermap.org/api. Stored only in your "
                        "personal settings file."
                    ),
                    optional=True,
                ),
                Field(
                    "WEATHER_UNITS",
                    "choice",
                    N_("Units"),
                    choices=[("metric", N_("Celsius")), ("imperial", N_("Fahrenheit"))],
                ),
                Field(
                    "WEATHER_LANG",
                    "text",
                    N_("Language"),
                    N_("auto = the interface language, or a code such as en, ru, de."),
                ),
                Field("HOME_SHOW_FORECAST", "bool", N_("Forecast on the news screen")),
            ],
        ),
        (
            N_("News"),
            [
                Field("NEWS_ENABLED", "bool", N_("Show news")),
                Field(
                    "RSS_FEEDS",
                    "lines",
                    N_("Feeds"),
                    N_("RSS or Atom addresses, one per line."),
                    urls=True,
                ),
            ],
        ),
        (
            N_("Radio"),
            [
                Field(
                    "RADIO_STATIONS",
                    "stations",
                    N_("Stations"),
                    N_("One per line: Name | stream address."),
                ),
                Field(
                    "RADIO_EXAMPLE_STATIONS",
                    "bool",
                    N_("Example stations"),
                    N_(
                        "A few well-known stations after yours: Radio Paradise, "
                        "SomaFM, Radio Swiss Jazz and Classic, BBC World Service, "
                        "Radio Record."
                    ),
                ),
                Field("RADIO_REMEMBER_LAST", "bool", N_("Remember the last station")),
            ],
        ),
        (
            N_("Alarms"),
            [
                Field(
                    "ALARMS",
                    "alarms",
                    N_("Alarms"),
                    N_(
                        "One per line: time | days | station. Days: 1-5 weekdays, 6,7 "
                        "weekend, * every day. No station = the last one played."
                    ),
                ),
                Field("ALARM_FADE_IN_SEC", "int", N_("Fade in, seconds"), minimum=0, maximum=600),
                Field("ALARM_START_VOLUME", "int", N_("Start volume, %"), minimum=0, maximum=100),
                Field("ALARM_VOLUME", "int", N_("Full volume, %"), minimum=1, maximum=100),
                Field("ALARM_SNOOZE_MIN", "int", N_("Snooze, minutes"), minimum=1, maximum=60),
                Field(
                    "ALARM_AUTO_STOP_MIN",
                    "int",
                    N_("Stop by itself after, minutes"),
                    minimum=1,
                    maximum=240,
                ),
                Field(
                    "SLEEP_TIMER_CHOICES",
                    "int_list",
                    N_("Sleep timer steps, minutes"),
                    N_("The sleep button on Radio and Music goes through these."),
                    minimum=1,
                    maximum=1440,
                ),
                Field(
                    "SLEEP_TIMER_FADE_SEC",
                    "int",
                    N_("Sleep timer fade, seconds"),
                    minimum=0,
                    maximum=300,
                ),
            ],
        ),
        (
            N_("Streams"),
            [
                Field(
                    "STREAM_URLS",
                    "streams",
                    N_("Saved streams"),
                    N_(
                        "Shown on Video > STREAM. One per line: Name | address, e.g. "
                        "PC | http://192.168.1.10:8080/stream"
                    ),
                ),
                Field(
                    "STREAM_HISTORY_SIZE",
                    "int",
                    N_("Recent addresses to keep"),
                    N_("0 = remember none."),
                    minimum=0,
                    maximum=50,
                ),
                Field(
                    "STREAM_NETWORK_CACHING_MS",
                    "int",
                    N_("Network caching, ms"),
                    N_("More = smoother over Wi-Fi; less = starts and follows a live feed faster."),
                    minimum=0,
                    maximum=60000,
                ),
                Field("STREAM_RTSP_TCP", "bool", N_("RTSP over TCP (steadier over Wi-Fi)")),
                Field(
                    "VIDEO_FAST_DECODING",
                    "choice",
                    N_("Faster decoding"),
                    N_(
                        "For weak computers (films and streams): a little less sharp "
                        "on fast motion, much lighter on the processor. Automatic = "
                        "on for Atom processors."
                    ),
                    choices=[("auto", N_("Automatic")), (True, N_("On")), (False, N_("Off"))],
                ),
                Field(
                    "VIDEO_OUTPUT",
                    "choice",
                    N_("Video output"),
                    N_(
                        "Try XVideo if films stutter on old Intel graphics (like mpv "
                        "--vo=xv). Takes effect after a restart."
                    ),
                    choices=[
                        ("", N_("Automatic")),
                        ("xv", "XVideo"),
                        ("x11", "X11"),
                        ("opengl", "OpenGL"),
                    ],
                ),
                Field(
                    "STREAM_VLC_OPTIONS",
                    "vlc_options",
                    N_("Extra VLC options"),
                    N_("One per line, as :option=value, e.g. :http-reconnect"),
                ),
            ],
        ),
        (
            N_("Sound"),
            [
                Field(
                    "VOLUME_CONTROL",
                    "choice",
                    N_("Volume buttons"),
                    N_(
                        "Automatic shows them when a mixer tool is installed. Hide "
                        "them when the TV or amplifier has its own remote."
                    ),
                    choices=volume_choices,
                ),
                Field(
                    "MIXER_BACKENDS",
                    "lines",
                    N_("Mixer tools"),
                    N_(
                        "Tried in this order: wpctl (PipeWire), pactl (PulseAudio), "
                        "amixer (ALSA), osascript (macOS)."
                    ),
                    choices=[(name, name) for name in ("wpctl", "pactl", "amixer", "osascript")],
                ),
                Field(
                    "MIXER_CONTROL",
                    "text",
                    N_("Mixer control"),
                    N_("amixer control name: Master, PCM, Speaker..."),
                ),
                Field("VOLUME_STEP", "int", N_("Volume step, %"), minimum=1, maximum=25),
                Field(
                    "PLAYER_VOLUME",
                    "int",
                    N_("Player volume, %"),
                    N_("Music, radio and films start at this level; the system volume is separate."),
                    minimum=1,
                    maximum=100,
                ),
            ],
        ),
        (
            N_("Playback"),
            [
                Field("SERIES_AUTO_ADVANCE", "bool", N_("Play the next episode")),
                Field(
                    "RESUME_REWIND_SEC", "int", N_("Rewind on resume, s"), minimum=0, maximum=300
                ),
                Field(
                    "SEEK_STEP_FORWARD_SEC", "int", N_("Seek forward, s"), minimum=1, maximum=600
                ),
                Field("SEEK_STEP_BACKWARD_SEC", "int", N_("Seek back, s"), minimum=1, maximum=600),
                Field(
                    "VIDEO_REMEMBER_TRACKS",
                    "bool",
                    N_("Remember audio and subtitles"),
                    N_("Per film, and per series for all its episodes."),
                ),
                Field(
                    "VIDEO_AUDIO_LANGUAGE",
                    "languages",
                    N_("Preferred audio language"),
                    N_("Codes in order of preference, e.g. ru,en. Empty = the file's default."),
                    optional=True,
                ),
                Field(
                    "VIDEO_SUBTITLE_LANGUAGE",
                    "languages",
                    N_("Preferred subtitles"),
                    N_("e.g. en; none = no subtitles; empty = the file's default."),
                    optional=True,
                ),
                Field(
                    "SUBTITLE_ENCODING",
                    "languages",
                    N_("Subtitle encoding"),
                    N_("For old subtitle files that are not UTF-8, e.g. cp1251."),
                    optional=True,
                ),
                Field(
                    "MUSIC_REPEAT",
                    "choice",
                    N_("Music repeat"),
                    choices=[
                        ("off", N_("Off")),
                        ("all", N_("Whole album")),
                        ("one", N_("One track")),
                    ],
                ),
                Field("MUSIC_RESUME", "bool", N_("Offer to continue the last track")),
                Field("MUSIC_SHOW_COVERS", "bool", N_("Album covers")),
                Field(
                    "MUSIC_ALBUMS_PER_PAGE",
                    "int",
                    N_("Albums on a page"),
                    N_("0 = as many as fit."),
                    minimum=0,
                    maximum=24,
                ),
                Field(
                    "MUSIC_ALBUM_TAP",
                    "choice",
                    N_("Tap on an album"),
                    choices=[
                        ("play", N_("Play it and show the tracks")),
                        ("open", N_("Only show the tracks")),
                    ],
                ),
                Field(
                    "VLC_DIR",
                    "path",
                    N_("VLC folder"),
                    N_(
                        "Only for a VLC unpacked by hand. Empty = the vlc/ folder "
                        "in the project, else the installed VLC."
                    ),
                    optional=True,
                ),
            ],
        ),
        (
            N_("Timers"),
            [
                Field(
                    "TIMERS",
                    "presets",
                    N_("Timer tiles"),
                    N_("One per line: minutes, or minutes | name, e.g. 4 | Soft eggs."),
                ),
                Field(
                    "TIMER_INTERVALS",
                    "presets",
                    N_("Interval timers"),
                    N_(
                        "One per line: minutes | name | break, s, e.g. 6 | Waffles | 30. "
                        "A fourth number limits the rounds. Empty = the built-in list."
                    ),
                    optional=True,
                ),
                Field("TIMER_MAX_ACTIVE", "int", N_("Timers at once"), minimum=1, maximum=20),
                Field(
                    "TIMER_CLICK_SOUND",
                    "bool",
                    N_("Beep on timer buttons"),
                    N_("A short beep when a timer starts, stops or pauses."),
                ),
            ],
        ),
    ]
    sections.extend(_extra_sections())
    sections.extend(
        [
            (
                N_("Keys"),
                [
                    Field("HOTKEYS_ENABLED", "bool", N_("Keyboard shortcuts")),
                    Field(
                        "GLOBAL_HOTKEYS",
                        "bool",
                        N_("Also while a video has focus"),
                        N_("Needs xbindkeys (X11)."),
                    ),
                    Field(
                        "HOTKEYS",
                        "hotkeys",
                        N_("Shortcuts"),
                        N_("One per line: keys = action. Modifiers: Control, Shift, Alt, Super."),
                    ),
                ],
            ),
            (
                N_("Session"),
                [
                    Field("DISABLE_SCREEN_BLANKING", "bool", N_("Keep the screen on")),
                    Field(
                        "EXIT_COMMAND",
                        "text",
                        N_("Exit session command"),
                        N_("Adds an Exit session button, e.g. i3-msg exit."),
                        optional=True,
                    ),
                    Field(
                        "PLUGINS_DIR",
                        "path",
                        N_("Plugins folder"),
                        N_("Your own provider modules (*.py). Empty = data folder/plugins."),
                        optional=True,
                    ),
                    Field(
                        "LOCALE_DIR",
                        "path",
                        N_("Extra translations folder"),
                        N_("Your own .po files, used before the built-in ones."),
                        optional=True,
                    ),
                ],
            ),
        ]
    )
    return sections


def _extra_sections():
    """Sections only the Python 3 edition has (media servers, calendar)."""
    return []


SECTIONS = _sections()
FIELDS = [field for _title, fields in SECTIONS for field in fields]
BY_KEY = dict((field.key, field) for field in FIELDS)


# -- values ------------------------------------------------------------------


def defaults():
    snap = getattr(config, "_defaults_snapshot", None)
    if snap is None:
        snap = dict((k, getattr(config, k)) for k in dir(config) if k.isupper())
    return copy.deepcopy(snap)


def _texts(value):
    """Byte strings (literals of a file compiled as bytes) as text, in
    lists and tuples too, keeping their type."""
    if isinstance(value, bytes):
        return to_text(value)
    if isinstance(value, list):
        return [_texts(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_texts(item) for item in value)
    return value


def current_values():
    """The values as the settings file sets them, before paths are derived.

    Read from the file itself rather than from the running config, so that
    values saved but not yet applied (no restart yet) are what is shown.
    """
    path = target_path()
    if os.path.isfile(path):
        namespace = evaluate(read_file(path))
    else:
        namespace = getattr(config, "_settings_snapshot", None) or defaults()
    values = {}
    for field in FIELDS:
        if field.key in namespace:
            values[field.key] = _texts(copy.deepcopy(namespace[field.key]))
        else:
            values[field.key] = copy.deepcopy(getattr(config, field.key, None))
    return values


def hotkey_actions():
    actions = []
    for _key, action, _desc in defaults().get("HOTKEYS", []):
        if action not in actions:
            actions.append(action)
    for action in ("sleep", "next", "prev"):  # bindable but not bound by default
        if action not in actions:
            actions.append(action)
    return actions


def _descriptions():
    """action -> description; the first key listed for an action names it."""
    found = {}
    for _key, action, desc in defaults().get("HOTKEYS", []):
        found.setdefault(action, desc)
    return found


# -- value <-> text ----------------------------------------------------------


def _number_text(value):
    if isinstance(value, float) and value - value == 0 and value == int(value):
        return to_text(int(value))
    return to_text(value)


def format_value(field, value):
    """What the widget shows: text, a bool, or a list for multichoice."""
    kind = field.kind
    if kind == "bool":
        return bool(value)
    if kind == "choice":
        return value
    if kind == "multichoice":
        return list(value or [])
    if value is None:
        return ""
    if kind == "scale":
        return "auto" if value == "auto" else _number_text(value)
    if kind == "coords":
        try:
            return "%s, %s" % (_number_text(value[0]), _number_text(value[1]))
        except (TypeError, IndexError):
            return ""
    if kind == "lines":
        return "\n".join(to_text(item) for item in value)
    if kind == "int_list":
        return ", ".join(_number_text(item) for item in value)
    if kind in ("stations", "streams"):
        return "\n".join(" | ".join(_text_parts(item, 2)) for item in value)
    if kind == "vlc_options":
        return "\n".join(to_text(item) for item in value)
    if kind == "hotkeys":
        return "\n".join(
            " = ".join(_text_parts(item, 2)) for item in value
        )
    if kind == "presets":
        return "\n".join(_preset_text(item) for item in value)
    if kind == "alarms":
        return "\n".join(_alarm_text(item) for item in value)
    return to_text(value)


def _text_parts(item, count):
    """The first parts of a tuple as text; written by hand, it may be
    shorter or longer than it should be, or no tuple at all."""
    if not isinstance(item, (list, tuple)):
        return [to_text(item)]
    return [to_text(part) for part in item[:count]]


def _preset_text(item):
    if isinstance(item, (list, tuple)) and len(item) > 2:
        rounds = item[3] if len(item) > 3 else 0
        return "%s | %s | %s | %s" % (
            _number_text(item[0]),
            to_text(item[1] or ""),
            _number_text(item[2] or 0),
            _number_text(rounds) if rounds else "\u221e",
        )
    if isinstance(item, (list, tuple)):
        if len(item) > 1 and item[1]:
            return "%s | %s" % (_number_text(item[0]), to_text(item[1]))
        item = item[0] if item else ""
    return _number_text(item)


def _alarm_text(item):
    try:
        parts = [to_text(part) for part in item]
    except TypeError:
        return to_text(item)
    while len(parts) < 3:
        parts.append("*" if len(parts) == 1 else "")
    return " | ".join(parts[:3]).rstrip(" |")


class Invalid(ValueError):
    pass


def _url_ok(text):
    return re.match(r"^(https?|mms|rtsp|rtmp)://\S+$", text, re.I) is not None


def _parse_size(text, allow_auto):
    if allow_auto and text.lower() == "auto":
        return "auto"
    match = re.match(r"^\s*(\d{3,5})\s*[xX*\u00d7]\s*(\d{3,5})\s*$", text)
    if not match:
        raise Invalid(
            _("Use width x height, e.g. 1280x720, or auto")
            if allow_auto
            else _("Use width x height, e.g. 1280x720")
        )
    return "%dx%d" % (int(match.group(1)), int(match.group(2)))


def _parse_int(field, text):
    try:
        number = int(text.strip())
    except ValueError:
        raise Invalid(_("A whole number is needed"))
    _check_range(field, number)
    return number


def _check_range(field, number):
    if field.minimum is not None and number < field.minimum:
        raise Invalid(_("At least {n}").format(n=_number_text(field.minimum)))
    if field.maximum is not None and number > field.maximum:
        raise Invalid(_("At most {n}").format(n=_number_text(field.maximum)))


def _lines(text):
    return [line.strip() for line in text.splitlines() if line.strip()]


def _parse_hotkeys(text):
    actions = hotkey_actions()
    descriptions = _descriptions()
    by_key = dict(((k, a), d) for k, a, d in defaults().get("HOTKEYS", []))
    result, used = [], set()
    for number, line in enumerate(_lines(text), 1):
        if "=" not in line:
            raise Invalid(_("Line {n}: use keys = action").format(n=number))
        keys, action = [part.strip() for part in line.split("=", 1)]
        parts = keys.split("+")
        if not re.match(r"^[A-Za-z0-9_]+$", parts[-1]) or any(
            part not in KEY_MODIFIERS for part in parts[:-1]
        ):
            raise Invalid(
                _("Line {n}: keys look like Control+q or Control+Shift+Right").format(n=number)
            )
        if action not in actions:
            raise Invalid(
                _("Line {n}: unknown action '{action}'. Known: {known}").format(
                    n=number, action=action, known=", ".join(actions)
                )
            )
        if keys in used:
            raise Invalid(_("Line {n}: {keys} is used twice").format(n=number, keys=keys))
        used.add(keys)
        result.append(
            (to_text(keys), to_text(action), by_key.get((keys, action)) or descriptions.get(action, action))
        )
    return result


def _parse_presets(field, text):
    """ "10" or "4 | Soft eggs" per line; a line of bare numbers may hold
    several ("3, 5, 10"), as the setting used to be written. A cycle adds
    the break in seconds and the rounds: "6 | Waffles | 30 | \u221e"."""
    from dornix_dashboard.core.timers import MAX_REST_SEC, parse_rounds

    result = []
    for number, line in enumerate(_lines(text), 1):
        cycle = None
        if "|" in line:
            parts = [part.strip() for part in line.split("|")]
            minutes_text, label = parts[0], parts[1]
            if len(parts) > 2:
                try:
                    rest = float(parts[2] or 0)
                    rounds = parse_rounds(parts[3] if len(parts) > 3 else "")
                except (ValueError, OverflowError):
                    rest = -1
                if not 0 <= rest <= MAX_REST_SEC or len(parts) > 4:
                    raise Invalid(
                        _("Line {n}: minutes | name | break, s | rounds (empty = until stopped)").format(
                            n=number
                        )
                    )
                cycle = (int(rest), rounds)
            entries = [(minutes_text, label)]
        else:
            entries = [(part, "") for part in re.split(r"[;,\s]+", line) if part]
        for minutes_text, label in entries:
            try:
                minutes = float(minutes_text.strip())
            except ValueError:
                raise Invalid(_("Line {n}: minutes, or minutes | name").format(n=number))
            if not 0 < minutes <= 1440:
                raise Invalid(_("Line {n}: from 0.1 to 1440 minutes").format(n=number))
            minutes = int(minutes) if minutes == int(minutes) else minutes
            if cycle:
                result.append((minutes, label) + cycle)
            else:
                result.append((minutes, label) if label else minutes)
    if not result:
        raise Invalid(_("At least one timer"))
    return result


def _parse_streams(text):
    """Lines of "Name | address" or a bare address (named after its host)."""
    result = []
    for number, line in enumerate(_lines(text), 1):
        if "|" in line:
            name, url = [part.strip() for part in line.split("|", 1)]
        else:
            name, url = "", line
        try:
            url = streams.normalize_url(url)
        except streams.StreamError as error:
            raise Invalid(_("Line {n}: {reason}").format(n=number, reason=to_text(error)))
        result.append((name or streams.default_name(url), url))
    return result


def _parse_alarms(text):
    from dornix_dashboard.core.alarms import parse_alarm

    result = []
    for number, line in enumerate(_lines(text), 1):
        parts = [part.strip() for part in line.split("|")]
        if len(parts) > 3:
            raise Invalid(_("Line {n}: use time | days | station").format(n=number))
        while len(parts) < 3:
            parts.append("*" if len(parts) == 1 else "")
        parts[1] = parts[1] or "*"
        if parse_alarm(parts) is None:
            raise Invalid(
                _("Line {n}: use time | days | station, e.g. 07:00 | 1-5 | Jazz").format(n=number)
            )
        moment = parse_clock(parts[0])
        parts[0] = "%02d:%02d" % (moment.hour, moment.minute)
        result.append(tuple(parts))
    return result


def parse_value(field, raw):
    """Widget content -> setting value. Raises Invalid with a short reason."""
    kind = field.kind
    if kind == "bool":
        return bool(raw)
    if kind == "choice":
        allowed = [value for value, _label in field.choices]
        if raw not in allowed:
            raise Invalid(_("Pick one of the options"))
        return raw
    if kind == "multichoice":
        chosen = [value for value, _label in field.choices if value in (raw or [])]
        if not chosen:
            raise Invalid(_("Pick at least one"))
        return chosen

    text = to_text(raw).strip()
    if not text and kind not in ("lines", "stations", "streams", "vlc_options", "int_list", "alarms"):
        if field.optional:
            return field.empty
        raise Invalid(_("Cannot be empty"))

    if kind in ("text", "secret"):
        return text
    if kind == "path":
        return text
    if kind == "int":
        return _parse_int(field, text)
    if kind == "scale":
        if text.lower() == "auto":
            return "auto"
        try:
            number = float(text.replace(",", "."))
            if number != number:
                raise ValueError(text)
        except ValueError:
            raise Invalid(_("auto, or a number such as 1.25"))
        _check_range(field, number)
        return number
    if kind == "size":
        return _parse_size(text, False)
    if kind == "size_auto":
        return _parse_size(text, True)
    if kind == "coords":
        parts = re.split(r"[;,\s]+", text)
        try:
            lat, lon = [float(part) for part in parts if part]
        except ValueError:
            raise Invalid(_("Two numbers: latitude, longitude"))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise Invalid(_("Latitude -90..90, longitude -180..180"))
        return (lat, lon)
    if kind == "lines":
        items = _lines(text)
        if not items and field.optional:
            return None
        if field.urls:
            for item in items:
                if not _url_ok(item):
                    raise Invalid(_("Not an address: {item}").format(item=item))
        allowed = [value for value, _label in field.choices]
        for item in items:
            if allowed and item not in allowed:
                raise Invalid(
                    _("Unknown: {item}. Known: {known}").format(item=item, known=", ".join(allowed))
                )
        return items
    if kind == "int_list":
        result = []
        for part in re.split(r"[;,\s]+", text):
            if not part:
                continue
            try:
                number = int(part)
            except ValueError:
                raise Invalid(_("Not a whole number: {item}").format(item=part))
            _check_range(field, number)
            result.append(number)
        if not result:
            raise Invalid(_("At least one number"))
        return result
    if kind == "stations":
        result = []
        for number, line in enumerate(_lines(text), 1):
            if "|" not in line:
                raise Invalid(_("Line {n}: use Name | address").format(n=number))
            name, url = [part.strip() for part in line.split("|", 1)]
            if not name or not _url_ok(url):
                raise Invalid(_("Line {n}: use Name | address").format(n=number))
            result.append((name, url))
        return result
    if kind == "streams":
        return _parse_streams(text)
    if kind == "vlc_options":
        options = _lines(text)
        for option in options:
            if not streams.valid_option(option):
                raise Invalid(_("Not a VLC option: {item}").format(item=option))
        return options
    if kind == "hotkeys":
        return _parse_hotkeys(text)
    if kind == "presets":
        return _parse_presets(field, text)
    if kind == "alarms":
        return _parse_alarms(text)
    if kind == "clock":
        if parse_clock(text) is None:
            raise Invalid(_("Hours:minutes, e.g. 22:30"))
        moment = parse_clock(text)
        return "%02d:%02d" % (moment.hour, moment.minute)
    if kind == "colour":
        if not re.match(r"^#[0-9A-Fa-f]{6}$", text):
            raise Invalid(_("A colour such as #7A3B32"))
        return text.upper()
    if kind == "languages":
        if not re.match(r"^[A-Za-z0-9_.-]+(\s*,\s*[A-Za-z0-9_.-]+)*$", text):
            raise Invalid(_("Codes separated by commas, e.g. ru,en"))
        return re.sub(r"\s+", "", text)
    raise Invalid("Unknown setting type %s" % kind)


def parse_all(raw_values):
    """{key: widget content} -> ({key: value}, {key: error text})."""
    values, errors = {}, {}
    for key, raw in raw_values.items():
        field = BY_KEY.get(key)
        if field is None:
            continue
        try:
            values[key] = parse_value(field, raw)
        except Invalid as exc:
            errors[key] = to_text(exc.args[0] if exc.args else exc)
    if not errors and "START_VIEW" in values and "ENABLED_VIEWS" in values:
        if values["START_VIEW"] not in values["ENABLED_VIEWS"]:
            errors["START_VIEW"] = _("The start screen must be one of the screens shown")
    return values, errors


def warnings_for(values):
    """Not errors, just worth showing: folders that do not exist (yet)."""
    notes = {}
    for key, value in values.items():
        field = BY_KEY.get(key)
        if field is None or field.kind != "path" or not value:
            continue
        path = expanduser(value)
        if not os.path.isabs(path):
            path = os.path.join(os.path.dirname(target_path()), path)
        if not os.path.isdir(path):
            notes[key] = _("Folder not found (an unmounted share is fine)")
    return notes


# -- the settings file -------------------------------------------------------


def target_path():
    """The personal settings file in use, or where a new one goes."""
    return getattr(config, "PERSONAL_CONFIG", None) or os.path.join(config.CONFIG_DIR, "config.py")


def read_file(path):
    if not os.path.isfile(path):
        return ""
    with open(path, "rb") as handle:
        return handle.read().decode("utf-8", "replace")


def split_block(text):
    """(text without our block, block text or None)."""
    pattern = re.compile(
        r"\n?" + re.escape(BLOCK_START) + r".*?" + re.escape(BLOCK_END) + r"[^\n]*\n?", re.S
    )
    match = pattern.search(text)
    if not match:
        return text, None
    return text[: match.start()] + "\n" + text[match.end() :], match.group(0)


def evaluate(text):
    """Settings as a file with this text would produce them (like config)."""
    namespace = defaults()
    namespace["os"] = os
    try:
        # Compiled from UTF-8 bytes, as config.py reads the file: Python 2
        # refuses a unicode source with a "# -*- coding -*-" line, and that
        # made the Settings screen show defaults instead of saved values.
        _run(text, namespace)
    except Exception as exc:
        log.warning("Personal settings file has an error (%s); comparing with the defaults", exc)
        namespace = defaults()
        block = split_block(text)[1]
        if block:
            # The mistake is in the lines written by hand: what was chosen
            # on the Settings screen can still be shown (and saved again).
            try:
                _run(block, namespace)
            except Exception:
                return defaults()
    return namespace


def _run(text, namespace):
    exec(compile(python_source(text.encode("utf-8")), "<settings>", "exec"), namespace)


def file_error(path=None):
    """What is wrong with the personal settings file, or None.

    With a mistake in it the whole file is ignored (see config.py), so
    nothing saved here would ever take effect.
    """
    namespace = defaults()
    namespace["os"] = os
    try:
        _run(read_file(path or target_path()), namespace)
    except Exception as exc:
        return to_text(exc)
    return None


def _normal(value):
    """Comparable form: tuples become lists, byte strings text."""
    if isinstance(value, (list, tuple)):
        return [_normal(item) for item in value]
    if isinstance(value, string_types):
        return to_text(value)
    return value


def literal(value, indent=""):
    """Python source for a value (repr, with long lists one item per line)."""
    if (
        isinstance(value, (list, tuple))
        and value
        and (len(value) > 3 or any(isinstance(v, (list, tuple)) for v in value))
    ):
        inner = indent + "    "
        open_, close = ("[", "]") if isinstance(value, list) else ("(", ")")
        lines = [open_]
        for item in value:
            lines.append("%s%s," % (inner, literal(item, inner)))
        lines.append(indent + close)
        return "\n".join(lines)
    if isinstance(value, tuple):
        return "(%s)" % ", ".join(literal(v) for v in value) + ("," if len(value) == 1 else "")
    if isinstance(value, list):
        return "[%s]" % ", ".join(literal(v) for v in value)
    if isinstance(value, string_types):
        text = to_text(value)
        return repr(text)
    return to_text(repr(value))


def render_block(values):
    lines = [
        BLOCK_START,
        "# Edited on the Settings screen. These lines override the ones above.",
    ]
    for field in FIELDS:
        if field.key in values:
            lines.append("%s = %s" % (field.key, literal(values[field.key])))
    lines.append(BLOCK_END)
    return "\n".join(lines) + "\n"


def changed_values(values, base_text):
    base = evaluate(base_text)
    return dict(
        (key, value)
        for key, value in values.items()
        if key in BY_KEY and _normal(value) != _normal(base.get(key))
    )


def save(values, path=None):
    """Write `values` into the personal settings file. Returns its path.

    Raises OSError when the file cannot be
    written; the old file is untouched in that case.
    """
    # Through a symbolic link: the file it points at is the one to replace.
    path = to_text(os.path.realpath(to_fs(path or target_path())))
    original = read_file(path)
    base_text, _old_block = split_block(original)
    if original.strip() and file_error(path):
        broken = path + ".broken"
        log.warning("%s has an error in it; kept as %s", path, broken)
        shutil.copyfile(to_fs(path), to_fs(broken))
        shutil.copymode(to_fs(path), to_fs(broken))
        original = ""
    if not original.strip():
        base_text = NEW_FILE_HEADER
    changed = changed_values(values, base_text)
    text = base_text.rstrip("\n") + "\n"
    if changed:
        text += "\n" + render_block(changed)

    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    temporary = path + ".tmp"
    try:
        with open(temporary, "wb") as handle:
            handle.write(text.encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        # The file may hold a weather key: keep its permissions, and give a
        # new one to its owner only.
        if os.path.exists(path):
            shutil.copymode(to_fs(path), to_fs(temporary))
        else:
            os.chmod(temporary, 0o600)
        replace_file(temporary, path)
    finally:
        if os.path.exists(temporary):
            try:
                os.remove(temporary)
            except EnvironmentError:
                pass
    log.info("Saved %d setting(s) to %s", len(changed), path)
    return path
