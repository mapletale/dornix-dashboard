"""MPRIS: radio and music on the Linux desktop's media controls.

Publishes the dashboard on the session D-Bus as
org.mpris.MediaPlayer2.dornix_dashboard, so the keyboard's media keys
(through the desktop), panel and lock-screen players and `playerctl` can
see what is playing and pause, stop or skip it.

Needs the pure-Python jeepney package and a session bus; anywhere else
(Windows, macOS, a bare X session without D-Bus) start() returns None and
nothing else changes. One worker thread owns the connection: it answers
method calls and sends the PropertiesChanged signals queued by update().
Commands are handed to the Tk thread through core.mainthread.
"""

from __future__ import annotations

import queue
import sys
import threading

from dornix_dashboard.core import mainthread
from dornix_dashboard.core.utils import get_logger

log = get_logger("MPRIS")

try:
    from jeepney import (
        DBusAddress,
        HeaderFields,
        MessageType,
        new_error,
        new_method_return,
        new_signal,
    )
    from jeepney.bus_messages import message_bus
    from jeepney.io.blocking import open_dbus_connection
except ImportError:  # optional
    open_dbus_connection = None

BUS_NAME = "org.mpris.MediaPlayer2.dornix_dashboard"
OBJECT_PATH = "/org/mpris/MediaPlayer2"
ROOT_IFACE = "org.mpris.MediaPlayer2"
PLAYER_IFACE = "org.mpris.MediaPlayer2.Player"
PROPS_IFACE = "org.freedesktop.DBus.Properties"
INTROSPECT_IFACE = "org.freedesktop.DBus.Introspectable"

INTROSPECTION = """<!DOCTYPE node PUBLIC "-//freedesktop//DTD D-BUS Object Introspection 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/introspect.dtd">
<node>
  <interface name="org.freedesktop.DBus.Introspectable">
    <method name="Introspect"><arg direction="out" type="s"/></method>
  </interface>
  <interface name="org.freedesktop.DBus.Properties">
    <method name="Get"><arg direction="in" type="s"/><arg direction="in" type="s"/>
      <arg direction="out" type="v"/></method>
    <method name="GetAll"><arg direction="in" type="s"/><arg direction="out" type="a{sv}"/></method>
    <method name="Set"><arg direction="in" type="s"/><arg direction="in" type="s"/>
      <arg direction="in" type="v"/></method>
    <signal name="PropertiesChanged"><arg type="s"/><arg type="a{sv}"/><arg type="as"/></signal>
  </interface>
  <interface name="org.mpris.MediaPlayer2">
    <method name="Raise"/><method name="Quit"/>
    <property name="CanQuit" type="b" access="read"/>
    <property name="CanRaise" type="b" access="read"/>
    <property name="HasTrackList" type="b" access="read"/>
    <property name="Identity" type="s" access="read"/>
    <property name="SupportedUriSchemes" type="as" access="read"/>
    <property name="SupportedMimeTypes" type="as" access="read"/>
  </interface>
  <interface name="org.mpris.MediaPlayer2.Player">
    <method name="Next"/><method name="Previous"/><method name="Pause"/>
    <method name="PlayPause"/><method name="Stop"/><method name="Play"/>
    <property name="PlaybackStatus" type="s" access="read"/>
    <property name="Metadata" type="a{sv}" access="read"/>
    <property name="CanGoNext" type="b" access="read"/>
    <property name="CanGoPrevious" type="b" access="read"/>
    <property name="CanPlay" type="b" access="read"/>
    <property name="CanPause" type="b" access="read"/>
    <property name="CanSeek" type="b" access="read"/>
    <property name="CanControl" type="b" access="read"/>
  </interface>
</node>
"""


def metadata(title, artist=None, track_id="/org/mpris/MediaPlayer2/track/current"):
    """The Metadata dict in D-Bus variant form."""
    data = {"mpris:trackid": ("o", track_id)}
    if title:
        data["xesam:title"] = ("s", title)
    if artist:
        data["xesam:artist"] = ("as", [artist])
    return data


