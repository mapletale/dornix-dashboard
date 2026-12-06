# -*- coding: utf-8 -*-
"""HTTPS through the system's curl or wget, when Python's own cannot.

An old Python (2.7.3 on Ubuntu 12.04 / Mint 13) has no SNI and an old
TLS stack, so many HTTPS sites refuse it, while the curl or wget of the
same system still connect. Only plain GET requests come here, and only
after Python's own attempt failed without an HTTP answer.

The address goes to curl and wget on standard input, not the command
line, so an API key in it does not show up in the process list.

Very old systems also have an out-of-date list of certificate
authorities (Let's Encrypt's current root is missing on them). Then the
certificate cannot be checked at all; the request is retried without the
check, which is what Python 2.7.3's own urllib2 always does, and the log
says so once.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import os
import subprocess
import tempfile
import threading

from dornix_dashboard.core.utils import get_logger, which
from dornix_dashboard.core.compat import to_text

log = get_logger("Network")

# curl exit codes that mean "the certificate could not be verified".
CURL_CERT_ERRORS = (35, 51, 58, 60, 77, 83)
WGET_CERT_ERROR = 5
WGET_SERVER_ERROR = 8

_warned_unverified = []


class ToolError(Exception):
    """Failure from the tool; `status` is the HTTP code when one came back."""

    def __init__(self, message, status=None):
        Exception.__init__(self, message)
        self.status = status


def available():
    """Names of the tools found on this system, in the order they are tried."""
    return [name for name in ("curl", "wget") if which(name)]


def _quote(text):
    """A value for a curl config file line."""
    return '"%s"' % text.replace("\\", "\\\\").replace('"', '\\"')


def _run(args, stdin_text, timeout):
    process = subprocess.Popen(
        args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    # Python 2's communicate() has no timeout: a timer kills a tool that
    # hangs past its own --max-time / -T.
    killed = []

    def kill():
        killed.append(True)
        try:
            process.kill()
        except OSError:
            pass

    timer = threading.Timer(timeout + 15, kill)
    timer.daemon = True
    timer.start()
    try:
        out, err = process.communicate(stdin_text.encode("utf-8"))
    finally:
        timer.cancel()
    if killed:
        raise ToolError("%s did not finish" % args[0])
    return process.returncode, out, err


def _read(path):
    with open(path, "rb") as handle:
        return handle.read()


def _curl(url, headers, timeout, verify):
    handle, path = tempfile.mkstemp(prefix="dashboard-http-")
    os.close(handle)
    try:
        lines = ["url = %s" % _quote(url)]
        lines += ["header = %s" % _quote("%s: %s" % item) for item in sorted(headers.items())]
        args = ["curl", "-sS", "-L", "--max-time", to_text(int(timeout)), "-o", path]
        args += ["-w", "%{http_code}", "-K", "-"]
        if not verify:
            args.insert(1, "-k")
        code, out, err = _run(args, "\n".join(lines) + "\n", timeout)
        if code in CURL_CERT_ERRORS:
            raise ToolError("certificate", "cert")
        if code != 0:
            raise ToolError("curl exit %d: %s" % (code, err.decode("utf-8", "replace").strip()))
        try:
            status = int(out.decode("ascii", "replace").strip() or 0)
        except ValueError:
            status = 0
        if status >= 400:
            raise ToolError("HTTP %d" % status, status)
        return _read(path)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def _wget(url, headers, timeout, verify):
    handle, path = tempfile.mkstemp(prefix="dashboard-http-")
    os.close(handle)
    try:
        args = ["wget", "-q", "--tries=1", "-T", to_text(int(timeout)), "-O", path, "-i", "-"]
        args += ["--header=%s: %s" % item for item in sorted(headers.items())]
        if not verify:
            args.insert(1, "--no-check-certificate")
        code, _out, err = _run(args, url + "\n", timeout)
        if code == WGET_CERT_ERROR:
            raise ToolError("certificate", "cert")
        if code == WGET_SERVER_ERROR:
            # wget does not say which code; treat it as an HTTP answer so
            # the caller does not try yet another way.
            raise ToolError("the server answered with an error", 400)
        if code != 0:
            raise ToolError("wget exit %d: %s" % (code, err.decode("utf-8", "replace").strip()))
        return _read(path)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def get(url, headers=None, timeout=10):
    """The body as bytes via curl or wget.

    Raises ToolError: with `status` set when the server answered with an
    HTTP error (no point trying other ways then), else for the last tool.
    """
    headers = dict(headers or {})
    tools = available()
    if not tools:
        raise ToolError("neither curl nor wget is installed")
    last = None
    for name in tools:
        fetch = _curl if name == "curl" else _wget
        try:
            return fetch(url, headers, timeout, True)
        except ToolError as exc:
            if exc.status == "cert":
                if not _warned_unverified:
                    _warned_unverified.append(True)
                    log.warning(
                        "%s cannot verify the server's certificate (the system's "
                        "list of certificate authorities is probably too old); "
                        "fetching without the check",
                        name,
                    )
                try:
                    return fetch(url, headers, timeout, False)
                except ToolError as again:
                    exc = again
            if exc.status not in (None, "cert"):
                raise exc
            last = exc
        except OSError as exc:
            last = ToolError("%s: %s" % (name, exc))
    raise last
