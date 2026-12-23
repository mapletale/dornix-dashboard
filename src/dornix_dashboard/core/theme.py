# -*- coding: utf-8 -*-
"""
Runtime theme: reads config, measures the screen, derives every size.

Call init() once after the Tk root exists and before building widgets.
Everything below is a module-level global so call sites stay plain
attribute reads (T.SIZE_BODY) rather than function calls.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

from dornix_dashboard import config
from dornix_dashboard.core import fonts
from dornix_dashboard.core.utils import get_logger

log = get_logger("Theme")

# Populated by init(). Defaults keep the module importable for tests that
# never construct a Tk root.
SCALE = 1.0
FONT_SCALE = 1.0

SCREEN_W = config.BASE_WIDTH
SCREEN_H = config.BASE_HEIGHT
STATUS_BAR_H = config.STATUS_BAR_HEIGHT
NAV_RAIL_W = config.NAV_RAIL_WIDTH
DETAIL_W = config.DETAIL_PANEL_WIDTH
CONTENT_W = SCREEN_W - NAV_RAIL_W
CONTENT_H = SCREEN_H - STATUS_BAR_H

FAMILY = "Helvetica"
FAMILY_MONO = "Courier"
FAMILY_CLOCK = "Courier"

SIZE_CLOCK = config.FONT_SIZE_CLOCK
SIZE_TEMPERATURE = config.FONT_SIZE_TEMPERATURE
SIZE_STATUS_DATE = config.FONT_SIZE_STATUS_DATE
SIZE_STATUS_AIR = config.FONT_SIZE_STATUS_AIR
SIZE_DISPLAY = config.FONT_SIZE_DISPLAY
SIZE_RECIPE_INGREDIENT = config.FONT_SIZE_RECIPE_INGREDIENT
SIZE_RECIPE_STEP = config.FONT_SIZE_RECIPE_STEP
SIZE_H1 = config.FONT_SIZE_H1
SIZE_H2 = config.FONT_SIZE_H2
SIZE_BODY = config.FONT_SIZE_BODY
SIZE_NEWS = config.NEWS_FONT_SIZE
SIZE_RADIO_NAME = config.RADIO_TILE_NAME_SIZE
SIZE_RADIO_NOTE = config.RADIO_TILE_NOTE_SIZE
RADIO_TILE_H = config.RADIO_TILE_HEIGHT
RADIO_TILE_MIN_W = config.RADIO_TILE_MIN_WIDTH
SIZE_NEWS_SOURCE = config.NEWS_SOURCE_FONT_SIZE
SIZE_SMALL = config.FONT_SIZE_SMALL
SIZE_TINY = config.FONT_SIZE_TINY
SIZE_ACTION_ICON = config.DETAIL_ACTION_ICON_SIZE
SIZE_ACTION_LABEL = config.DETAIL_ACTION_LABEL_SIZE

SP_XS = config.SPACING_XS
SP_S = config.SPACING_S
SP_M = config.SPACING_M
SP_L = config.SPACING_L
SP_XL = config.SPACING_XL

POSTER_W = config.POSTER_WIDTH
POSTER_H = config.POSTER_HEIGHT
CARD_BADGE_H = config.CARD_BADGE_HEIGHT
CARD_TITLE_H = 18
CARD_TITLE_LINES = config.CARD_TITLE_LINES
CARD_TOTAL_H = POSTER_H + CARD_BADGE_H + CARD_TITLE_H + 8
CARD_TITLE_CHARS = 15

GRID_COLS = 4
GRID_ROWS = 2
GRID_PAGE_SIZE = 8

# Colours pass through unchanged - they do not scale.
BG_DEEP = config.COLOR_BG_DEEP
BG_SURFACE = config.COLOR_BG_SURFACE
BG_RAISED = config.COLOR_BG_RAISED
BG_HOVER = config.COLOR_BG_HOVER
BG_ACTIVE = config.COLOR_BG_ACTIVE
BORDER = config.COLOR_BORDER
BORDER_STRONG = config.COLOR_BORDER_STRONG
TEXT = config.COLOR_TEXT
TEXT_MUTED = config.COLOR_TEXT_MUTED
TEXT_DIM = config.COLOR_TEXT_DIM
ACCENT = config.COLOR_ACCENT
ACCENT_DIM = config.COLOR_ACCENT_DIM
SUCCESS = config.COLOR_SUCCESS
WARNING = config.COLOR_WARNING
DANGER = config.COLOR_DANGER
GOLD = config.COLOR_GOLD

TICK_CLOCK_MS = config.TICK_CLOCK_MS
TICK_INFO_MS = config.TICK_INFO_MS
TICK_VOLUME_MS = config.TICK_VOLUME_MS
TICK_HOTKEY_MS = config.TICK_HOTKEY_MS
TICK_PROGRESS_MS = config.TICK_PROGRESS_MS

ICONS = dict(config.ICONS_SHAPES)


def _px(value):
    return max(1, int(round(value * SCALE)))


def _pt(value):
    return max(6, int(round(value * FONT_SCALE)))


def init(screen_w, screen_h):
    global SCALE, FONT_SCALE, SCREEN_W, SCREEN_H
    global STATUS_BAR_H, NAV_RAIL_W, DETAIL_W, CONTENT_W, CONTENT_H
    global FAMILY, FAMILY_MONO, FAMILY_CLOCK
    global SIZE_CLOCK, SIZE_TEMPERATURE, SIZE_STATUS_DATE, SIZE_STATUS_AIR
    global SIZE_DISPLAY, SIZE_H1, SIZE_H2, SIZE_BODY, SIZE_SMALL, SIZE_TINY
    global SIZE_NEWS, SIZE_NEWS_SOURCE
    global SIZE_RADIO_NAME, SIZE_RADIO_NOTE
    global RADIO_TILE_H, RADIO_TILE_MIN_W
    global SIZE_ACTION_ICON, SIZE_ACTION_LABEL
    global SIZE_RECIPE_INGREDIENT, SIZE_RECIPE_STEP
    global SP_XS, SP_S, SP_M, SP_L, SP_XL
    global POSTER_W, POSTER_H, CARD_BADGE_H, CARD_TITLE_H, CARD_TOTAL_H, CARD_TITLE_CHARS
    global GRID_COLS, GRID_ROWS, GRID_PAGE_SIZE, ICONS

    SCREEN_W = int(screen_w)
    SCREEN_H = int(screen_h)

    raw = min(float(SCREEN_W) / config.BASE_WIDTH, float(SCREEN_H) / config.BASE_HEIGHT)
    if config.UI_SCALE != "auto":
        try:
            raw = float(config.UI_SCALE)
        except (TypeError, ValueError):
            log.warning("UI_SCALE = %r is neither auto nor a number; using auto", config.UI_SCALE)
    SCALE = max(config.UI_SCALE_MIN, min(config.UI_SCALE_MAX, raw))

    # Text grows more slowly than boxes; otherwise a 1080p screen ends up
    # with headlines you could read from the next room.
    FONT_SCALE = 1.0 + (SCALE - 1.0) * config.FONT_SCALE_DAMPING

    families = fonts.resolve_all()
    FAMILY = families["sans"]
    FAMILY_MONO = families["mono"]
    FAMILY_CLOCK = families["clock"]

    ICONS = dict(config.ICONS_ASCII if config.ICON_STYLE == "ascii" else config.ICONS_SHAPES)

    STATUS_BAR_H = _px(config.STATUS_BAR_HEIGHT)
    NAV_RAIL_W = _px(config.NAV_RAIL_WIDTH)
    DETAIL_W = _px(config.DETAIL_PANEL_WIDTH)
    CONTENT_W = SCREEN_W - NAV_RAIL_W
    CONTENT_H = SCREEN_H - STATUS_BAR_H

    SIZE_CLOCK = _pt(config.FONT_SIZE_CLOCK)
    SIZE_TEMPERATURE = _pt(config.FONT_SIZE_TEMPERATURE)
    SIZE_STATUS_DATE = _pt(config.FONT_SIZE_STATUS_DATE)
    SIZE_STATUS_AIR = _pt(config.FONT_SIZE_STATUS_AIR)
    SIZE_DISPLAY = _pt(config.FONT_SIZE_DISPLAY)
    SIZE_RECIPE_INGREDIENT = _pt(config.FONT_SIZE_RECIPE_INGREDIENT)
    SIZE_RECIPE_STEP = _pt(config.FONT_SIZE_RECIPE_STEP)
    SIZE_H1 = _pt(config.FONT_SIZE_H1)
    SIZE_H2 = _pt(config.FONT_SIZE_H2)
    SIZE_BODY = _pt(config.FONT_SIZE_BODY)
    SIZE_NEWS = _pt(config.NEWS_FONT_SIZE)
    SIZE_RADIO_NAME = _pt(config.RADIO_TILE_NAME_SIZE)
    SIZE_RADIO_NOTE = _pt(config.RADIO_TILE_NOTE_SIZE)
    RADIO_TILE_H = _px(config.RADIO_TILE_HEIGHT)
    RADIO_TILE_MIN_W = _px(config.RADIO_TILE_MIN_WIDTH)
    SIZE_NEWS_SOURCE = _pt(config.NEWS_SOURCE_FONT_SIZE)
    SIZE_SMALL = _pt(config.FONT_SIZE_SMALL)
    SIZE_TINY = _pt(config.FONT_SIZE_TINY)
    SIZE_ACTION_ICON = _pt(config.DETAIL_ACTION_ICON_SIZE)
    SIZE_ACTION_LABEL = _pt(config.DETAIL_ACTION_LABEL_SIZE)

    SP_XS = _px(config.SPACING_XS)
    SP_S = _px(config.SPACING_S)
    SP_M = _px(config.SPACING_M)
    SP_L = _px(config.SPACING_L)
    SP_XL = _px(config.SPACING_XL)

    POSTER_W = _px(config.POSTER_WIDTH)
    POSTER_H = _px(config.POSTER_HEIGHT)
    _BASE_POSTER[:] = [POSTER_W, POSTER_H]
    CARD_BADGE_H = _px(config.CARD_BADGE_HEIGHT)
    CARD_TITLE_H = _card_title_height()

    _compute_grid()

    log.info(
        "Screen %dx%d, scale %.2f (fonts %.2f), grid %dx%d",
        SCREEN_W,
        SCREEN_H,
        SCALE,
        FONT_SCALE,
        GRID_COLS,
        GRID_ROWS,
    )


def _card_title_height():
    """CARD_TITLE_HEIGHT, or with "auto" just enough for CARD_TITLE_LINES."""
    if config.CARD_TITLE_HEIGHT != "auto":
        return _px(config.CARD_TITLE_HEIGHT)
    line = fonts.linespace(FAMILY, SIZE_SMALL) or int(SIZE_SMALL * 1.7)
    return line * max(1, int(config.CARD_TITLE_LINES)) + _px(2)


# Extra height of the video screen's header when it wraps onto a second
# line (narrow screen, long translated captions); see set_video_header_extra.
VIDEO_HEADER_EXTRA = 0


def set_video_header_extra(pixels):
    """Recompute the poster grid for a taller video header. True if changed."""
    global VIDEO_HEADER_EXTRA
    pixels = max(0, int(pixels))
    if pixels == VIDEO_HEADER_EXTRA:
        return False
    before = (GRID_COLS, GRID_ROWS)
    VIDEO_HEADER_EXTRA = pixels
    _compute_grid()
    return before != (GRID_COLS, GRID_ROWS)


# Posters as configured (scaled); _compute_grid may shrink them a little.
_BASE_POSTER = [POSTER_W, POSTER_H]
# The smallest share of the configured poster size used to fit one more row.
POSTER_MIN_SHRINK = 0.82


def _compute_grid():
    """Fit as many poster cards as the content area actually allows.

    Every pixel the grid's own widgets add is counted: the padding around
    each card and poster, the pager and the letter strip. Leaving them out
    made the last row taller than the space, which pushed the pager off
    the bottom of a 1024x600 screen.
    """
    global GRID_COLS, GRID_ROWS, GRID_PAGE_SIZE
    global POSTER_W, POSTER_H, CARD_TOTAL_H, CARD_TITLE_CHARS

    POSTER_W, POSTER_H = _BASE_POSTER
    if config.GRID_ROWS == "auto":
        _shrink_posters_for_another_row()
    CARD_TOTAL_H = POSTER_H + CARD_BADGE_H + CARD_TITLE_H + SP_XS * 2
    CARD_TITLE_CHARS = max(8, int(POSTER_W / max(1.0, SIZE_SMALL * 0.62)))

    if config.GRID_COLUMNS != "auto":
        GRID_COLS = int(config.GRID_COLUMNS)
    else:
        available_w = CONTENT_W - DETAIL_W - SP_M * 3
        # card padx on both sides plus poster padx inside the card
        cell_w = POSTER_W + SP_XS * 4
        GRID_COLS = max(2, int(available_w // cell_w))

    if config.GRID_ROWS != "auto":
        GRID_ROWS = int(config.GRID_ROWS)
    else:
        GRID_ROWS = max(1, int(_grid_height() // max(1, _cell_height(POSTER_H))))

    GRID_PAGE_SIZE = GRID_COLS * GRID_ROWS


def _grid_height():
    """Height left for poster cards on the video screen."""
    # Video header (tabs and menus), the pager row - which also holds
    # the letter strip - and the bottom margin of the screen body.
    header = _px(54) + VIDEO_HEADER_EXTRA
    pager = _px(28) + SP_S
    return CONTENT_H - (header + pager + SP_M)


def _cell_height(poster_h):
    # Each card: poster padding on top and the card's own gap below.
    return poster_h + CARD_BADGE_H + CARD_TITLE_H + SP_XS * 2


def _shrink_posters_for_another_row():
    """Slightly smaller posters when that fits a whole extra row.

    At 1024x600 the video header takes two lines, and the second row of
    films missed by a few pixels: the page showed one row and a gap.
    """
    global POSTER_W, POSTER_H
    available = _grid_height()
    rows = int(available // max(1, _cell_height(POSTER_H)))
    wanted = rows + 1
    if rows >= 3:
        return  # plenty of rows already; keep the posters as configured
    poster_h = available // wanted - (_cell_height(0))
    if poster_h >= POSTER_H * POSTER_MIN_SHRINK:
        ratio = float(POSTER_W) / max(1, POSTER_H)
        POSTER_H = int(poster_h)
        POSTER_W = max(1, int(round(POSTER_H * ratio)))


def font(size, weight="normal", family=None):
    return (family or FAMILY, size, weight)


def icon(name):
    """Icon lookup that degrades to a dot rather than raising."""
    return ICONS.get(name, "\u25cf")
