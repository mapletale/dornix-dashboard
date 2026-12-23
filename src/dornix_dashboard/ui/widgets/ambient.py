# -*- coding: utf-8 -*-
"""The idle screen and the night screen, drawn over the whole window.

A single Canvas placed on top of everything: a large clock, the date, the
weather and its next hours, running timers and what is playing - at a
glance from across the room. In the day it can sit over photos from a
folder; at night it is a dim clock on black that moves a few pixels every
minute, so nothing burns into the panel. Any touch, click or key brings
the interface back; the touch that does so is not passed on, so waking
the screen never presses a button by accident.

When it shows is decided by core.ambient.AmbientPolicy.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import datetime
import os
import random
import time
try:
    import Tkinter as tk
    import tkFont as tkfont
except ImportError:  # Python 3, for development checks
    import tkinter as tk
    import tkinter.font as tkfont

from dornix_dashboard import config
from dornix_dashboard.core import display, mainthread
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.ambient import MODE_IDLE, MODE_NIGHT, MODE_NONE, AmbientPolicy
from dornix_dashboard.core.i18n import format_long_date
from dornix_dashboard.core.thumbnails import HAS_PIL, Image, ImageOps, ImageTk
from dornix_dashboard.core.utils import format_duration, get_logger
from dornix_dashboard.ui.widgets.forecast import hour_label, hour_text
from dornix_dashboard.core.compat import start_daemon, walk

log = get_logger("Ambient")

PHOTO_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif")
MAX_PHOTOS = 5000
BURN_IN_SHIFT_PX = 14


def list_photos(folder):
    """Image files under `folder` (recursively), up to MAX_PHOTOS."""
    found = []
    if not folder or not os.path.isdir(folder):
        return found
    for root, dirs, files in walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            if name.lower().endswith(PHOTO_EXTENSIONS) and not name.startswith("."):
                found.append(os.path.join(root, name))
                if len(found) >= MAX_PHOTOS:
                    return found
    return found


def fit_photo(image, width, height, mode="contain"):
    """Scale a PIL image to the screen: whole picture, or filling it."""
    if ImageOps is not None:
        try:
            image = ImageOps.exif_transpose(image)
        except Exception:
            pass
    image = image.convert("RGB")
    if mode == "cover":
        return ImageOps.fit(image, (width, height))
    # image.size rather than .width/.height, which older PIL lacks.
    image_w, image_h = image.size
    scale = min(float(width) / image_w, float(height) / image_h)
    size = (max(1, int(image_w * scale)), max(1, int(image_h * scale)))
    return image.resize(size)


class AmbientScreen(object):
    def __init__(
        self, root, weather=None, timers=None, video_player=None, now_playing=None, next_alarm=None,
        alarm_ringing=None,
    ):
        self.root = root
        self.weather = weather
        self.timers = timers
        self.video_player = video_player
        # A function returning the "now playing" text, or None.
        self.now_playing = now_playing
        # A function returning the next alarm's datetime, or None.
        self.next_alarm = next_alarm
        # A function telling whether an alarm rings now: its card with the
        # Stop button must stay in sight, however long nobody touches it.
        self.alarm_ringing = alarm_ringing
        self.policy = AmbientPolicy()
        self.mode = MODE_NONE
        self.screen_is_off = False
        self.last_activity = time.time()

        self._portrait = False
        self.photos = []
        self._photo_index = -1
        self._photo_image = None  # keeps the PhotoImage alive
        self._photo_shown_at = 0.0
        self._photo_loading = False
        self._shift = (0, 0)

        self.canvas = tk.Canvas(root, bg="#000000", highlightthickness=0, bd=0)
        try:
            self.canvas.config(cursor="none")
        except tk.TclError:
            pass  # a Tk without the blank cursor
        self.canvas.bind("<ButtonPress>", self._on_touch)
        self.canvas.bind("<Configure>", lambda e: self._layout())

        for sequence in ("<Motion>", "<ButtonPress>", "<KeyPress>", "<MouseWheel>"):
            root.bind_all(sequence, self._on_activity, add="+")

        if not self.policy.enabled:
            log.info("Idle and night screens are off")
            return
        folder = getattr(config, "IDLE_PHOTOS_DIR", None)
        if folder and HAS_PIL:
            start_daemon(self._scan_photos, (folder,))
        elif folder:
            log.warning("IDLE_PHOTOS_DIR is set but Pillow is missing; no photos")
        self.root.after(1000, self._tick)

    # -- activity ------------------------------------------------------------

    def _on_activity(self, _event=None):
        self.last_activity = time.time()
        if self.screen_is_off:
            self._screen_on()

    def _on_touch(self, _event=None):
        self._on_activity()
        self.hide()
        return "break"

    def poke(self):
        """Something happened that someone should see (a timer rang)."""
        self._on_activity()
        self.hide()

    # -- the clock -------------------------------------------------------------

    def _alerting(self):
        try:
            if self.alarm_ringing is not None and self.alarm_ringing():
                return True
            return any(t.get("ringing") for t in self.timers.get_running())
        except Exception:
            return False

    def _tick(self):
        try:
            video = bool(self.video_player and self.video_player.is_active())
            alerting = self._alerting()
            mode, screen_off = self.policy.decide(
                datetime.datetime.now(),
                time.time() - self.last_activity,
                video,
                alerting,
            )
            if mode != self.mode:
                if mode is MODE_NONE:
                    self.hide()
                else:
                    self.show(mode)
            if self.mode is not MODE_NONE:
                self._draw()
            if screen_off and not self.screen_is_off:
                if display.screen_off():
                    self.screen_is_off = True
            elif alerting and self.screen_is_off:
                self._screen_on()
        except Exception:
            log.exception("Idle screen update failed")
        self.root.after(1000, self._tick)

    def _screen_on(self):
        self.screen_is_off = False
        display.screen_on(keep_awake=getattr(config, "DISABLE_SCREEN_BLANKING", True))

    # -- showing -----------------------------------------------------------------

    def show(self, mode):
        self.mode = mode
        self._shift = (0, 0)
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)
        # Canvas.lift() raises canvas items; this raises the widget.
        tk.Misc.tkraise(self.canvas)
        self._photo_shown_at = 0.0
        if mode == MODE_NIGHT:
            self._clear_photo()
        self._layout()
        log.info("Showing the %s screen", mode)

    def hide(self):
        if self.mode is MODE_NONE:
            return
        self.mode = MODE_NONE
        self.canvas.place_forget()
        self._clear_photo()

    def _clear_photo(self):
        self.canvas.delete("photo")
        self._photo_image = None

    def _colours(self):
        if self.mode == MODE_NIGHT:
            colour = getattr(config, "NIGHT_CLOCK_COLOR", "#7A3B32")
            return colour, colour, colour
        return T.TEXT, T.TEXT_MUTED, T.GOLD

    def _layout(self):
        """Create the text items; _draw() only changes their text."""
        canvas = self.canvas
        canvas.delete("text")
        width = max(1, canvas.winfo_width() or T.SCREEN_W)
        height = max(1, canvas.winfo_height() or T.SCREEN_H)
        main, muted, accent = self._colours()
        night = self.mode == MODE_NIGHT
        portrait = height > width
        # Negative sizes are pixels, so the text is a share of the screen on
        # any monitor, whatever the DPI. The clock is a share of the height,
        # made smaller where "88:88" would not fit the width; on a tall
        # screen the other text follows the shorter side.
        base = min(height, int(width * 0.75))
        margin = int(min(width, height) * 0.05)
        clock_px = -self._fit_clock(int(height * (0.26 if night else 0.22)), width - 2 * margin)
        small_px = -max(12, int(base * 0.035))
        medium_px = -max(14, int(base * 0.05))
        self._geometry = (width, height, margin)
        self._portrait = portrait

        shadow = not night
        items = {}

        def text(key, x, y, anchor, size, colour, family=None, weight="bold"):
            font = (family or T.FAMILY, size, weight)
            justify = (
                tk.RIGHT
                if anchor.endswith("e")
                else (tk.CENTER if anchor in ("n", "s", "center") else tk.LEFT)
            )
            if shadow:
                canvas.create_text(
                    x + 2,
                    y + 2,
                    text="",
                    anchor=anchor,
                    font=font,
                    fill="#000000",
                    tags=("text", key + "_shadow"),
                    justify=justify,
                )
            items[key] = canvas.create_text(
                x,
                y,
                text="",
                anchor=anchor,
                font=font,
                fill=colour,
                tags=("text", key),
                justify=justify,
            )

        if night:
            cx, cy = width // 2, height // 2
            text("clock", cx, cy, "center", clock_px, main, T.FAMILY_CLOCK)
            text("date", cx, cy - int(clock_px * 0.65), "center", medium_px, muted, weight="normal")
            text("info", cx, height - margin, "s", small_px, muted, weight="normal")
            text("timers", cx, margin, "n", medium_px, accent)
        else:
            # Bottom-left: the date with the clock above it. The weather sits
            # in the bottom-right corner, or above the clock on a tall
            # screen, where the corner is too narrow for both;
            # _stack_idle() places them from their measured boxes.
            side = "sw" if portrait else "se"
            weather_x = margin if portrait else width - margin
            text("clock", margin, height - margin, "sw", clock_px, main, T.FAMILY_CLOCK)
            text("date", margin, height - margin, "sw", medium_px, muted)
            text("weather", weather_x, height - margin, side, medium_px, accent)
            text("forecast", weather_x, height - margin, side, small_px, muted, weight="normal")
            text("timers", width - margin, margin, "ne", medium_px, accent)
            text("info", margin, margin, "nw", small_px, muted)
        self._items = items
        self._draw()

    def _set(self, key, value):
        item = self._items.get(key)
        if item is None:
            return
        self.canvas.itemconfig(item, text=value)
        self.canvas.itemconfig(key + "_shadow", text=value)

    def _draw(self):
        now = datetime.datetime.now()
        if config.CLOCK_FORMAT_24H:
            clock = now.strftime("%H:%M")
        else:
            clock = now.strftime("%I:%M").lstrip("0")
        self._set("clock", clock)
        self._set("date", format_long_date(now))
        self._set("timers", self._timers_text())

        info = self.now_playing() if self.now_playing else None
        weather_line = self._weather_text()
        if self.mode == MODE_NIGHT:
            parts = [p for p in (weather_line, self._alarm_text(), info) if p]
            self._set("info", "   ".join(parts))
            self._burn_in_shift(now)
        else:
            self._set("info", "%s %s" % (T.icon("music"), info) if info else "")
            self._set("weather", weather_line)
            self._set("forecast", self._forecast_text())
            self._stack_idle()
            self._next_photo()

    @staticmethod
    def _fit_clock(size_px, max_width):
        """The clock size in pixels, made smaller if "88:88" would not fit."""
        try:
            font = tkfont.Font(family=T.FAMILY_CLOCK, size=-size_px, weight="bold")
            needed = font.measure("88:88")
        except tk.TclError:
            return size_px
        if needed > max_width > 0:
            return max(12, int(size_px * max_width / float(needed)))
        return size_px

    def _top_of(self, key, default):
        """Top edge of a text item, or ``default`` while it is empty."""
        item = self._items.get(key)
        if item is None or not self.canvas.itemcget(item, "text"):
            return default
        box = self.canvas.bbox(item)
        return box[1] if box else default

    def _place(self, key, x, y):
        self.canvas.coords(self._items[key], x, y)
        self.canvas.coords(key + "_shadow", x + 2, y + 2)

    def _stack_idle(self):
        """Stack the idle screen's bottom texts from their measured boxes.

        How tall each one is depends on the font, the language and how many
        forecast hours there are, so each line is put just above the one
        below it: the clock above the date, the current weather above the
        forecast, and on a tall screen the whole weather block above the
        clock.
        """
        width, height, margin = self._geometry
        gap = max(4, margin // 3)
        bottom = height - margin
        clock_y = self._top_of("date", bottom) - gap
        self._place("clock", margin, clock_y)
        if self._portrait:
            x = margin
            forecast_y = self._top_of("clock", clock_y) - gap
        else:
            x = width - margin
            forecast_y = bottom
        self._place("forecast", x, forecast_y)
        self._place("weather", x, self._top_of("forecast", forecast_y) - gap)

    def _burn_in_shift(self, now):
        """Move the night clock a little every minute."""
        chance = random.Random(now.hour * 60 + now.minute)
        target = (
            chance.randint(-BURN_IN_SHIFT_PX, BURN_IN_SHIFT_PX),
            chance.randint(-BURN_IN_SHIFT_PX, BURN_IN_SHIFT_PX),
        )
        if target != self._shift:
            dx, dy = target[0] - self._shift[0], target[1] - self._shift[1]
            self.canvas.move("text", dx, dy)
            self._shift = target

    def _alarm_text(self):
        moment = self.next_alarm() if self.next_alarm else None
        if not moment:
            return ""
        if moment - datetime.datetime.now() > datetime.timedelta(hours=24):
            return ""
        return "%s %s" % (T.icon("alarm"), moment.strftime("%H:%M"))

    def _timers_text(self):
        if not self.timers:
            return ""
        lines = []
        for timer in self.timers.get_running()[:3]:
            name = timer.get("title") or timer.get("label") or ""
            value = format_duration(timer["remaining"])
            lines.append(("%s  %s" % (name, value)).strip())
        return "\n".join(lines)

    def _weather_text(self):
        weather = self.weather
        if not weather or not getattr(weather, "enabled", False) or weather.temperature is None:
            return ""
        return "%d%s  %s" % (weather.temperature, weather.unit_symbol(), weather.description)

    def _forecast_text(self):
        weather = self.weather
        if not weather or not getattr(weather, "enabled", False):
            return ""
        hours = weather.upcoming_hours(3)
        return "\n".join("%s  %s" % (hour_label(e["time"]), hour_text(e)) for e in hours)

    # -- photos ------------------------------------------------------------------

    def _scan_photos(self, folder):
        photos = list_photos(folder)
        random.shuffle(photos)
        log.info("Idle screen: %d photo(s) in %s", len(photos), folder)
        mainthread.post(setattr, self, "photos", photos)

    def _next_photo(self):
        if not self.photos or self._photo_loading or self.mode != MODE_IDLE:
            return
        interval = max(5, int(getattr(config, "IDLE_PHOTO_INTERVAL_SEC", 60)))
        if time.time() - self._photo_shown_at < interval:
            return
        self._photo_index = (self._photo_index + 1) % len(self.photos)
        path = self.photos[self._photo_index]
        width, height, _margin = self._geometry
        self._photo_loading = True
        start_daemon(self._load_photo, (path, width, height))

    def _load_photo(self, path, width, height):
        """Worker thread: decode and scale; Tk gets the result."""
        image = None
        try:
            image = Image.open(path)
            # JPEG can decode at a fraction of its size directly, which on
            # a slow CPU is the difference between a second and ten.
            image.draft("RGB", (width, height))
            image = fit_photo(image, width, height, getattr(config, "IDLE_PHOTO_FIT", "contain"))
        except Exception as exc:
            log.warning("Could not show %s: %s", path, exc)
            image = None
        mainthread.post(self._photo_ready, image)

    def _photo_ready(self, image):
        self._photo_loading = False
        self._photo_shown_at = time.time()
        if image is None or self.mode != MODE_IDLE:
            return
        try:
            photo = ImageTk.PhotoImage(image)
        except Exception:
            log.exception("Could not display a photo")
            return
        width, height, _margin = self._geometry
        self.canvas.delete("photo")
        self.canvas.create_image(
            width // 2, height // 2, image=photo, anchor="center", tags="photo"
        )
        self.canvas.tag_lower("photo")
        self._photo_image = photo
