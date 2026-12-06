# -*- coding: utf-8 -*-
"""
Font family resolution.

Tk silently falls back to a default face when asked for a family it cannot
resolve, and that fallback often has poor Unicode coverage - which is how
you end up with empty boxes instead of icons. Rather than assuming a font
is present, we ask Tk what it actually has and pick the first match from
the preference list in config.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

from dornix_dashboard import config
from dornix_dashboard.core.utils import get_logger

log = get_logger("Fonts")

_resolved = {}


def _available_families():
    try:
        import tkFont
    except ImportError:
        from tkinter import font as tkFont
    try:
        return set(tkFont.families())
    except Exception:
        log.warning("Could not query font families from Tk")
        return set()


def resolve(preferences, cache_key):
    """Return the first family from `preferences` that Tk knows about."""
    if cache_key in _resolved:
        return _resolved[cache_key]

    available = _available_families()
    chosen = None

    if available:
        lookup = dict((name.lower(), name) for name in available)
        for wanted in preferences:
            match = lookup.get(wanted.lower())
            if match:
                chosen = match
                break

    if chosen is None:
        chosen = preferences[0] if preferences else "Helvetica"
        log.warning(
            "None of %r are installed; falling back to %r. "
            "Icons may render as boxes - set ICON_STYLE='ascii' in "
            "config.py if that happens.",
            preferences,
            chosen,
        )
    else:
        log.info("Using font family %r for %s", chosen, cache_key)

    _resolved[cache_key] = chosen
    return chosen


def resolve_all():
    """Called once after the Tk root exists, before any widget is built."""
    return {
        "sans": resolve(config.FONT_FAMILIES, "sans"),
        "mono": resolve(config.FONT_FAMILIES_MONO, "mono"),
        "clock": resolve(config.FONT_FAMILIES_CLOCK, "clock"),
    }


def linespace(family, size, weight="normal"):
    """Height of one line of text in pixels, or None without a Tk root."""
    try:
        try:
            import tkFont
        except ImportError:
            from tkinter import font as tkFont
        return int(tkFont.Font(family=family, size=size, weight=weight).metrics("linespace"))
    except Exception:
        return None
