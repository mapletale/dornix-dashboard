# -*- coding: utf-8 -*-
"""Run callbacks on the Tk thread, whichever thread asks.

libvlc events, threading.Timer and the worker threads must never touch Tk
or call back into libvlc directly: on Python 2.7 that either raises
"main thread is not in main loop" or deadlocks against a player.stop()
running on the main thread. Instead they post() here, and the Tk thread
drains the queue every few milliseconds.

core/ still does not import Tkinter: start() takes the root window.
"""
import threading

from dornix_dashboard.core.compat import queue
from dornix_dashboard.core.utils import get_logger

log = get_logger("MainThread")

_queue = queue.Queue()
_root = None
_main_ident = None
_INTERVAL_MS = 40
_BATCH = 50


def post(callback, *args, **kwargs):
    """Schedule callback(*args, **kwargs) on the Tk thread. Thread-safe."""
    _queue.put((callback, args, kwargs))


def call(callback, *args, **kwargs):
    """Run now when already on the Tk thread, otherwise post()."""
    if _main_ident is not None and threading.current_thread().ident == _main_ident:
        return callback(*args, **kwargs)
    post(callback, *args, **kwargs)
    return None


def is_main_thread():
    return _main_ident is None or threading.current_thread().ident == _main_ident


def start(root, interval_ms=_INTERVAL_MS):
    """Begin draining the queue. Call once from the Tk thread."""
    global _root, _main_ident
    _root = root
    _main_ident = threading.current_thread().ident
    root.after(interval_ms, _pump, interval_ms)


def drain():
    """Run everything queued so far. Used by tests and by _pump."""
    handled = 0
    while handled < _BATCH:
        try:
            callback, args, kwargs = _queue.get_nowait()
        except queue.Empty:
            break
        handled += 1
        try:
            callback(*args, **kwargs)
        except Exception:
            log.exception("Queued callback %r raised", callback)
    return handled


def _pump(interval_ms):
    drain()
    try:
        _root.after(interval_ms, _pump, interval_ms)
    except Exception:
        # The root is being destroyed; nothing left to drive.
        pass
