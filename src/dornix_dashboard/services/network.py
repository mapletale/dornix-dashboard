# -*- coding: utf-8 -*-
"""Minimal HTTP fetch used by the weather and news workers."""

from __future__ import absolute_import, division, print_function, unicode_literals

import json

from dornix_dashboard.core.compat import to_native, to_text, urllib_error, urllib_request
from dornix_dashboard.core.utils import get_logger, redact_url
from dornix_dashboard.services import http_tools

log = get_logger("Network")

# Some feeds answer the default "Python-urllib" agent with 403.
USER_AGENT = "Mozilla/5.0 (compatible; DornixDashboard/2.0)"

# Set once Python's own HTTPS failed and curl or wget worked: later HTTPS
# requests then go to them straight away instead of failing first.
_use_tools_for_https = []

# Never write an API key to the log file (kept under this name for callers).
redact = redact_url


class HttpError(Exception):
    """A request that failed; `status` is the HTTP code, or None."""

    def __init__(self, message, status=None):
        Exception.__init__(self, message)
        self.status = status


def request(url, headers=None, data=None, method=None, timeout=10):
    """Return the response body as bytes; raise HttpError on any failure.

    `data` (bytes) makes it a POST unless `method` says otherwise.
    """
    all_headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    all_headers.update(headers or {})
    # httplib glues the request together as `str`: unicode headers next
    # to a binary body would fail on Python 2, so everything goes native.
    native = dict((to_native(k), to_native(v)) for k, v in all_headers.items())
    simple_https = url.lower().startswith("https:") and data is None and method in (None, "GET")
    if simple_https and _use_tools_for_https:
        return _via_tools(url, all_headers, timeout)
    handle = None
    try:
        req = urllib_request.Request(to_native(url), data=data, headers=native)
        if method:
            req.get_method = lambda: to_native(method)
        handle = urllib_request.urlopen(req, timeout=timeout)
        return handle.read()
    except urllib_error.HTTPError as exc:
        raise HttpError("HTTP %s from %s" % (exc.code, redact(url)), exc.code)
    except Exception as exc:
        if simple_https and http_tools.available():
            log.info("HTTPS failed in Python (%s); trying curl/wget", to_text(exc))
            body = _via_tools(url, all_headers, timeout)
            if not _use_tools_for_https:
                _use_tools_for_https.append(True)
                log.warning(
                    "Python's HTTPS does not work here (%s); using %s instead",
                    to_text(exc),
                    " or ".join(http_tools.available()),
                )
            return body
        raise HttpError("%s: %s" % (redact(url), to_text(exc)))
    finally:
        if handle is not None:
            try:
                handle.close()
            except Exception:
                pass


def _via_tools(url, headers, timeout):
    try:
        return http_tools.get(url, headers, timeout)
    except http_tools.ToolError as exc:
        status = exc.status if isinstance(exc.status, int) else None
        raise HttpError("%s: %s" % (redact(url), to_text(exc)), status)


def request_json(url, headers=None, data=None, method=None, timeout=10):
    """request() and decode the JSON answer (None for an empty body)."""
    all_headers = {"Accept": "application/json"}
    all_headers.update(headers or {})
    body = request(url, all_headers, data, method, timeout)
    if not body or not body.strip():
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except ValueError as exc:
        raise HttpError("Not JSON from %s: %s" % (redact(url), to_text(exc)))


def fetch_url(url, timeout=10):
    """Return raw bytes, or None on any failure."""
    try:
        return request(url, timeout=timeout)
    except HttpError as exc:
        # A warning, not debug: "the weather never updates" has to be
        # answerable from the log.
        log.warning("Fetch failed: %s", exc)
        return None
