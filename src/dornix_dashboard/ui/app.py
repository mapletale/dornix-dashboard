"""Application shell.

Layout:

    +----------------------------------------------+
    | status bar: clock, date, air, weather, chips |
    +------+---------------------------------------+
    | nav  | active view                           |
    | rail |                                       |
    |      |                                       |
    | ---- |                                       |
    | radio|                                       |
    | announce                                     |
    | vol  |                                       |
    +------+---------------------------------------+

Dashboard only assembles objects and routes between screens; the work all
happens in core and in the individual views. Screens are created on first
use so startup stays quick.

Threads: nothing but the Tk thread touches a widget. libvlc events, timers
and workers hand their results over through core.mainthread.
"""

import logging
import os
import sys
import tkinter as tk

from dornix_dashboard import config
from dornix_dashboard.core import autostart, keepawake, mainthread, mixer
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.alarms import AlarmService
from dornix_dashboard.core.announces import AnnouncePlayer
from dornix_dashboard.core.audio_engine import AudioEngine
from dornix_dashboard.core.events import EventBus
from dornix_dashboard.core.global_hotkey import GlobalHotkeyManager, flag_path
from dornix_dashboard.core.i18n import N_, _
from dornix_dashboard.core.music import MusicManager
from dornix_dashboard.core.recipes import RecipeManager
from dornix_dashboard.core.sfx import SoundEffects
from dornix_dashboard.core.shopping import ShoppingList
from dornix_dashboard.core.sleep_timer import SleepTimer
from dornix_dashboard.core.thumbnails import ThumbnailCache
from dornix_dashboard.core.timers import TimerService, finished_message
from dornix_dashboard.core.utils import get_logger
from dornix_dashboard.core.video import VideoManager
from dornix_dashboard.core.videoplayer import VideoController
from dornix_dashboard.services.calendar_ics import CalendarWorker
from dornix_dashboard.services.media_servers.base import configured_servers
from dornix_dashboard.services.news import NewsWorker
from dornix_dashboard.services.weather import WeatherWorker
from dornix_dashboard.ui.components import NavButton, RailButton, VolumeControl
from dornix_dashboard.ui.film_stage import FilmStage
from dornix_dashboard.ui.widgets.status_bar import StatusBar

log = get_logger("App")


def parse_size(text):
    """ "1366x768" -> (1366, 768); anything else -> None."""
    try:
        width, height = str(text).lower().replace(" ", "").split("x")
        width, height = int(width), int(height)
        if width >= 320 and height >= 240:
            return width, height
    except (ValueError, AttributeError):
        pass
    return None


def tk_key_sequence(binding):
    """xbindkeys spelling ("Control+q") to a Tk event ("<Control-q>")."""
    names = {
        "control": "Control",
        "ctrl": "Control",
        "shift": "Shift",
        "alt": "Alt",
        "mod1": "Alt",
        "super": "Mod4",
        "mod4": "Mod4",
    }
    parts = [part.strip() for part in binding.split("+") if part.strip()]
    if not parts:
        return None
    modifiers = []
    for part in parts[:-1]:
        name = names.get(part.lower())
        if name is None:
            return None
        modifiers.append(name)
    return "<{}>".format("-".join([*modifiers, "KeyPress", parts[-1]]))


STREAM_TITLE_POLL_MS = 3000

# Screens shown at the foot of the rail in the compact style rather than
# among the main buttons. They still work exactly the same way.
RAIL_FOOT_VIEWS = ("settings", "system")
# Always on the rail, whatever ENABLED_VIEWS says: a list that left it out
# must not lock the user out of the screen that edits the list.
ALWAYS_SHOWN_VIEWS = ("settings",)

VIEW_DEFINITIONS = {
    "home": ("news", N_("NEWS")),
    "video": ("video", N_("VIDEO")),
    "music": ("music", N_("MUSIC")),
    "recipes": ("recipes", N_("RECIPES")),
    "timers": ("timers", N_("TIMERS")),
    "shopping": ("shopping", N_("LIST")),
    "radio": ("radio", N_("RADIO")),
    "servers": ("server", N_("SERVERS")),
    "system": ("system", N_("SYSTEM")),
    "settings": ("settings", N_("SETTINGS")),
}


