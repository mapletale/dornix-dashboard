# -*- coding: utf-8 -*-
"""Album tiles: square covers with the album and artist on or under them.

With MUSIC_ALBUMS_PER_PAGE set (4 by default) the page holds that many
albums, as large as the space allows (a 2 x 2 page on a netbook). The
title and artist then sit on a dark strip across the bottom of the cover,
so the covers can use the whole height. With 0, as many small tiles as
fit, with the text under each cover. Either way
the layout follows the space the grid actually gets, so the same code
fills a 1024x600 netbook and a 1080p television. Like the video grid, one page of tiles is built once and
refilled in place on a page turn (old graphics drivers left stale
pictures behind destroyed windows, and it is less work for a slow CPU).
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import math
import zlib

try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk

from dornix_dashboard import config
from dornix_dashboard.core import fonts
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import ngettext
from dornix_dashboard.ui.components import Tooltip, bind_tap, fit_text, safe_text

# Muted backgrounds for albums without a cover, picked by the album name so
# an album keeps its colour between visits.
PLACEHOLDER_COLOURS = (
    "#2E4A62", "#4A3B5C", "#5C3B3B", "#2F5946", "#5C523B",
    "#3B4F5C", "#523B5C", "#3D5C3B", "#5C4433", "#33505C",
)
# The playing album's cover gets a frame this thick, in the accent colour.
BORDER_PX = 3
# The strip with the title across the foot of a large cover.
STRIP_BG = "#101215"


def placeholder_colour(name):
    data = safe_text(name).encode("utf-8")
    return PLACEHOLDER_COLOURS[(zlib.crc32(data) & 0xFFFFFFFF) % len(PLACEHOLDER_COLOURS)]


def initials(name):
    """"Kind of Blue" -> "KB"; a Cyrillic title gives its first letters
    too; nothing usable -> a note."""
    words = [word for word in safe_text(name).replace("_", " ").split() if word[:1].isalnum()]
    letters = "".join(word[0] for word in words[:2]).upper()
    return letters or T.icon("music")


def tile_layout(width, height, text_h, gap, min_cover, max_cover):
    """(columns, rows, cover size) that fill width x height best.

    The fewest columns whose covers are not larger than max_cover and that
    leave room for at least two rows; covers never go below min_cover.
    """
    width = max(1, int(width))
    height = max(1, int(height))
    best = None
    for columns in range(2, 13):
        cover = (width - gap * (columns - 1)) // columns - 2 * BORDER_PX
        if cover < min_cover:
            break
        cover = min(cover, max_cover)
        rows = max(1, (height + gap) // (cover + 2 * BORDER_PX + text_h + gap))
        best = (columns, rows, cover)
        if rows >= 2:
            break
    if best is None:
        cover = max(16, min(max_cover, width - 2 * BORDER_PX))
        best = (1, max(1, (height + gap) // (cover + 2 * BORDER_PX + text_h + gap)), cover)
    return best


def _grids(count):
    """(columns, rows) with columns * rows == count, widest first."""
    return [(columns, count // columns) for columns in range(count, 0, -1) if count % columns == 0]


def page_layout(width, height, per_page, gap, max_cover):
    """The (columns, rows, cover, "overlay") that gives `per_page` albums
    a page the largest covers; the text goes on the cover itself."""
    width = max(1, int(width))
    height = max(1, int(height))
    best = None
    for columns, rows in _grids(max(1, int(per_page))):
        tile_w = (width - gap * (columns - 1)) // columns
        tile_h = (height - gap * (rows - 1)) // rows
        cover = min(tile_w, tile_h, max_cover) - 2 * BORDER_PX
        if best is None or cover > best[2]:
            best = (columns, rows, cover, "overlay")
    columns, rows, cover, style = best
    return (columns, rows, max(16, cover), style)


def per_page_setting():
    try:
        return max(0, int(getattr(config, "MUSIC_ALBUMS_PER_PAGE", 4) or 0))
    except (TypeError, ValueError):
        return 4


class AlbumGrid(tk.Frame):
    def __init__(self, parent, covers, on_activate, cover_source=None, **kwargs):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, **kwargs)
        self.covers = covers
        self.on_activate = on_activate
        # album -> picture or track to take the cover from (or None)
        self.cover_source = cover_source or (lambda album: album.get("cover"))

        self.items = []
        self.page = 0
        self.total_pages = 1
        self.playing_key = None
        self.empty_text = ""
        self.slots = []
        self._layout = None
        self._size = (0, 0)
        self._generation = 0

        self.gap = T.SP_M
        self.title_font = T.font(T.SIZE_SMALL, "bold")
        self.sub_font = T.font(T.SIZE_TINY)
        line_title = fonts.linespace(T.FAMILY, T.SIZE_SMALL, "bold") or int(T.SIZE_SMALL * 1.7)
        line_sub = fonts.linespace(T.FAMILY, T.SIZE_TINY) or int(T.SIZE_TINY * 1.7)
        self.text_h = line_title + line_sub + T.SP_XS * 2
        # On a large cover the strip's text can be a size bigger.
        self.strip_title_font = T.font(T.SIZE_BODY, "bold")
        self.strip_sub_font = T.font(T.SIZE_SMALL)

        self._build()

    # -- frame ----------------------------------------------------------------

    def _build(self):
        pager = tk.Frame(self, bg=T.BG_DEEP)
        pager.pack(side=tk.BOTTOM, fill=tk.X, pady=(T.SP_S, 0))
        self.btn_prev = self._pager_button(pager, T.icon("left"), self.prev_page)
        self.btn_prev.pack(side=tk.LEFT)
        self.btn_next = self._pager_button(pager, T.icon("right"), self.next_page)
        self.btn_next.pack(side=tk.RIGHT)
        self.page_label = tk.Label(
            pager, text="", bg=T.BG_DEEP, fg=T.TEXT_MUTED, font=T.font(T.SIZE_SMALL, "bold")
        )
        self.page_label.pack(side=tk.RIGHT, padx=T.SP_S)
        self.count_label = tk.Label(
            pager, text="", bg=T.BG_DEEP, fg=T.TEXT_DIM, font=T.font(T.SIZE_SMALL)
        )
        self.count_label.pack(side=tk.LEFT, padx=T.SP_S)

        self.area = tk.Frame(self, bg=T.BG_DEEP)
        self.area.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self.area.bind("<Configure>", self._on_configure)
        self._bind_wheel(self.area)

        self.empty_label = tk.Label(
            self.area,
            text="",
            bg=T.BG_DEEP,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_H2),
            justify="center",
            anchor="n",
            pady=T.SP_XL * 2,
        )

    def _pager_button(self, parent, caption, command):
        # Big enough for a finger: a page turn is the most common tap here.
        label = tk.Label(
            parent,
            text=caption,
            bg=T.BG_RAISED,
            fg=T.TEXT,
            font=T.font(T.SIZE_H1, "bold"),
            width=6,
            pady=T.SP_XS,
        )
        bind_tap(label, command)
        return label

    def _bind_wheel(self, widget):
        widget.bind("<Button-4>", lambda e: self.prev_page(), add="+")
        widget.bind("<Button-5>", lambda e: self.next_page(), add="+")
        widget.bind(
            "<MouseWheel>",
            lambda e: self.prev_page() if getattr(e, "delta", 0) > 0 else self.next_page(),
            add="+",
        )

    def estimate_size(self, width, height):
        """The area's size before Tk has laid it out (first page)."""
        if self._size == (0, 0):
            self._size = (int(width), int(height))

    def _on_configure(self, event):
        size = (int(event.width), int(event.height))
        if size[0] < 50 or size[1] < 50 or size == self._size:
            return
        self._size = size
        if self._compute_layout() != self._layout:
            self._render()

    def _compute_layout(self):
        width, height = self._size
        if width < 50 or height < 50:
            width, height = 560, 420
        per_page = per_page_setting()
        if per_page:
            return page_layout(
                width, height, per_page, self.gap, max_cover=max(160, int(420 * T.SCALE))
            )
        return tile_layout(
            width,
            height,
            self.text_h,
            self.gap,
            min_cover=max(64, int(96 * T.SCALE)),
            max_cover=max(120, int(190 * T.SCALE)),
        ) + ("below",)

    def page_size(self):
        columns, rows = (self._layout or self._compute_layout())[:2]
        return columns * rows

    # -- tiles ---------------------------------------------------------------

    def _ensure_slots(self):
        layout = self._compute_layout()
        if self.slots and layout == self._layout:
            return
        Tooltip.hide_any()
        for slot in self.slots:
            slot["tile"].destroy()
        self.slots = []
        self._layout = layout
        columns, rows, cover, style = layout
        for column in range(12):
            self.area.grid_columnconfigure(column, weight=1 if column < columns else 0,
                                           uniform="album" if column < columns else "")
        for index in range(columns * rows):
            row, column = divmod(index, columns)
            self.slots.append(self._build_slot(row, column, cover, style))

    def _build_slot(self, row, column, cover, style="below"):
        overlay = style == "overlay"
        tile = tk.Frame(self.area, bg=T.BG_DEEP)
        tile.grid(row=row, column=column, padx=0, pady=(0, self.gap), sticky="n")
        frame = tk.Frame(
            tile, bg=T.BG_DEEP, width=cover + 2 * BORDER_PX, height=cover + 2 * BORDER_PX
        )
        frame.pack()
        frame.pack_propagate(False)
        picture = tk.Label(
            frame, text="", bd=0, bg=T.BG_RAISED, fg=T.TEXT, font=T.font(T.SIZE_H1, "bold")
        )
        picture.pack(fill=tk.BOTH, expand=True, padx=BORDER_PX, pady=BORDER_PX)
        if overlay:
            # A solid strip (Tk has no transparency) over the cover's foot.
            strip = tk.Frame(frame, bg=STRIP_BG)
            strip.place(x=BORDER_PX, rely=1.0, y=-BORDER_PX, anchor="sw",
                        width=cover)
            title = tk.Label(strip, text="", bg=STRIP_BG, fg=T.TEXT,
                             font=self.strip_title_font, anchor="w")
            title.pack(fill=tk.X, padx=T.SP_S, pady=(T.SP_XS, 0))
            sub = tk.Label(strip, text="", bg=STRIP_BG, fg=T.TEXT_MUTED,
                           font=self.strip_sub_font, anchor="w")
            sub.pack(fill=tk.X, padx=T.SP_S, pady=(0, T.SP_XS))
            extra = (strip,)
            text_w = cover - 2 * T.SP_S
        else:
            title = tk.Label(tile, text="", bg=T.BG_DEEP, fg=T.TEXT, font=self.title_font,
                             anchor="w")
            title.pack(fill=tk.X, padx=BORDER_PX, pady=(T.SP_XS, 0))
            sub = tk.Label(tile, text="", bg=T.BG_DEEP, fg=T.TEXT_MUTED, font=self.sub_font,
                           anchor="w")
            sub.pack(fill=tk.X, padx=BORDER_PX)
            extra = ()
            text_w = cover
        slot = {
            "item": None,
            "tile": tile,
            "frame": frame,
            "picture": picture,
            "title": title,
            "sub": sub,
            "cover": cover,
            "text_w": text_w,
            "overlay": overlay,
            "tooltip": Tooltip((picture, title), ""),
        }
        widgets = (tile, frame, picture, title, sub) + extra
        bind_tap(list(widgets), lambda s=slot: self._activate(s))
        for widget in widgets:
            self._bind_wheel(widget)
        return slot

    def _activate(self, slot):
        if slot["item"] is not None:
            self.on_activate(slot["item"])

    # -- content ---------------------------------------------------------------

    def set_items(self, items, empty_text=None, reset_page=False, playing_key=None):
        self.items = list(items or [])
        self.empty_text = empty_text or ""
        self.playing_key = playing_key
        if reset_page:
            self.page = 0
        self._render()

    def set_playing(self, key):
        """Move the "playing" frame without refilling the page."""
        if key == self.playing_key:
            return
        self.playing_key = key
        for slot in self.slots:
            if slot["item"] is not None:
                self._paint_state(slot, slot["item"])

    def show_page_of(self, key):
        for index, item in enumerate(self.items):
            if item.get("key") == key:
                page = index // max(1, self.page_size())
                if page != self.page:
                    self.page = page
                    self._render()
                return

    def prev_page(self):
        if self.page > 0:
            self.page -= 1
            self._render()

    def next_page(self):
        if self.page < self.total_pages - 1:
            self.page += 1
            self._render()

    def _render(self):
        Tooltip.hide_any()
        self._generation += 1
        self._ensure_slots()
        per_page = max(1, len(self.slots))
        total = len(self.items)
        self.total_pages = max(1, int(math.ceil(float(total) / per_page)))
        self.page = max(0, min(self.page, self.total_pages - 1))
        start = self.page * per_page
        visible = self.items[start:start + per_page]
        for index, slot in enumerate(self.slots):
            if index < len(visible):
                self._fill(slot, visible[index])
            else:
                self._blank(slot)
        if not total:
            self.empty_label.config(text=self.empty_text)
            self.empty_label.place(x=0, y=0, relwidth=1, relheight=1)
            self.empty_label.lift()
        else:
            self.empty_label.place_forget()
        self._update_pager()

    def _update_pager(self):
        self.page_label.config(text="%d / %d" % (self.page + 1, self.total_pages))
        many = self.total_pages > 1
        self.btn_prev.config(fg=T.TEXT if many and self.page > 0 else T.TEXT_DIM)
        self.btn_next.config(
            fg=T.TEXT if many and self.page < self.total_pages - 1 else T.TEXT_DIM
        )
        albums = sum(1 for item in self.items if not item.get("virtual"))
        self.count_label.config(
            text=ngettext("{count} album", "{count} albums", albums).format(count=albums)
            if albums else ""
        )

    def _blank(self, slot):
        slot["item"] = None
        slot["tooltip"].text = ""
        slot["picture"].image = None
        slot["picture"].config(image="", text="", bg=T.BG_DEEP)
        slot["frame"].config(bg=T.BG_DEEP)
        slot["title"].config(text="")
        slot["sub"].config(text="")

    def _fill(self, slot, item):
        slot["item"] = item
        cover = slot["cover"]
        generation = self._generation
        source = self.cover_source(item)
        photo = None
        if source and self.covers is not None:
            photo = self.covers.get(
                source, cover, cover,
                on_ready=lambda: self._cover_ready(generation, slot, item, source),
            )
        self._show_picture(slot, item, photo)

        font = self.strip_title_font if slot["overlay"] else self.title_font
        title, cut = fit_text(item.get("title", ""), font, slot["text_w"])
        slot["title"].config(text=title)
        slot["tooltip"].text = safe_text(item.get("title")) if cut else ""
        self._paint_state(slot, item)

    def _show_picture(self, slot, item, photo):
        picture = slot["picture"]
        if photo is not None:
            picture.image = photo  # Tk does not keep the reference itself
            picture.config(image=photo, text="", bg=T.BG_DEEP)
        else:
            picture.image = None
            picture.config(
                image="",
                text=item.get("glyph") or initials(item.get("title")),
                bg=item.get("colour") or placeholder_colour(item.get("key")),
                fg="#E8EAED",
            )

    def _cover_ready(self, generation, slot, item, source):
        if generation != self._generation or slot["item"] is not item:
            return
        cover = slot["cover"]
        photo = self.covers.get(source, cover, cover)
        if photo is not None:
            self._show_picture(slot, item, photo)

    def _subtitle(self, item):
        parts = []
        if item.get("artist"):
            parts.append(item["artist"])
        if item.get("year"):
            parts.append(item["year"])
        if not parts or item.get("virtual"):
            count = int(item.get("count") or 0)
            parts.append(ngettext("{count} track", "{count} tracks", count).format(count=count))
        return " · ".join(safe_text(part) for part in parts)

    def _paint_state(self, slot, item):
        playing = item.get("key") == self.playing_key and self.playing_key is not None
        slot["frame"].config(bg=T.ACCENT if playing else T.BG_DEEP)
        text = self._subtitle(item)
        if playing:
            text = "{} {}".format(T.icon("play"), text)
        font = self.strip_sub_font if slot["overlay"] else self.sub_font
        text, _cut = fit_text(text, font, slot["text_w"])
        slot["sub"].config(text=text, fg=T.ACCENT if playing else T.TEXT_MUTED)
