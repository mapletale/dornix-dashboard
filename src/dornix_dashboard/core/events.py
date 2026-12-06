# -*- coding: utf-8 -*-
"""Minimal pub/sub bus with per-handler error isolation."""
from dornix_dashboard.core.utils import get_logger

log = get_logger("EventBus")

MEDIA_STARTED = "media.started"
MEDIA_STOPPED = "media.stopped"
STOP_ALL_AUDIO = "media.stop_all"
LIBRARY_CHANGED = "library.changed"
TIMER_FINISHED = "timer.finished"
VOLUME_CHANGED = "volume.changed"


class EventBus(object):
    def __init__(self):
        self._subscribers = {}

    def subscribe(self, event, handler):
        self._subscribers.setdefault(event, []).append(handler)
        return handler

    def unsubscribe(self, event, handler):
        handlers = self._subscribers.get(event)
        if handlers and handler in handlers:
            handlers.remove(handler)

    def emit(self, event, **kwargs):
        delivered = 0
        # Iterate a copy: a handler is allowed to unsubscribe itself.
        for handler in list(self._subscribers.get(event, [])):
            try:
                handler(**kwargs)
                delivered += 1
            except Exception:
                log.exception("Handler for %s raised; other subscribers "
                              "still run", event)
        return delivered