def restart_command(arguments=None):
    """(command, environment) that start this copy of the program again.

    Whatever started it: the installed command, run.py or the package by
    name, from any current folder.
    """
    arguments = sys.argv[1:] if arguments is None else arguments
    command = [*autostart.program(), *arguments]
    environment = dict(os.environ)
    # "-m dornix_dashboard" must find the package this copy runs from.
    folders = [os.path.dirname(config.BASE_DIR)]
    if environment.get("PYTHONPATH"):
        folders.append(environment["PYTHONPATH"])
    environment["PYTHONPATH"] = os.pathsep.join(folders)
    return command, environment


def start_again():
    """Replace this process with a fresh copy; returns only on failure."""
    command, environment = restart_command()
    log.info("Restarting: %s", " ".join(command))
    # The new copy asks for the screen to stay on again.
    keepawake.stop()
    logging.shutdown()
    try:
        os.execve(command[0], command, environment)
    except OSError:
        log.exception("Restart failed; start the dashboard again")


class Dashboard(tk.Tk):
    def __init__(self, log_path=None):
        tk.Tk.__init__(self)
        self.title(_("Dashboard"))
        self.configure(bg=config.COLOR_BG_DEEP)
        self.log_path = log_path

        self._apply_tk_scaling()
        width, height = self._open_window()

        # Before anything that may post work from another thread.
        mainthread.start(self)

        # Theme must be initialised before any widget is built: it scales
        # the layout to the window and resolves fonts against what Tk has.
        T.init(width, height)

        self.running = True
        self.stop_requested = False
        self.bus = EventBus()
        self._flash_job = None
        # What the status bar shows for audio, so a video or a flash
        # message ending can put it back.
        self._audio_label = None

        self.sfx = SoundEffects()
        self.engine = AudioEngine()
        self.video_player = VideoController(self)
        if config.FULLSCREEN:
            self.video_player.stage = FilmStage(self)
        self.weather = WeatherWorker()
        self.news = NewsWorker()
        # Jellyfin / Plex, when their addresses are set (no network yet).
        self.media_servers = configured_servers()
        self.calendar = CalendarWorker() if getattr(config, "CALENDAR_URLS", None) else None
        self.mpris = None  # started once the window is up

        self.video_manager = VideoManager()
        # The music folder is listed in the background on first visit, so
        # a slow network share does not delay startup.
        self.music_manager = MusicManager(scan=False)
        self.recipe_manager = RecipeManager()
        self.shopping = ShoppingList()
        self.thumbnails = ThumbnailCache()
        # Poster dimensions are part of the cache key, so a change to them
        # strands every previously built thumbnail on disk.
        self.thumbnails.purge_other_sizes(T.POSTER_W, T.POSTER_H)
        self.timers = TimerService(
            self.sfx,
            self.bus,
            on_finished=lambda timer: mainthread.post(self._on_timer_finished, timer),
        )
        self.announces = AnnouncePlayer(self.engine, on_state_change=self._on_announce_state)
        # After AnnouncePlayer, so its own listener has run by the time
        # this one reads the state.
        self.engine.add_listener(self._on_audio_change)

        self.sleep_timer = SleepTimer(self, self.engine, self.video_player)
        self.alarms = AlarmService(
            self,
            self.engine,
            self.sfx,
            resolve_station=self._alarm_station,
            on_change=self._on_alarm_change,
        )

        self.hotkeys = GlobalHotkeyManager()
        self.hotkeys.start()

        self.views = {}
        self.current_view = None
        self.radio_active = False

        self._build()
        from dornix_dashboard.ui.widgets.ambient import AmbientScreen

        self.ambient = AmbientScreen(
            self,
            weather=self.weather,
            timers=self.timers,
            video_player=self.video_player,
            now_playing=lambda: self.status.now_playing,
            next_alarm=self.alarms.next_alarm if self.alarms.alarms else None,
            alarm_ringing=lambda: self.alarms.ringing,
        )
        from dornix_dashboard.ui.widgets.alarm_banner import AlarmBanner

        self.alarm_banner = AlarmBanner(self, self.alarms)
        self.bind("<Escape>", lambda e: self._stop_video())
        # Closing the window (Alt+F4, a window manager) shuts down cleanly
        # instead of killing libvlc mid-write.
        self.protocol("WM_DELETE_WINDOW", lambda: self.shutdown(run_exit_command=False))

        start = config.START_VIEW
        if start not in self.nav_buttons and self.nav_buttons:
            # A list with nothing usable in it still leaves Settings.
            usable = [key for key in config.ENABLED_VIEWS if key in self.nav_buttons]
            start = (usable + list(ALWAYS_SHOWN_VIEWS))[0]
        self.show_view(start)
        self._bind_local_hotkeys()
        self._poll_hotkey_flags()
        self._poll_stream_title()
        self.mpris = self._start_mpris()

    def _start_mpris(self):
        """Linux desktop media controls (optional: needs jeepney)."""
        if not getattr(config, "MPRIS_ENABLED", True):
            return None
        from dornix_dashboard.core.mpris import MprisService

        actions = self._hotkey_actions()

        def play():
            if self.engine.is_paused():
                self.engine.toggle_pause()

        def pause():
            if self.engine.is_active() and not self.engine.is_paused():
                self.engine.toggle_pause()

        commands = {
            "PlayPause": actions["pause"],
            "Play": play,
            "Pause": pause,
            "Stop": actions["stop"],
            "Next": actions["next"],
            "Previous": actions["prev"],
        }
        return MprisService(self._mpris_state, commands).start()

    def _mpris_state(self):
        engine = self.engine
        if not engine.is_active():
            return ("Stopped", "", "")
        status = "Paused" if engine.is_paused() else "Playing"
        title = engine.current_title or ""
        if engine.source == engine.SOURCE_RADIO:
            return (status, getattr(engine, "stream_title", "") or title, title)
        return (status, title, "")

    def report_callback_exception(self, *error):
        """Tk prints errors in event handlers to the terminal, which a
        kiosk does not have; put them in the log file."""
        log.error("Error in an event handler", exc_info=error)

    def _apply_tk_scaling(self):
        scaling = getattr(config, "TK_SCALING", "system")
        if scaling in (None, "system"):
            return
        try:
            self.tk.call("tk", "scaling", float(scaling))
        except Exception:
            log.warning("Ignoring TK_SCALING=%r", scaling)

    def _open_window(self):
        """Show the window and return the size to lay out for.

        The size of the *window* matters, not of the screen: on a desktop
        with two monitors Tk reports both together as one wide screen.
        """
        forced = parse_size(getattr(config, "SCREEN_SIZE", "auto"))
        window = parse_size(getattr(config, "WINDOW_SIZE", None)) or (1280, 720)

        if config.FULLSCREEN:
            self.attributes("-fullscreen", True)
        else:
            self.geometry("%dx%d" % (forced or window))
        if forced:
            return forced

        try:
            self.update_idletasks()
            self.update()
            width, height = self.winfo_width(), self.winfo_height()
        except Exception:
            width = height = 0
        if width >= 320 and height >= 240:
            return width, height
        if config.FULLSCREEN:
            return self.winfo_screenwidth(), self.winfo_screenheight()
        return window

    def _bind_local_hotkeys(self):
        """The hotkeys also work as plain Tk bindings while the dashboard
        has the focus, so they need no xbindkeys and work on any system."""
        if not getattr(config, "HOTKEYS_ENABLED", True):
            return
        for key, action, _desc in getattr(config, "HOTKEYS", []):
            handler = self._hotkey_actions().get(action)
            sequence = tk_key_sequence(key)
            if not handler or not sequence:
                continue
            try:
                self.bind_all(sequence, lambda event, h=handler: (h(), "break")[1])
            except Exception:
                log.warning("Cannot bind %s in Tk; global binding only", key)

    def _build(self):
        self.status = StatusBar(
            self,
            self.weather,
            self.timers,
            on_timer_click=self._on_timer_chip,
            sleep_timer=self.sleep_timer,
        )
        self.status.pack(side=tk.TOP, fill=tk.X)

        body = tk.Frame(self, bg=T.BG_DEEP)
        body.pack(fill=tk.BOTH, expand=True)

        self.rail = None
        # The largest style of rail that fits the height: a portrait or
        # very small screen, or a long list of screens, gets the compact
        # one rather than buttons cut off at the bottom.
        for style in NavButton.STYLES:
            if self.rail is not None:
                self.rail.destroy()
            self.rail = self._build_rail(body, style)
            if self._rail_fits():
                break
        log.info("Menu style: %s", style)

        self.content = tk.Frame(body, bg=T.BG_DEEP)
        self.content.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

    def _rail_fits(self):
        """Every button fits the rail's width, and all of them its height."""
        try:
            self.rail.update_idletasks()
            children = self.rail.winfo_children()
            needed = sum(child.winfo_reqheight() for child in children)
            widest = max(
                [child.winfo_reqwidth() for child in children if isinstance(child, NavButton)]
                or [0]
            )
        except Exception:
            return True
        return needed <= T.CONTENT_H and widest <= T.NAV_RAIL_W

    def _build_rail(self, parent, style):
        rail = tk.Frame(parent, bg=T.BG_DEEP, width=T.NAV_RAIL_W)
        rail.pack(side=tk.LEFT, fill=tk.Y)
        rail.pack_propagate(False)

        # Radio sits with the screens as a full-size button, because it is
        # used daily. System is the opposite - opened rarely, and only to
        # check something - so it goes at the foot of the rail in the
        # compact style.
        self.nav_buttons = {}
        for key in config.ENABLED_VIEWS:
            if key not in VIEW_DEFINITIONS or key in RAIL_FOOT_VIEWS:
                continue
            if key == "servers" and not self.media_servers:
                continue  # listed by default, shown once a server is set up
            icon_name, caption = VIEW_DEFINITIONS[key]
            button = NavButton(
                rail,
                T.icon(icon_name),
                _(caption),
                command=lambda k=key: self.show_view(k),
                style=style,
            )
            button.pack(fill=tk.X)
            self.nav_buttons[key] = button

        tk.Frame(rail, bg=T.BG_DEEP).pack(fill=tk.BOTH, expand=True)
        tk.Frame(rail, bg=T.BORDER, height=1).pack(fill=tk.X, padx=T.SP_S)

        self.btn_announce = RailButton(
            rail, T.icon("announce"), _("NOTICE"), command=self.toggle_announces
        )
        self.btn_announce.pack(fill=tk.X)

        self.volume = None
        show_volume = getattr(config, "VOLUME_CONTROL", "auto")
        if show_volume == "auto":
            show_volume = bool(mixer.installed_backends())
        if show_volume:
            self.volume = VolumeControl(rail)
            self.volume.pack(fill=tk.X)

        tk.Frame(rail, bg=T.BORDER, height=1).pack(fill=tk.X, padx=T.SP_S, pady=(T.SP_XS, 0))

        foot = list(ALWAYS_SHOWN_VIEWS) + [
            key
            for key in config.ENABLED_VIEWS
            if key in RAIL_FOOT_VIEWS and key not in ALWAYS_SHOWN_VIEWS
        ]
        for key in foot:
            if key not in VIEW_DEFINITIONS:
                continue
            icon_name, caption = VIEW_DEFINITIONS[key]
            button = RailButton(
                rail, T.icon(icon_name), _(caption), command=lambda k=key: self.show_view(k)
            )
            button.pack(fill=tk.X)
            self.nav_buttons[key] = button
        return rail

    # -- screens -----------------------------------------------------------

    def show_view(self, key):
        if self.current_view == key:
            return
        if self.current_view and self.current_view in self.views:
            self.views[self.current_view].pack_forget()

        view = self.views.get(key)
        if view is None:
            view = self._create_view(key)
            if view is None:
                return
            self.views[key] = view

        view.pack(fill=tk.BOTH, expand=True)
        self.current_view = key

        for nav_key, button in self.nav_buttons.items():
            button.set_active(nav_key == key)

        if hasattr(view, "refresh"):
            try:
                view.refresh()
            except Exception:
                log.exception("Refresh failed for %s", key)

    def _create_view(self, key):
        log.info("Creating view: %s", key)
        try:
            if key == "home":
                from dornix_dashboard.ui.views.home_view import HomeView

                agenda = None
                if self.calendar is not None and self.calendar.enabled:
                    from dornix_dashboard.ui.widgets.agenda import Agenda

                    def agenda(parent):
                        return Agenda(parent, self.calendar)

                return HomeView(self.content, self.news, weather=self.weather, agenda=agenda)
            if key == "video":
                from dornix_dashboard.ui.views.video_view import VideoView

                return VideoView(
                    self.content,
                    self.video_manager,
                    self.video_player,
                    self.thumbnails,
                    on_now_playing=self._on_video_playing,
                    on_before_play=self._stop_all_audio,
                )
            if key == "music":
                from dornix_dashboard.ui.views.music_view import MusicView

                return MusicView(
                    self.content, self.music_manager, self.engine, sleep_timer=self.sleep_timer
                )
            if key == "recipes":
                from dornix_dashboard.ui.views.recipes_view import RecipesView

                return RecipesView(
                    self.content,
                    self.recipe_manager,
                    timer_service=self.timers,
                    shopping=self.shopping,
                )
            if key == "shopping":
                from dornix_dashboard.ui.views.shopping_view import ShoppingView

                return ShoppingView(self.content, self.shopping)
            if key == "timers":
                from dornix_dashboard.ui.views.timers_view import TimersView

                return TimersView(self.content, self.timers)
            if key == "radio":
                from dornix_dashboard.ui.views.radio_view import RadioView

                return RadioView(
                    self.content,
                    self.engine,
                    on_state_change=self._on_radio_state,
                    sleep_timer=self.sleep_timer,
                )
            if key == "system":
                from dornix_dashboard.ui.views.system_view import SystemView

                return SystemView(
                    self.content,
                    self.video_manager,
                    self.engine,
                    on_exit=self.shutdown if getattr(config, "EXIT_COMMAND", None) else None,
                    on_quit=lambda: self.shutdown(run_exit_command=False),
                    log_path=self.log_path,
                )
            if key == "servers":
                from dornix_dashboard.ui.views.servers_view import ServersView

                return ServersView(
                    self.content,
                    self.media_servers,
                    self.video_player,
                    on_before_play=self._stop_all_audio,
                    on_now_playing=self._on_video_playing,
                )
            if key == "settings":
                from dornix_dashboard.ui.views.settings_view import SettingsView

                return SettingsView(self.content, on_restart=self.restart)
        except Exception:
            log.exception("Could not create view %s", key)
            fallback = tk.Frame(self.content, bg=T.BG_DEEP)
            tk.Label(
                fallback,
                text=_("This screen failed to open.\nSee the log for details."),
                bg=T.BG_DEEP,
                fg=T.DANGER,
                font=T.font(T.SIZE_H2),
                justify="center",
            ).pack(expand=True)
            return fallback
        return None

    # -- audio state -------------------------------------------------------

    def _on_audio_change(self, source, owner, title):
        """Follow whatever the engine is actually playing.

        One engine serves radio, music and announcements, so starting one
        stops another inside the engine. This one listener keeps the
        status bar honest for all of them; the screens follow the engine
        with listeners of their own.
        """
        self.radio_active = source == self.engine.SOURCE_RADIO
        if source is None:
            label = None
        elif owner == "announce":
            label = None  # the announcement handler shows its own chip
        elif source == self.engine.SOURCE_RADIO:
            label = title or config.RADIO_LABEL
            if getattr(self.engine, "status", ""):
                label = f"{label} - {self.engine.status}"
            elif getattr(self.engine, "stream_title", ""):
                label = f"{label}: {self.engine.stream_title}"
        else:
            label = title
        if self.mpris is not None:
            self.mpris.update()
        if owner == "announce":
            return
        if label and self.engine.is_paused():
            label = _("{title} (paused)").format(title=label)
        self._audio_label = label
        if not self.video_player.is_active():
            self.status.set_now_playing(label)

    def _on_radio_state(self, playing, label):
        """The radio screen tells the shell what it is doing."""
        self.radio_active = playing

    def _on_video_playing(self, label):
        """The video screen reports its title, or None when it ends."""
        self.status.set_now_playing(label if label else self._audio_label)

    def toggle_announces(self):
        if self.announces.is_active():
            self.announces.stop()
            return

        if not self.announces.count():
            self.btn_announce.set_text(T.icon("announce"), _("EMPTY"))
            self.after(1500, lambda: self.btn_announce.set_text(T.icon("announce"), _("NOTICE")))
            return

        self._stop_all_audio()
        self._stop_video()
        self.announces.start()

    def _on_announce_state(self, playing, name, index, total):
        # Usually already on the Tk thread; posting keeps it safe if not.
        mainthread.call(self._apply_announce_state, playing, name, index, total)

    def _apply_announce_state(self, playing, name, index, total):
        self.btn_announce.set_active(playing)
        if playing:
            self.btn_announce.set_text(T.icon("announce"), "%d/%d" % (index, total))
            self.status.set_now_playing(name)
        else:
            self.btn_announce.set_text(T.icon("announce"), _("NOTICE"))
            self.status.set_now_playing(self._audio_label)

    def _stop_all_audio(self):
        """One engine for music, radio and announcements, so two sources can
        never be playing at once. The screens update from the engine's
        notification."""
        if self.announces.is_active():
            self.announces.stop()
        self.engine.stop()
        self.radio_active = False

    def _stop_video(self):
        try:
            self.video_player.stop_by_user()
        except Exception:
            log.exception("Could not stop video")

    # -- alarms ------------------------------------------------------------

    def _alarm_station(self, wanted):
        """(label, url) for an alarm: a station by name or address, else
        the one played last, else the first."""
        from dornix_dashboard.ui.views.radio_view import last_station_url, load_stations

        stations = load_stations()
        wanted = (wanted or "").strip()
        if "://" in wanted:
            return wanted, wanted
        for label, url in stations:
            if wanted and label.casefold() == wanted.casefold():
                return label, url
        last = last_station_url(stations)
        for label, url in stations:
            if url == last:
                return label, url
        return stations[0] if stations else None

    def _on_alarm_change(self):
        self.ambient.poke()
        if self.alarms.ringing and self.video_player.is_active():
            # The film covers the card with its Stop button, and both would
            # sound at once. The place in the film is saved.
            self._stop_video()
        self.alarm_banner.sync()

    # -- timers ------------------------------------------------------------

    def _on_timer_finished(self, timer):
        self.ambient.poke()
        if timer:
            self._flash_status("%s %s" % (T.icon("clock"), finished_message(timer)), 6000)

    def _on_timer_chip(self, timer):
        """A tap on a timer chip: silence a ringing one, show the timers."""
        if timer.get("finished"):
            self.timers.cancel(timer["id"])
        if not self.video_player.is_active():
            self.show_view("timers")

    # -- hotkeys -----------------------------------------------------------

    def _poll_hotkey_flags(self):
        """Flag files are how global shortcuts reach us; see core.global_hotkey.

        The same keys drive whatever is playing: the video when one is
        open, otherwise music or radio. They used to do nothing at all
        unless a video was on screen.
        """
        if not self.running:
            return
        if self.stop_requested:
            # SIGTERM or Ctrl+C: see cli.handle_signals().
            log.info("Asked to stop by the system")
            self.shutdown(run_exit_command=False)
            return

        try:
            for action, handler in self._hotkey_actions().items():
                path = flag_path(action)
                if not os.path.exists(path):
                    continue
                try:
                    os.remove(path)
                except Exception:
                    pass
                log.info("Hotkey action: %s", action)
                try:
                    handler()
                except Exception:
                    log.exception("Hotkey %s failed", action)
        except Exception:
            log.exception("Hotkey polling failed")

        self.after(T.TICK_HOTKEY_MS, self._poll_hotkey_flags)

    def _poll_stream_title(self):
        """The song on the radio changes on its own; look every few seconds."""
        if not self.running:
            return
        try:
            self.engine.poll_stream_title()
            if self.mpris is not None:
                self.mpris.update()
        except Exception:
            log.exception("Stream title polling failed")
        self.after(STREAM_TITLE_POLL_MS, self._poll_stream_title)

    def _hotkey_actions(self):
        return {
            "stop": self._hotkey_stop,
            "pause": self._hotkey_pause,
            "seek_fwd": lambda: self._hotkey_seek(config.SEEK_STEP_FORWARD_SEC),
            "seek_back": lambda: self._hotkey_seek(-config.SEEK_STEP_BACKWARD_SEC),
            "vol_up": lambda: self._hotkey_volume(config.VOLUME_STEP),
            "vol_down": lambda: self._hotkey_volume(-config.VOLUME_STEP),
            "audio_track": self._cycle_audio_track,
            "subtitles": self._cycle_subtitles,
            "sleep": self.sleep_timer.cycle,
            "next": lambda: self._hotkey_step(1),
            "prev": lambda: self._hotkey_step(-1),
        }

    def _hotkey_stop(self):
        if self.alarms.ringing:
            # Stopping only its radio would make the alarm beep instead.
            self.alarms.stop()
        elif self.video_player.is_active():
            self._stop_video()
        elif self.announces.is_active():
            self.announces.stop()
        elif self.engine.is_active():
            self.engine.stop()

    def _hotkey_pause(self):
        if self.video_player.is_active():
            self.video_player.toggle_pause()
        elif self.engine.is_active():
            self.engine.toggle_pause()

    def _hotkey_seek(self, delta):
        if self.video_player.is_active():
            self.video_player.seek_relative(delta)
        elif self.engine.is_active():
            self.engine.seek_relative(delta)

    def _hotkey_step(self, direction):
        """Next / previous: the track, the station, or a jump in the film."""
        if self.video_player.is_active():
            step = config.SEEK_STEP_FORWARD_SEC if direction > 0 else config.SEEK_STEP_BACKWARD_SEC
            self.video_player.seek_relative(direction * step)
            return
        if self.engine.source == self.engine.SOURCE_RADIO and "radio" in self.views:
            self.views["radio"].step(direction)
        elif self.engine.source == self.engine.SOURCE_MUSIC and "music" in self.views:
            view = self.views["music"]
            if direction > 0:
                view.next_track()
            else:
                view.previous_track()

    def _hotkey_volume(self, delta):
        if self.video_player.is_active():
            self.video_player.volume_relative(delta)
        elif self.volume is not None:
            self.volume.change(delta)

    def _cycle_audio_track(self):
        label = self.video_player.cycle_audio_track()
        if label:
            self._flash_status(_("Audio: {track}").format(track=label))

    def _cycle_subtitles(self):
        label = self.video_player.cycle_subtitles()
        if label:
            self._flash_status(_("Subtitles: {track}").format(track=label))

    def _flash_status(self, text, duration_ms=2500):
        """Briefly show a message where the now-playing chip lives.

        VLC owns the video window, so there is nowhere to draw over the
        picture; the status bar is the only surface we control.
        """
        if self._flash_job is not None:
            try:
                self.after_cancel(self._flash_job)
            except Exception:
                pass
        self.status.set_now_playing(text)
        self._flash_job = self.after(duration_ms, self._end_flash)

    def _end_flash(self):
        self._flash_job = None
        self.status.set_now_playing(self._resume_now_playing())

    def _resume_now_playing(self):
        if self.announces.is_active():
            return self.engine.current_title
        if self.engine.is_active():
            return self._audio_label or self.engine.current_title
        return None

    # -- shutdown ----------------------------------------------------------

    def restart(self):
        """Close cleanly and start again, e.g. to apply new settings."""
        self.shutdown(run_exit_command=False, restart=True)

    def shutdown(self, _event=None, run_exit_command=True, restart=False):
        """Stop everything, then close. Each step is guarded on its own so
        one failure cannot leave the rest running."""
        if not self.running:
            return
        log.info("Shutting down")
        self.running = False

        steps = (
            ("sleep timer", self.sleep_timer.cancel),
            ("video", self._stop_video),
            ("timers", self.timers.shutdown),
            ("announcements", self.announces.stop),
            ("audio", self.engine.shutdown),
            ("player", self.video_player.stop),
            ("sound effects", self.sfx.shutdown),
            ("hotkeys", self.hotkeys.stop),
            ("calendar", self.calendar.shutdown if self.calendar else (lambda: None)),
            ("media keys", self.mpris.stop if self.mpris else (lambda: None)),
        )
        for name, step in steps:
            try:
                step()
            except Exception:
                log.exception("Error stopping %s", name)

        try:
            self.destroy()
        except Exception:
            pass

        command = getattr(config, "EXIT_COMMAND", None)
        if run_exit_command and command:
            log.info("Running exit command")
            os.system(command)
        if restart:
            start_again()
        sys.exit(0)
