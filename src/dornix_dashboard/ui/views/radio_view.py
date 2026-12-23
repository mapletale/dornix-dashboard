# -*- coding: utf-8 -*-
"""Radio screen.

Stations come from the list in config. There is no editor here: a station
list changes once or twice a year, and typing a stream URL on a touch screen
trackpad is worse than editing one line of a text file.

Stations are drawn as tiles rather than a list. A handful of rows left
three quarters of the screen empty and used almost none of its width,
while a tile is a large target for a trackpad and can carry a colour that
makes each station recognisable without reading it.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk

from dornix_dashboard import config
from dornix_dashboard.core import state
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _
from dornix_dashboard.core.compat import to_text
from dornix_dashboard.core.utils import get_logger
from dornix_dashboard.ui.components import safe_text, truncate

log = get_logger("RadioView")


# Shown after your own stations while RADIO_EXAMPLE_STATIONS is on, so the
# screen is not empty on a new installation. Plain http: also plays on old
# VLC builds whose TLS is too old for today's https servers.
EXAMPLE_STATIONS = (
    ("Radio Paradise", "http://stream.radioparadise.com/mp3-128"),
    ("SomaFM Groove Salad", "http://ice1.somafm.com/groovesalad-128-mp3"),
    ("Radio Swiss Jazz", "http://stream.srg-ssr.ch/m/rsj/mp3_128"),
    ("Radio Swiss Classic", "http://stream.srg-ssr.ch/m/rsc_de/mp3_128"),
    ("BBC World Service", "http://stream.live.vc.bbcmedia.co.uk/bbc_world_service"),
    ("Radio Record", "http://radiorecord.hostingradio.ru/rr_main96.aacp"),
)


def load_stations():
    """Your stations (or the single legacy setting), then the examples."""
    stations = []
    for entry in getattr(config, "RADIO_STATIONS", None) or []:
        try:
            label, url = entry[0], entry[1]
        except (TypeError, IndexError):
            continue
        if url:
            stations.append((safe_text(label) or safe_text(url), url))

    if not stations and getattr(config, "RADIO_URL", None):
        stations.append((safe_text(config.RADIO_LABEL) or "Radio", config.RADIO_URL))
    if getattr(config, "RADIO_EXAMPLE_STATIONS", True):
        known = set(url for _label, url in stations)
        stations.extend(entry for entry in EXAMPLE_STATIONS if entry[1] not in known)
    return stations


STATE_FILE = "radio.json"


def last_station_url(stations=None):
    """The station played last, if it is still in the list."""
    if not getattr(config, "RADIO_REMEMBER_LAST", True):
        return None
    data = state.load(STATE_FILE, {}) or {}
    url = data.get("last_url") if isinstance(data, dict) else None
    stations = load_stations() if stations is None else stations
    if url and any(url == station for _label, station in stations):
        return url
    return None


def tile_columns(available_width):
    """How many tiles fit across, given the width on offer."""
    if config.RADIO_TILE_COLUMNS != "auto":
        return max(1, int(config.RADIO_TILE_COLUMNS))
    cell = T.RADIO_TILE_MIN_W + T.SP_S
    return max(1, int(available_width // max(1, cell)))


class RadioView(tk.Frame):
    def __init__(
        self,
        parent,
        audio_engine,
        on_now_playing=None,
        on_state_change=None,
        sleep_timer=None,
        **kwargs
    ):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, **kwargs)
        self.engine = audio_engine
        self.sleep_timer = sleep_timer
        self.on_now_playing = on_now_playing
        # Lets the shell follow what this screen is doing.
        self.on_state_change = on_state_change

        self.stations = load_stations()
        self.tiles = {}
        self.current_url = None
        self._columns = 0
        # Why playback last ended, shown under the station name: "the
        # stream dropped" must not look the same as "you pressed stop".
        self._notice = None
        self._stopping = False

        self._build()
        self._paint()
        # The engine is the single source of truth for what is playing:
        # music, an announcement or a lost stream all change it without
        # this screen being asked.
        self.engine.add_listener(self._on_engine_change)

    def _on_engine_change(self, source, _owner, _title):
        if source == self.engine.SOURCE_RADIO:
            url = self.engine.current_path
            self._notice = None
        else:
            url = None
            if self.current_url and not self._stopping:
                # The sleep timer, an alarm or a key may have stopped it too.
                if source is None and self.engine.stream_lost:
                    self._notice = _("The stream stopped - check the network or try again")
                else:
                    self._notice = None
        self.current_url = url
        try:
            self._paint()
        except Exception:
            log.exception("Could not repaint the radio screen")

    # -- layout ------------------------------------------------------------

    def _build(self):
        banner = tk.Frame(self, bg=T.BG_SURFACE)
        banner.pack(side=tk.TOP, fill=tk.X, padx=T.SP_M, pady=(T.SP_M, T.SP_S))

        inner = tk.Frame(banner, bg=T.BG_SURFACE)
        inner.pack(fill=tk.X, padx=T.SP_M, pady=T.SP_S)

        self.state_icon = tk.Label(
            inner, text=T.icon("radio"), bg=T.BG_SURFACE, fg=T.TEXT_DIM, font=T.font(T.SIZE_H1)
        )
        self.state_icon.pack(side=tk.LEFT, padx=(0, T.SP_M))

        text = tk.Frame(inner, bg=T.BG_SURFACE)
        text.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.now_label = tk.Label(
            text, text="", bg=T.BG_SURFACE, fg=T.TEXT, font=T.font(T.SIZE_H2, "bold"), anchor="w"
        )
        self.now_label.pack(anchor="w", fill=tk.X)

        self.hint_label = tk.Label(
            text, text="", bg=T.BG_SURFACE, fg=T.TEXT_DIM, font=T.font(T.SIZE_TINY), anchor="w"
        )
        self.hint_label.pack(anchor="w", fill=tk.X)

        self.btn_stop = tk.Label(
            inner,
            text="{}  {}".format(T.icon("stop"), _("STOP")),
            bg=T.BG_RAISED,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_SMALL, "bold"),
            padx=T.SP_L,
            pady=T.SP_S,
        )
        self.btn_stop.pack(side=tk.RIGHT)
        self.btn_stop.bind("<Button-1>", lambda e: self.stop())
        if self.sleep_timer is not None:
            from dornix_dashboard.ui.widgets.sleep_button import SleepButton

            SleepButton(inner, self.sleep_timer).pack(side=tk.RIGHT, padx=(0, T.SP_S))

        self.grid_area = tk.Frame(self, bg=T.BG_DEEP)
        self.grid_area.pack(fill=tk.BOTH, expand=True, padx=T.SP_M, pady=(0, T.SP_M))
        self.grid_area.bind("<Configure>", self._on_resize)

        self._render()

    def _on_resize(self, event):
        # Only rebuild when the number of columns actually changes; a
        # resize otherwise arrives many times for one movement.
        columns = tile_columns(event.width)
        if columns != self._columns:
            self._render(width=event.width)

    def _render(self, width=None):
        for widget in self.grid_area.winfo_children():
            widget.destroy()
        self.tiles = {}

        if not self.stations:
            tk.Label(
                self.grid_area,
                text=_("No stations yet.\n\nAdd them on the Settings screen, under Radio."),
                bg=T.BG_DEEP,
                fg=T.TEXT_DIM,
                font=T.font(T.SIZE_BODY),
                justify="left",
            ).pack(anchor="w", pady=T.SP_L)
            return

        if width is None:
            width = self.grid_area.winfo_width()
            if width <= 1:
                width = T.CONTENT_W - T.SP_M * 2
        columns = tile_columns(width)
        self._columns = columns

        for column in range(columns):
            self.grid_area.grid_columnconfigure(column, weight=1, uniform="station")

        rows = (len(self.stations) + columns - 1) // columns
        # Rows share the height rather than each taking a fixed slice, so
        # three stations fill the screen as readily as twelve instead of
        # leaving most of it blank.
        for row in range(rows):
            self.grid_area.grid_rowconfigure(row, weight=1, uniform="stations")

        palette = config.RADIO_TILE_COLOURS or [T.BG_RAISED]
        for index, (label, url) in enumerate(self.stations):
            row, column = divmod(index, columns)
            colour = palette[index % len(palette)]
            self._build_tile(label, url, colour, row, column, index)

        self._paint()

    def _build_tile(self, label, url, colour, row, column, index):
        tile = tk.Frame(self.grid_area, bg=colour, height=T.RADIO_TILE_H, width=T.RADIO_TILE_MIN_W)
        tile.grid(row=row, column=column, sticky="nsew", padx=T.SP_XS, pady=T.SP_XS)
        tile.grid_propagate(False)

        body = tk.Frame(tile, bg=colour)
        body.pack(fill=tk.BOTH, expand=True, padx=T.SP_M, pady=T.SP_S)

        # The number sits at the top and the name is centred beneath it, so
        # a tall tile does not leave its text stranded in one corner.
        number = tk.Label(
            body,
            text="%02d" % (index + 1),
            bg=colour,
            fg=T.TEXT_MUTED,
            font=T.font(T.SIZE_RADIO_NOTE, "bold"),
            anchor="w",
        )
        number.pack(anchor="w")

        centre = tk.Frame(body, bg=colour)
        centre.pack(fill=tk.BOTH, expand=True)

        name = tk.Label(
            centre,
            text=truncate(label, 18),
            bg=colour,
            fg=T.TEXT,
            font=T.font(T.SIZE_RADIO_NAME, "bold"),
            justify="center",
        )
        name.pack(expand=True)
        # A long name wraps onto a second line instead of running off both
        # sides of a narrow tile (1024x600 and smaller).
        centre.bind(
            "<Configure>", lambda event, n=name: n.config(wraplength=max(40, event.width - 4))
        )

        marker = tk.Label(
            body, text="", bg=colour, fg=T.TEXT, font=T.font(T.SIZE_SMALL, "bold"), anchor="w"
        )
        marker.pack(anchor="w")

        widgets = (tile, body, centre, marker, name, number)
        self.tiles[url] = {"widgets": widgets, "marker": marker, "name": name, "colour": colour}

        for widget in widgets:
            widget.bind("<Button-1>", lambda e, u=url: self.toggle(u))
            widget.bind("<Enter>", lambda e, u=url: self._hover(u, True))
            widget.bind("<Leave>", lambda e, u=url: self._hover(u, False))

    def _hover(self, url, entering):
        tile = self.tiles.get(url)
        if not tile or url == self.current_url:
            return
        colour = T.BG_HOVER if entering else tile["colour"]
        try:
            for widget in tile["widgets"]:
                widget.config(bg=colour)
        except Exception:
            pass

    def _paint(self):
        """Show which station is playing without rebuilding the tiles."""
        for url, tile in self.tiles.items():
            playing = url == self.current_url
            try:
                tile["marker"].config(
                    text="{}  {}".format(T.icon("play"), _("ON AIR")) if playing else ""
                )
                tile["name"].config(fg=T.TEXT)
                for widget in tile["widgets"]:
                    widget.config(bg=tile["colour"])
            except Exception:
                pass

        label = self.station_label(self.current_url)
        status = getattr(self.engine, "status", "") if label else ""
        if label:
            self.state_icon.config(fg=T.WARNING if status else T.ACCENT)
            self.now_label.config(text=safe_text(label), fg=T.TEXT)
            self.hint_label.config(
                text=status
                or getattr(self.engine, "stream_title", "")
                or _("On air - click it again to stop"),
                fg=T.WARNING if status else T.TEXT_DIM,
            )
            self.btn_stop.config(fg=T.TEXT, bg=T.BG_RAISED)
        else:
            self.state_icon.config(fg=T.TEXT_DIM)
            self.now_label.config(text=_("Nothing playing"), fg=T.TEXT_DIM)
            self.hint_label.config(
                text=self._notice or _("Pick a station below"),
                fg=T.WARNING if self._notice else T.TEXT_DIM,
            )
            self.btn_stop.config(fg=T.TEXT_DIM, bg=T.BG_SURFACE)

    def station_label(self, url):
        for label, station_url in self.stations:
            if station_url == url:
                return label
        return None

    # -- playback ----------------------------------------------------------

    def toggle(self, url):
        """Click a station to start it; click the playing one to stop.

        Switching stations needs no explicit stop: the engine drops the
        previous source when it is handed a new one, which is the same
        path that keeps music and radio from overlapping.
        """
        if url == self.current_url:
            self.stop()
            return False
        return self.play(url)

    def play(self, url):
        label = self.station_label(url) or safe_text(url)
        self._notice = None
        if not self.engine.play_radio(url, label):
            log.error("Could not start %s", label)
            self._notice = _("Could not start {station}").format(station=label)
            self._paint()
            return False

        # The engine listener has already repainted; this only covers an
        # engine that did not report back.
        self.current_url = url
        self._paint()
        self._save_last(url)

        if self.on_state_change:
            self.on_state_change(True, label)
        return True

    def stop(self):
        if not self.current_url:
            return
        self._stopping = True
        try:
            if self.engine.source == self.engine.SOURCE_RADIO:
                self.engine.stop()
        finally:
            self._stopping = False
        self.current_url = None
        self._notice = None
        self._paint()
        if self.on_state_change:
            self.on_state_change(False, None)

    def play_default(self):
        """Start whatever the hotkey should start."""
        target = self._last_url() or getattr(config, "RADIO_URL", None)
        if not target and self.stations:
            target = self.stations[0][1]
        if not target:
            return False
        return self.play(target)

    def step(self, direction):
        """Play the next (1) or previous (-1) station in the list."""
        if not self.stations:
            return False
        urls = [url for _label, url in self.stations]
        try:
            index = urls.index(self.current_url)
        except ValueError:
            index = -1 if direction > 0 else 0
        return self.play(urls[(index + direction) % len(urls)])

    def notice_stopped(self):
        """Something else took the engine; forget what we were playing."""
        if self.current_url is None:
            return
        self.current_url = None
        self._paint()

    def refresh(self):
        """Reload the list, in case config changed since the app started."""
        stations = load_stations()
        if stations != self.stations:
            self.stations = stations
            self._render()
        else:
            self._paint()

    # -- remembering -------------------------------------------------------

    def _last_url(self):
        return last_station_url(self.stations)

    def _save_last(self, url):
        if getattr(config, "RADIO_REMEMBER_LAST", True):
            state.save(STATE_FILE, {"last_url": to_text(url)})
