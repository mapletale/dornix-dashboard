# -*- coding: utf-8 -*-
"""Make the README screenshots with made-up demo data.

    xvfb-run -a -s "-screen 0 1024x600x24" python tools/screenshots.py OUT_DIR [WxH] [LANG]

Builds a throw-away home folder (films with generated posters, series,
music, recipes, a radio list), feeds the news and weather screens canned
data instead of the network, starts the dashboard in it and saves one PNG
per screen with ImageMagick's ``import``. Nothing outside the temporary
folder and OUT_DIR is written. Needs Pillow (posters) and ImageMagick.
Runs on Python 2.7 and 3.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import io
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "screenshots")
SIZE = sys.argv[2] if len(sys.argv) > 2 else "1024x600"
LANG = sys.argv[3] if len(sys.argv) > 3 else "en"

HOME = tempfile.mkdtemp(prefix="dashboard_demo_")
os.environ[str("HOME")] = str(HOME)
for name in (
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_STATE_HOME",
    "XDG_CACHE_HOME",
    "DASHBOARD_CONFIG",
    "DASHBOARD_LEGACY_ROOT",
):
    os.environ.pop(str(name), None)

FILMS = [
    ("Midnight Orchard", 2019, (38, 70, 83)),
    ("Copper Sky", 2021, (154, 84, 46)),
    ("Glass Harbor", 2017, (40, 96, 140)),
    ("The Quiet Engine", 2015, (70, 70, 78)),
    ("Saltwater Letters", 2022, (31, 110, 110)),
    ("Little Comet", 2020, (110, 60, 130)),
    ("Winter Atlas", 2018, (90, 120, 150)),
    ("Lanterns at Dusk", 2023, (150, 110, 40)),
    ("Paper Bridges", 2016, (120, 50, 60)),
    ("North Line", 2024, (50, 90, 60)),
]
SERIES = [("Night Kitchen", 2, 6, (120, 70, 40)), ("Harbour Lights", 1, 8, (30, 80, 120))]
MUSIC = {
    "Evening Jazz": ["Blue Hour", "Slow Rain", "Late Train", "Window Seat"],
    "Kitchen Radio Mix": ["Morning Toast", "Sunny Side", "Kettle Song"],
    "Piano Pieces": ["Prelude in Grey", "Small Waltz", "Snowfall"],
}
NEWS = [
    "City opens three new cycle lanes along the river",
    "Local bakery celebrates 100 years with free bread on Saturday",
    "Library extends weekend opening hours for the winter",
    "Night trains return on the northern line next month",
    "Farmers' market moves indoors until March",
    "New park playground built with ideas from schoolchildren",
    "Volunteers plant 2,000 trees in the east district",
    "Museum night: free entry to twelve museums this Friday",
]


NEWS_RU = [
    "В городе открыли три новые велодорожки вдоль реки",
    "Пекарня на углу отмечает 100 лет: в субботу хлеб бесплатно",
    "Библиотека продлевает часы работы по выходным на зиму",
    "Ночные поезда вернутся на северную линию в следующем месяце",
    "Фермерский рынок до марта переезжает под крышу",
    "Новую детскую площадку построили по идеям школьников",
    "Волонтёры посадили 2000 деревьев в восточном районе",
    "Ночь музеев: в пятницу вход в двенадцать музеев свободный",
]
TIMERS = {"en": ("Tea", "Pasta", "Bread"), "ru": ("Чай", "Макароны", "Хлеб")}


def write(path, data=b""):
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    with io.open(path, "wb") as handle:
        handle.write(data)


def poster(path, title, year, colour):
    from PIL import Image, ImageDraw, ImageFont

    width, height = 400, 600
    image = Image.new("RGB", (width, height), colour)
    draw = ImageDraw.Draw(image)
    for y in range(height):
        shade = int(90 * y / height)
        draw.line([(0, y), (width, y)], fill=tuple(max(0, c - shade) for c in colour))
    draw.ellipse([90, 150, 310, 370], outline=(255, 255, 255))
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    try:
        # Basic layout: Pillow's optional libraqm has crashed with
        # mismatched system libraries, and posters need no complex scripts.
        basic = {"layout_engine": ImageFont.LAYOUT_BASIC} if hasattr(ImageFont, "LAYOUT_BASIC") else {}
        big = ImageFont.truetype(font_path, 40, **basic)
        small = ImageFont.truetype(font_path, 26, **basic)
    except Exception:
        big = small = ImageFont.load_default()
    words, lines, line = title.split(), [], ""
    for word in words:
        if len(line + " " + word) > 12 and line:
            lines.append(line)
            line = word
        else:
            line = (line + " " + word).strip()
    lines.append(line)
    y = 440
    for text in lines:
        draw.text((30, y), text, font=big, fill=(255, 255, 255))
        y += 46
    draw.text((30, 40), str(year), font=small, fill=(230, 230, 230))
    write(path)
    image.save(path, "JPEG", quality=88)


def build_library():
    video = os.path.join(HOME, "Videos")
    for title, year, colour in FILMS:
        folder = os.path.join(video, "Movies", "%s (%d)" % (title, year))
        write(os.path.join(folder, "%s (%d).mkv" % (title, year)))
        poster(os.path.join(folder, "poster.jpg"), title, year, colour)
    for title, seasons, episodes, colour in SERIES:
        folder = os.path.join(video, "Series", title)
        poster(os.path.join(folder, "poster.jpg"), title, 2020, colour)
        for season in range(1, seasons + 1):
            for episode in range(1, episodes + 1):
                write(
                    os.path.join(folder, "Season %d" % season, "S%02dE%02d.mkv" % (season, episode))
                )
    for album, tracks in MUSIC.items():
        for number, track in enumerate(tracks, 1):
            write(os.path.join(HOME, "Music", album, "%02d %s.mp3" % (number, track)))


def write_settings():
    text = (
        "# Demo settings for the screenshots\n"
        "LANGUAGE = %r\n"
        "WEATHER_PROVIDER = 'demo'\n"
        "WEATHER_COORDS = (52.52, 13.40)\n"
        "RSS_FEEDS = ['https://news.example.org/rss']\n"
        "RADIO_STATIONS = [('Jazz Radio', 'http://radio.example.org/jazz'),\n"
        "                  ('Classic FM', 'http://radio.example.org/classic'),\n"
        "                  ('City News', 'http://radio.example.org/news')]\n"
        "DISABLE_SCREEN_BLANKING = False\n"
        "HOTKEYS_ENABLED = False\n"
        "IDLE_SCREEN_AFTER_MIN = 0\n" % str(LANG)
    )
    path = os.path.join(HOME, ".config", "dornix-dashboard", "config.py")
    write(path, text.encode("utf-8"))


def fake_network():
    from dornix_dashboard.core import plugins
    from dornix_dashboard.services import news, weather

    class DemoWeather(weather.WeatherProvider):
        name = "demo"
        title = "Demo data"
        needs_key = False

        def fetch(self, latitude, longitude, units, language):
            now = int(time.time()) // 3600 * 3600
            hours = [now + 3600 * i for i in range(48)]
            day0 = now - now % 86400
            data = {
                "current": {"temperature_2m": 7.4, "weather_code": 2},
                "hourly": {
                    "time": hours,
                    "temperature_2m": [
                        6 + 4 * ((i % 24) in range(9, 17)) + (i % 5) * 0.4 for i in range(48)
                    ],
                    "weather_code": [[2, 3, 61, 1][(i // 6) % 4] for i in range(48)],
                    "precipitation_probability": [[10, 20, 70, 5][(i // 6) % 4] for i in range(48)],
                },
                "daily": {
                    "time": [day0 + 86400 * i for i in range(6)],
                    "temperature_2m_min": [3, 4, 2, 1, 3, 5],
                    "temperature_2m_max": [9, 11, 8, 6, 10, 12],
                    "weather_code": [2, 61, 3, 71, 1, 0],
                    "precipitation_probability_max": [20, 80, 30, 60, 10, 0],
                    "sunrise": [day0 + 7 * 3600 + 50 * 60],
                    "sunset": [day0 + 16 * 3600 + 5 * 60],
                },
            }
            return weather.OpenMeteo.parse(data, aqi=2)

    plugins.register("weather", DemoWeather)
    headlines = NEWS_RU if LANG == "ru" else NEWS
    items = "".join("<item><title>%s</title></item>" % title for title in headlines)
    feed = (
        "<?xml version='1.0'?><rss><channel><title>Demo</title>%s</channel></rss>" % items
    ).encode("utf-8")
    news.fetch_url = lambda url, *args, **kwargs: feed


def start_timers(app, labels):
    app.timers.start(7 * 60, labels[0])
    app.timers.start(23 * 60 + 30, labels[1])
    app.timers.start(55 * 60, labels[2])


def pick_film(app):
    view = app.views["video"]
    films = [item for item in view.grid.items if item.get("type") != "series"]
    if films:
        view._select_item(films[min(2, len(films) - 1)])


def capture(name):
    path = os.path.join(OUT, "%s.png" % name)
    subprocess.check_call(["import", "-window", "root", "-crop", SIZE + "+0+0", path])
    print("saved", path)


def main():
    if not os.path.isdir(OUT):
        os.makedirs(OUT)
    build_library()
    write_settings()
    sys.path.insert(0, os.path.join(ROOT, "src"))
    from dornix_dashboard import config

    config.FULLSCREEN = False
    config.WINDOW_SIZE = config.SCREEN_SIZE = SIZE
    config.migrate_files()
    for folder in (
        config.DATA_DIR,
        config.STATE_DIR,
        config.THUMBS_DIR,
        config.FLAG_DIR,
        config.RECIPES_DIR,
    ):
        if not os.path.isdir(folder):
            os.makedirs(folder)
    fake_network()
    from dornix_dashboard.core.video import VideoManager

    VideoManager().scan_library()
    from dornix_dashboard.ui.app import Dashboard

    labels = TIMERS.get(LANG, TIMERS["en"])
    app = Dashboard()
    app.geometry("%s+0+0" % SIZE)
    steps = [
        (6000, "home", None),
        (3500, "video", lambda: pick_film(app)),
        (2500, "music", None),
        (2500, "radio", None),
        (2500, "recipes", lambda: app.views["recipes"].show(1)),
        (2500, "timers", lambda: start_timers(app, labels)),
        (2500, "settings", None),
    ]
    state = {"index": 0}

    def step():
        if state["index"] > 0:
            capture("%02d_%s" % (state["index"], steps[state["index"] - 1][1]))
        if state["index"] >= len(steps):
            app.destroy()
            return
        delay, view, extra = steps[state["index"]]
        state["index"] += 1
        app.show_view(view)
        if extra:
            app.after(300, extra)
        app.after(delay, step)

    app.after(1500, step)
    app.mainloop()
    shutil.rmtree(HOME, ignore_errors=True)


if __name__ == "__main__":
    main()
