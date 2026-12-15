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
# Albums: (folder, cover file or "tags" or None, colour, tracks). Covers come
# as picture files, inside the MP3 tags or not at all (a coloured tile).
MUSIC = [
    ("Nora Vale/2019 - Evening Jazz", "cover.jpg", (40, 70, 110),
     ["Blue Hour", "Slow Rain", "Late Train", "Window Seat", "Last Call"]),
    ("Kitchen Radio Mix", "tags", (170, 90, 40), ["Morning Toast", "Sunny Side", "Kettle Song"]),
    ("Ilya Marsh - Piano Pieces (2021)", "folder.png", (90, 90, 100),
     ["Prelude in Grey", "Small Waltz", "Snowfall"]),
    ("The Harbour Sessions/CD1", "../front.jpg", (30, 110, 120), ["Tide In", "Rope and Sail"]),
    ("The Harbour Sessions/CD2", None, None, ["Fog Bell", "Tide Out"]),
    ("Northern Lights", None, None, ["Aurora", "Polar Night", "Ice Road"]),
    ("Summer Roads", "cover.jpg", (190, 140, 50), ["Open Window", "Dust and Sun", "Highway 9"]),
    ("Morning Coffee", "cover.jpg", (110, 70, 50), ["Espresso", "Oat Milk", "Second Cup"]),
    ("Lullabies", "folder.jpg", (100, 70, 140), ["Little Star", "Moon Boat"]),
]
LOOSE_TRACKS = ["Doorbell Song"]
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


def album_cover(path, title, colour, tall=False):
    """A made-up album cover; saved to `path`, or returned as JPEG bytes."""
    from PIL import Image, ImageDraw, ImageFont

    width, height = (500, 560) if tall else (600, 600)
    image = Image.new("RGB", (width, height), colour)
    draw = ImageDraw.Draw(image)
    for y in range(height):
        shade = int(110 * y / height)
        draw.line([(0, y), (width, y)], fill=tuple(max(0, c - shade) for c in colour))
    light = tuple(min(255, c + 90) for c in colour)
    for step in range(6):
        inset = 70 + step * 28
        draw.ellipse([inset, inset - 30, width - inset, width - inset - 30], outline=light)
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    try:
        basic = {"layout_engine": ImageFont.LAYOUT_BASIC} if hasattr(ImageFont, "LAYOUT_BASIC") else {}
        big = ImageFont.truetype(font_path, 44, **basic)
    except Exception:
        big = ImageFont.load_default()
    draw.text((36, height - 90), title.upper(), font=big, fill=(255, 255, 255))
    if path is None:
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=88)
        return buffer.getvalue()
    write(path)
    image.save(path, "PNG" if path.endswith(".png") else "JPEG")
    return None


def id3_with_cover(picture):
    """An ID3v2.3 tag holding `picture` as the front cover."""
    body = b"\x00image/jpeg\x00\x03\x00" + picture
    size = len(body)
    frame = b"APIC" + bytearray([(size >> 24) & 255, (size >> 16) & 255, (size >> 8) & 255,
                                 size & 255, 0, 0]) + body
    total = len(frame)
    syncsafe = bytearray([(total >> 21) & 127, (total >> 14) & 127, (total >> 7) & 127, total & 127])
    return bytes(b"ID3\x03\x00\x00" + syncsafe + frame)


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
    music = os.path.join(HOME, "Music")
    for folder, cover, colour, tracks in MUSIC:
        path = os.path.join(music, *folder.split("/"))
        title = folder.split("/")[-1].split(" - ")[-1].split(" (")[0]
        if folder.endswith("CD1"):
            title = folder.split("/")[0]
        tags = b""
        if cover == "tags":
            tags = id3_with_cover(album_cover(None, title, colour))
        elif cover:
            album_cover(os.path.normpath(os.path.join(path, cover)), title, colour,
                        tall=cover.endswith(".png"))
        for number, track in enumerate(tracks, 1):
            write(os.path.join(path, "%02d %s.mp3" % (number, track)), tags)
    for track in LOOSE_TRACKS:
        write(os.path.join(music, "%s.mp3" % track))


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


def play_album(app):
    view = app.views["music"]
    view._on_album_tap(view.manager.get_albums()[1])
    view.show_albums()


def pretend_playing(app):
    """No real sound in a screenshot run: the files are empty."""
    engine = app.engine
    state = {"active": False}

    def play_music(path, title=None, on_finished=None, start_time=0):
        state["active"] = True
        engine.source = engine.SOURCE_MUSIC
        engine.owner = "music"
        engine.current_title = title
        return True

    engine.play_music = play_music
    engine.is_active = lambda: state["active"]
    engine.is_paused = lambda: False
    engine.get_position = lambda: (83.0, 241.0)


def open_album(app):
    view = app.views["music"]
    view.open_list(view.manager.get_albums()[0]["key"])
    view.play_index(1)


def open_more(app):
    view = app.views["music"]
    view.show_more()


def open_tags(app):
    view = app.views["music"]
    album = view.manager.get_albums()[0]["key"]
    for tag in ("Japanese", "Chill", "Live"):
        view.manager.tags.add("album", album, tag)
    view.show_tag_editor()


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
    pretend_playing(app)
    steps = [
        (6000, "home", None),
        (3500, "video", lambda: pick_film(app)),
        (3000, "music", lambda: play_album(app)),
        (2500, "radio", None),
        (2500, "recipes", lambda: app.views["recipes"].show(1)),
        (2500, "timers", lambda: start_timers(app, labels)),
        (2500, "settings", None),
        (3000, "music", lambda: open_album(app), "music_album"),
        (2500, "music", lambda: open_more(app), "music_more"),
        (2500, "music", lambda: open_tags(app), "music_tags"),
    ]
    state = {"index": 0}

    def step():
        if state["index"] > 0:
            done = steps[state["index"] - 1]
            name = done[3] if len(done) > 3 else done[1]
            capture("%02d_%s" % (state["index"], name))
        if state["index"] >= len(steps):
            app.destroy()
            return
        delay, view, extra = steps[state["index"]][:3]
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
