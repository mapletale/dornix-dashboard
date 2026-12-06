"""MPRIS on a private session bus (skipped where there is no dbus-daemon)."""

import shutil
import subprocess
import sys
import time

import pytest

from dornix_dashboard.core import mpris
from helpers import wait_for

pytestmark = pytest.mark.skipif(
    mpris.open_dbus_connection is None
    or not sys.platform.startswith("linux")
    or not shutil.which("dbus-daemon"),
    reason="needs jeepney and dbus-daemon",
)


@pytest.fixture
def bus(monkeypatch, tmp_path):
    daemon = subprocess.Popen(
        ["dbus-daemon", "--session", "--nofork", "--print-address=1"],
        stdout=subprocess.PIPE,
        text=True,
    )
    address = daemon.stdout.readline().strip()
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
    yield address
    daemon.terminate()
    daemon.wait(5)


def call(conn, interface, member, signature=None, body=()):
    from jeepney import DBusAddress, new_method_call

    address = DBusAddress(mpris.OBJECT_PATH, bus_name=mpris.BUS_NAME, interface=interface)
    return conn.send_and_get_reply(new_method_call(address, member, signature, body), timeout=5)


def test_publishes_state_and_takes_commands(bus):
    from jeepney.io.blocking import open_dbus_connection

    state = ["Playing", "Radio One", "Some Artist"]
    pressed = []
    service = mpris.MprisService(
        lambda: tuple(state), {"PlayPause": lambda: pressed.append("PlayPause")}
    )
    assert service.start() is service
    service.update()
    client = open_dbus_connection(bus="SESSION")
    try:
        status = call(
            client, mpris.PROPS_IFACE, "Get", "ss", (mpris.PLAYER_IFACE, "PlaybackStatus")
        )
        assert status.body[0] == ("s", "Playing")
        props = call(client, mpris.PROPS_IFACE, "GetAll", "s", (mpris.PLAYER_IFACE,)).body[0]
        assert props["Metadata"][1]["xesam:title"] == ("s", "Radio One")
        identity = call(client, mpris.PROPS_IFACE, "Get", "ss", (mpris.ROOT_IFACE, "Identity"))
        assert identity.body[0] == ("s", "Dornix Dashboard")
        assert "PlaybackStatus" in call(client, mpris.INTROSPECT_IFACE, "Introspect").body[0]

        call(client, mpris.PLAYER_IFACE, "PlayPause")
        assert wait_for(lambda: pressed == ["PlayPause"])
        unknown = call(client, mpris.PLAYER_IFACE, "Seek", "x", (5,))
        assert unknown.header.message_type.name == "error"
    finally:
        client.close()
        service.stop()
        time.sleep(0.6)


def test_a_second_copy_does_not_steal_the_name(bus):
    first = mpris.MprisService(lambda: ("Stopped", "", ""), {}).start()
    try:
        assert mpris.MprisService(lambda: ("Stopped", "", ""), {}).start() is None
    finally:
        first.stop()
        time.sleep(0.6)


def test_without_a_bus(monkeypatch):
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/nonexistent/bus")
    assert mpris.MprisService(lambda: ("Stopped", "", ""), {}).start() is None
