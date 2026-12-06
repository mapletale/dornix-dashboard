"""HTTPS via curl or wget when Python's own fails (Python 2.7.3, no SNI)."""

import os
import shutil
import stat
import sys

import pytest

from dornix_dashboard.services import http_tools, network

# The stand-ins for curl and wget below are POSIX shell scripts. The
# fallback itself is for old Linux systems whose Python lacks SNI.
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="fake tools are sh scripts")


def fake_tool(folder, name, script):
    path = folder / name
    path.write_text("#!/bin/sh\n" + script)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def tools(tmp_path, monkeypatch):
    folder = tmp_path / "bin"
    folder.mkdir()
    # Only the fakes and the few commands they use: never the real curl.
    base = tmp_path / "base"
    base.mkdir()
    for name in ("sed", "cat"):
        os.symlink(shutil.which(name), str(base / name))
    monkeypatch.setenv("PATH", "%s%s%s" % (folder, os.pathsep, base))
    monkeypatch.setattr(http_tools, "_warned_unverified", [])
    monkeypatch.setattr(network, "_use_tools_for_https", [])
    return folder


# A fake curl: reads its config from stdin, writes the url into the -o
# file, prints the status code; FAKE_CODE / FAKE_EXIT steer it.
CURL = r"""
out=""; insecure=0
while [ $# -gt 0 ]; do
  case "$1" in -o) out="$2"; shift;; -k) insecure=1;; esac; shift
done
config=$(cat)
if [ "$FAKE_CERT" = 1 ] && [ $insecure = 0 ]; then exit 60; fi
[ -n "$FAKE_EXIT" ] && exit "$FAKE_EXIT"
echo "$config" | sed -n 's/^url = "\(.*\)"$/\1/p' > "$out"
printf "%s" "${FAKE_CODE:-200}"
"""


def test_curl_reads_the_address_from_stdin(tools):
    fake_tool(tools, "curl", CURL)
    body = http_tools.get("https://example.org/a?appid=secret", {"User-Agent": "x"})
    assert body.strip() == b"https://example.org/a?appid=secret"


def test_an_http_error_is_reported_with_its_code(tools, monkeypatch):
    fake_tool(tools, "curl", CURL)
    monkeypatch.setenv("FAKE_CODE", "401")
    with pytest.raises(http_tools.ToolError) as caught:
        http_tools.get("https://example.org/")
    assert caught.value.status == 401


def test_an_old_certificate_list_retries_without_the_check(tools, monkeypatch):
    fake_tool(tools, "curl", CURL)
    monkeypatch.setenv("FAKE_CERT", "1")
    assert http_tools.get("https://example.org/x").strip() == b"https://example.org/x"
    assert http_tools._warned_unverified


def test_wget_is_tried_when_curl_cannot_connect(tools, monkeypatch):
    fake_tool(tools, "curl", CURL)
    fake_tool(
        tools,
        "wget",
        'out=""\nwhile [ $# -gt 0 ]; do [ "$1" = -O ] && out="$2"; shift; done\ncat > "$out"\n',
    )
    monkeypatch.setenv("FAKE_EXIT", "7")
    assert http_tools.get("https://example.org/w").strip() == b"https://example.org/w"


def test_network_falls_back_and_then_goes_straight_to_the_tools(tools, monkeypatch):
    fake_tool(tools, "curl", CURL)
    calls = []

    def broken(*args, **kwargs):
        calls.append(args)
        raise OSError("[Errno 1] _ssl.c:504: sslv3 alert handshake failure")

    monkeypatch.setattr(network.urllib_request, "urlopen", broken)
    assert network.request("https://example.org/1").strip() == b"https://example.org/1"
    assert network.request("https://example.org/2").strip() == b"https://example.org/2"
    assert len(calls) == 1
    with pytest.raises(network.HttpError):
        network.request("http://example.org/plain")


def test_no_tools_keeps_the_original_error(tools, monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("handshake failure")

    monkeypatch.setattr(network.urllib_request, "urlopen", broken)
    with pytest.raises(network.HttpError) as caught:
        network.request("https://example.org/")
    assert "handshake" in str(caught.value)
    assert not os.listdir(str(tools))