class MprisService:
    """state_fn() -> (status, title, artist); status Playing/Paused/Stopped.

    commands: {"PlayPause": fn, "Play": fn, "Pause": fn, "Stop": fn,
    "Next": fn, "Previous": fn}, each run on the Tk thread.
    """

    def __init__(self, state_fn, commands, identity="Dornix Dashboard"):
        self.state_fn = state_fn
        self.commands = commands
        self.identity = identity
        self._state = ("Stopped", "", "")
        self._outbox = queue.Queue()
        self._stop = threading.Event()
        self._conn = None

    # -- properties ----------------------------------------------------------

    def _root_props(self):
        return {
            "CanQuit": ("b", False),
            "CanRaise": ("b", False),
            "HasTrackList": ("b", False),
            "Identity": ("s", self.identity),
            "SupportedUriSchemes": ("as", []),
            "SupportedMimeTypes": ("as", []),
        }

    def _player_props(self):
        status, title, artist = self._state
        active = status != "Stopped"
        return {
            "PlaybackStatus": ("s", status),
            "Metadata": ("a{sv}", metadata(title, artist)),
            "CanGoNext": ("b", active),
            "CanGoPrevious": ("b", active),
            "CanPlay": ("b", active),
            "CanPause": ("b", active),
            "CanSeek": ("b", False),
            "CanControl": ("b", True),
        }

    def _props(self, interface):
        if interface == ROOT_IFACE:
            return self._root_props()
        if interface == PLAYER_IFACE:
            return self._player_props()
        return None

    def update(self):
        """Read the state (Tk thread) and signal what changed."""
        state = tuple(self.state_fn())
        if state != self._state:
            self._state = state
            self._outbox.put(self._player_props())

    # -- the connection --------------------------------------------------------

    def start(self):
        if open_dbus_connection is None or not sys.platform.startswith("linux"):
            return None
        try:
            self._conn = open_dbus_connection(bus="SESSION")
            reply = self._conn.send_and_get_reply(message_bus.RequestName(BUS_NAME, 4))
            if reply.body[0] not in (1, 4):  # primary owner / already owner
                log.info("MPRIS name %s is taken; not published", BUS_NAME)
                self._conn.close()
                return None
        except Exception as exc:
            log.info("MPRIS not available: %s", exc)
            self._conn = None
            return None
        thread = threading.Thread(target=self._loop, name="MPRIS")
        thread.daemon = True
        thread.start()
        log.info("MPRIS published as %s", BUS_NAME)
        return self

    def stop(self):
        self._stop.set()

    def _loop(self):
        conn = self._conn
        try:
            while not self._stop.is_set():
                self._flush()
                try:
                    message = conn.receive(timeout=0.5)
                except TimeoutError:
                    continue
                if message.header.message_type == MessageType.method_call:
                    self._answer(message)
        except Exception:
            log.exception("MPRIS connection failed")
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _flush(self):
        while True:
            try:
                changed = self._outbox.get_nowait()
            except queue.Empty:
                return
            path = DBusAddress(OBJECT_PATH, interface=PROPS_IFACE)
            signal = new_signal(path, "PropertiesChanged", "sa{sv}as", (PLAYER_IFACE, changed, []))
            self._conn.send(signal)

    def _answer(self, message):
        fields = message.header.fields
        interface = fields.get(HeaderFields.interface)
        member = fields.get(HeaderFields.member)
        try:
            reply = self._dispatch(message, interface, member)
        except Exception as exc:
            log.info("MPRIS call %s.%s failed: %s", interface, member, exc)
            reply = new_error(message, "org.freedesktop.DBus.Error.Failed", "s", (str(exc),))
        self._conn.send(reply)

    def _dispatch(self, message, interface, member):
        if member == "Introspect":
            return new_method_return(message, "s", (INTROSPECTION,))
        if interface == PROPS_IFACE:
            if member == "GetAll":
                props = self._props(message.body[0])
                return new_method_return(message, "a{sv}", (props or {},))
            if member == "Get":
                props = self._props(message.body[0]) or {}
                if message.body[1] not in props:
                    return new_error(
                        message,
                        "org.freedesktop.DBus.Error.UnknownProperty",
                        "s",
                        (message.body[1],),
                    )
                return new_method_return(message, "v", (props[message.body[1]],))
            if member == "Set":
                return new_error(
                    message, "org.freedesktop.DBus.Error.PropertyReadOnly", "s", ("read only",)
                )
        if interface in (PLAYER_IFACE, ROOT_IFACE, None) and member in self.commands:
            mainthread.post(self.commands[member])
            return new_method_return(message)
        if interface == ROOT_IFACE and member in ("Raise", "Quit"):
            return new_method_return(message)
        return new_error(message, "org.freedesktop.DBus.Error.UnknownMethod", "s", (str(member),))
