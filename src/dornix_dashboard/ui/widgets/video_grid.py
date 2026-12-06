# -*- coding: utf-8 -*-
"""Paginated poster grid.

set_items() and select_path() are deliberately different in cost:
set_items rebuilds cards and reloads posters, select_path only repaints
existing widgets. Rebuilding on every click made the whole tab visibly
flicker on slow hardware.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import math
try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk

from dornix_dashboard import config
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _, ngettext
from dornix_dashboard.core.utils import format_short_duration
from dornix_dashboard.ui.components import Tooltip, fit_text, safe_text, truncate


def _px_pager():
    """Room taken in the pager row by the arrows and the page counter."""
    return int(T.SIZE_H2 * 4 * 2 + T.SIZE_SMALL * 6 + T.SP_S * 4)


class VideoGrid(tk.Frame):
    def __init__(self, parent, thumbnails, on_select, on_activate, **kwargs):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, **kwargs)
        self.thumbnails = thumbnails
        self.on_select = on_select
        self.on_activate = on_activate

        self.items = []
        self.selected_path = None
        self.page = 0
        self.total_pages = 1
        self.empty_text = _("Nothing here")
        self.cards = {}
        self.alphabetical = True
        self._render_generation = 0
        self.slots = []
        self._slot_geometry = None
        self.empty_label = None

        self._build()

    def _build(self):
        # The pager is packed first: pack hands out space in packing order,
        # and a grid packed before it with expand=True took the whole
        # height, pushing the pager off the bottom of a 600 px screen.
        pager = tk.Frame(self, bg=T.BG_DEEP)
        pager.pack(side=tk.BOTTOM, fill=tk.X, pady=(T.SP_S, 0))

        self.btn_prev = self._pager_button(pager, T.icon("left"), self.prev_page)
        self.btn_prev.pack(side=tk.LEFT)

        self.btn_next = self._pager_button(pager, T.icon("right"), self.next_page)
        self.btn_next.pack(side=tk.RIGHT)

        self.page_label = tk.Label(
            pager, text="1 / 1", bg=T.BG_DEEP, fg=T.TEXT_MUTED, font=T.font(T.SIZE_SMALL, "bold")
        )
        self.page_label.pack(side=tk.RIGHT, padx=T.SP_S)

        # Paging stays, but a letter strip makes a large library navigable:
        # 500 films is 60-odd pages, which no amount of clicking fixes. It
        # shares the pager's row so it costs no height.
        self.alphabet_bar = tk.Frame(pager, bg=T.BG_DEEP)
        self.alphabet_bar.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=T.SP_S)
        self.letter_buttons = {}

        self.grid_area = tk.Frame(self, bg=T.BG_DEEP)
        self.grid_area.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

    def _render_alphabet(self):
        """Show one button per letter present in the current list."""
        for widget in self.alphabet_bar.winfo_children():
            widget.destroy()
        self.letter_buttons = {}

        # Letters only mean something when the list is in title order; in
        # "recently added" order a jump to "M" landed on a random page.
        if (
            not config.GRID_SHOW_ALPHABET
            or not self.alphabetical
            or len(self.items) < config.GRID_ALPHABET_MIN_ITEMS
        ):
            return

        present = {}
        for index, item in enumerate(self.items):
            letter = self._letter_for(item)
            if letter not in present:
                present[letter] = index

        if len(present) < 2:
            return

        letters = sorted(present)
        # Russian and English titles together are 60 letters, far wider
        # than the strip. Thin them out evenly instead of letting the row
        # run off the screen; the pager covers the gaps.
        per_letter = max(1, int(T.SIZE_TINY * 1.4) + T.SP_XS)
        width = T.CONTENT_W - T.DETAIL_W - T.SP_M * 3 - _px_pager()
        fit = max(6, int(width // per_letter))
        if len(letters) > fit:
            step = int(math.ceil(float(len(letters)) / fit))
            letters = letters[::step]

        for letter in letters:
            button = tk.Label(
                self.alphabet_bar,
                text=letter,
                bg=T.BG_DEEP,
                fg=T.TEXT_MUTED,
                font=T.font(T.SIZE_TINY, "bold"),
                padx=max(2, T.SP_XS // 2),
            )
            button.pack(side=tk.LEFT)
            button.bind("<Button-1>", lambda e, index=present[letter]: self.jump_to(index))
            button.bind("<Enter>", lambda e, b=button: b.config(fg=T.ACCENT))
            button.bind("<Leave>", lambda e, b=button: self._paint_letter(b))
            self.letter_buttons[letter] = button

        self._highlight_current_letter()

    def _letter_for(self, item):
        name = safe_text(item.get("display_name") or item.get("name") or "")
        name = name.lstrip("[](){}\"'" + " ")
        if not name:
            return "#"
        first = name[0].upper()
        # Digits and anything non-alphabetic share one bucket rather than
        # producing a strip of one-item letters.
        return first if first.isalpha() else "#"

    def _paint_letter(self, button):
        active = button is self.letter_buttons.get(self._current_letter())
        button.config(fg=T.ACCENT if active else T.TEXT_MUTED)

    def _current_letter(self):
        start = self.page * T.GRID_PAGE_SIZE
        if 0 <= start < len(self.items):
            return self._letter_for(self.items[start])
        return None

    def _highlight_current_letter(self):
        current = self._current_letter()
        for letter, button in self.letter_buttons.items():
            button.config(fg=T.ACCENT if letter == current else T.TEXT_MUTED)

    def jump_to(self, index):
        """Turn to the page holding the item at `index`."""
        if not self.items:
            return
        page = index // T.GRID_PAGE_SIZE
        if page != self.page:
            self.page = min(page, max(0, self.total_pages - 1))
            self._render()
        else:
            self._highlight_current_letter()

    def _pager_button(self, parent, caption, command):
        label = tk.Label(
            parent,
            text=caption,
            bg=T.BG_RAISED,
            fg=T.TEXT,
            font=T.font(T.SIZE_H2, "bold"),
            width=4,
            pady=1,
        )
        label.bind("<Button-1>", lambda e: command())
        return label

    def set_items(
        self,
        items,
        selected_path=None,
        empty_text=None,
        reset_page=False,
        alphabetical=True,
    ):
        self.items = items or []
        self.empty_text = empty_text or _("Nothing here")
        self.selected_path = selected_path
        self.alphabetical = alphabetical
        if reset_page:
            self.page = 0
        self._render()
        self._render_alphabet()

    def select_path(self, path):
        previous = self.selected_path
        self.selected_path = path
        if previous is not None and previous in self.cards:
            self._paint(previous, False)
        if path is not None and path in self.cards:
            self._paint(path, True)

    def _paint(self, path, selected):
        card = self.cards.get(path)
        if not card:
            return
        bg = T.BG_ACTIVE if selected else T.BG_SURFACE
        try:
            for widget in card["paintable"]:
                widget.config(bg=bg)
        except Exception:
            pass  # widget already destroyed by a page change

    def prev_page(self):
        if self.page > 0:
            self.page -= 1
            self._render()

    def next_page(self):
        if self.page < self.total_pages - 1:
            self.page += 1
            self._render()

    # -- the cards ----------------------------------------------------------
    #
    # One page of cards is built once and then refilled in place: a page
    # turn or a tab switch changes their image and text instead of
    # destroying and creating windows. Destroyed windows leave their area
    # to be repainted by the X server, which on some old graphics drivers
    # left stale posters on screen; a label whose image changes is
    # redrawn by Tk itself. It is also less work on a slow processor.

    def _geometry(self):
        return (
            T.GRID_COLS,
            T.GRID_PAGE_SIZE,
            T.POSTER_W,
            T.POSTER_H,
            T.CARD_BADGE_H,
            T.CARD_TITLE_H,
            T.CARD_TITLE_LINES,
        )

    def _ensure_slots(self):
        if self.slots and self._slot_geometry == self._geometry():
            return
        for widget in self.grid_area.winfo_children():
            widget.destroy()
        self.slots = []
        self._slot_geometry = self._geometry()
        for column in range(T.GRID_COLS):
            self.grid_area.grid_columnconfigure(column, weight=1, uniform="poster")
        for index in range(T.GRID_PAGE_SIZE):
            row, column = divmod(index, T.GRID_COLS)
            self.slots.append(self._build_slot(row, column))
        self.empty_label = tk.Label(
            self.grid_area,
            text="",
            bg=T.BG_DEEP,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_H2),
            justify="center",
            anchor="n",
            pady=T.SP_XL * 2,
        )

    def _build_slot(self, row, column):
        card = tk.Frame(self.grid_area, bg=T.BG_DEEP)
        card.grid(row=row, column=column, padx=T.SP_XS, pady=(0, T.SP_XS), sticky="n")
        poster_holder = tk.Frame(card, bg=T.BG_DEEP, width=T.POSTER_W, height=T.POSTER_H)
        poster_holder.pack(padx=T.SP_XS, pady=(T.SP_XS, 0))
        poster_holder.pack_propagate(False)
        poster = tk.Label(
            poster_holder,
            text="",
            bd=0,
            bg=T.BG_DEEP,
            font=T.font(T.SIZE_SMALL),
            wraplength=T.POSTER_W - T.SP_S,
            justify="center",
        )
        poster.pack(fill=tk.BOTH, expand=True)
        # Badge and title live in fixed-height containers so every card is
        # the same height no matter how long the title is.
        badge_holder = tk.Frame(card, bg=T.BG_DEEP, height=T.CARD_BADGE_H)
        badge_holder.pack(fill=tk.X, padx=T.SP_XS)
        badge_holder.pack_propagate(False)
        badge = tk.Label(badge_holder, text="", bg=T.BG_DEEP, font=T.font(T.SIZE_TINY, "bold"))
        badge.pack(fill=tk.BOTH, expand=True)
        title_holder = tk.Frame(card, bg=T.BG_DEEP, height=T.CARD_TITLE_H)
        title_holder.pack(fill=tk.X, padx=T.SP_XS)
        title_holder.pack_propagate(False)
        title = tk.Label(
            title_holder,
            text="",
            bg=T.BG_DEEP,
            font=T.font(T.SIZE_SMALL),
            justify="center",
            anchor="n",
            wraplength=(T.POSTER_W + T.SP_S) if T.CARD_TITLE_LINES > 1 else 0,
        )
        title.pack(fill=tk.BOTH, expand=True)
        slot = {
            "item": None,
            "card": card,
            "poster_holder": poster_holder,
            "poster": poster,
            "badge": badge,
            "title": title,
            "paintable": (card, badge_holder, badge, title_holder, title),
            "tooltip": Tooltip((poster, title), ""),
        }
        for widget in (card, poster_holder, poster, badge_holder, badge, title_holder, title):
            widget.bind("<Button-1>", lambda e, s=slot: self._slot_click(s, self.on_select))
            widget.bind(
                "<Double-Button-1>", lambda e, s=slot: self._slot_click(s, self.on_activate)
            )
        return slot

    def _slot_click(self, slot, callback):
        if slot["item"] is not None:
            callback(slot["item"])

    def _render(self):
        Tooltip.hide_any()
        self.cards = {}
        self._render_generation += 1
        self._ensure_slots()

        total = len(self.items)
        if total == 0:
            self.total_pages = 1
            self.page = 0
            visible = []
        else:
            self.total_pages = int(math.ceil(float(total) / T.GRID_PAGE_SIZE))
            if self.page >= self.total_pages:
                self.page = max(0, self.total_pages - 1)
            start = self.page * T.GRID_PAGE_SIZE
            visible = self.items[start : start + T.GRID_PAGE_SIZE]

        for index, slot in enumerate(self.slots):
            if index < len(visible):
                self._fill_slot(slot, visible[index])
            else:
                self._blank_slot(slot)

        if total == 0:
            self.empty_label.config(text=self.empty_text)
            self.empty_label.place(x=0, y=0, relwidth=1, relheight=1)
            self.empty_label.lift()
        else:
            self.empty_label.place_forget()
        self._update_pager()
        self._highlight_current_letter()

    def _blank_slot(self, slot):
        slot["item"] = None
        slot["tooltip"].text = ""
        slot["poster"].image = None
        slot["poster"].config(image="", text="", bg=T.BG_DEEP)
        slot["badge"].config(text="")
        slot["title"].config(text="")
        for widget in slot["paintable"]:
            widget.config(bg=T.BG_DEEP)

    def _fill_slot(self, slot, item):
        path = item.get("path")
        watched = bool(item.get("watched"))
        bg = T.BG_ACTIVE if path == self.selected_path else T.BG_SURFACE
        slot["item"] = item
        for widget in slot["paintable"]:
            widget.config(bg=bg)

        name = item.get("display_name") or item.get("name", "")
        generation = self._render_generation
        # A poster that is not built yet arrives later without holding up
        # the page; the card shows its title until then.
        photo = self.thumbnails.get(
            item.get("image"),
            T.POSTER_W,
            T.POSTER_H,
            dimmed=watched,
            on_ready=lambda: self._poster_ready(generation, slot, item, watched),
        )
        poster = slot["poster"]
        if photo is not None:
            poster.config(image=photo, text="", bg=T.BG_DEEP)
            poster.image = photo  # Tk does not retain the reference itself
        else:
            fallback_bg = T.BG_RAISED
            if item.get("type") == "dir":
                fallback_bg = "#12303B"
            elif item.get("type") == "back_btn":
                fallback_bg = "#3B2412"
            poster.image = None
            poster.config(
                image="",
                text=truncate(name, 26),
                bg=fallback_bg,
                fg=T.TEXT_DIM if watched else T.TEXT_MUTED,
            )

        badge_text, badge_fg = self._badge_for(item, watched)
        slot["badge"].config(text=badge_text, fg=badge_fg)
        title_text, cut = self._fit_title(name)
        slot["title"].config(text=title_text, fg=T.TEXT_DIM if watched else T.TEXT)
        slot["tooltip"].text = safe_text(name) if cut else ""
        self.cards[path] = slot

    def _poster_ready(self, generation, slot, item, watched):
        """A thumbnail finished building: swap it in if the card still
        shows the same item (not after a page turn or a tab switch)."""
        if generation != self._render_generation or slot["item"] is not item:
            return
        photo = self.thumbnails.get(item.get("image"), T.POSTER_W, T.POSTER_H, dimmed=watched)
        if photo is None:
            return
        try:
            slot["poster"].config(image=photo, text="", bg=T.BG_DEEP)
            slot["poster"].image = photo
        except Exception:
            pass  # the grid was rebuilt for a new screen size

    def _fit_title(self, name):
        """(text, cut): one line cut to the card's width, or the old wrap."""
        if T.CARD_TITLE_LINES > 1:
            text = truncate(safe_text(name), T.CARD_TITLE_CHARS * T.CARD_TITLE_LINES)
            return text, text != safe_text(name)
        return fit_text(name, T.font(T.SIZE_SMALL), T.POSTER_W - 2)

    def _badge_for(self, item, watched):
        # Series show progress as a count rather than a tick, since a
        # part-watched series is the normal state.
        if item.get("type") == "series":
            total = item.get("episode_total") or 0
            seen = item.get("episode_watched") or 0
            if total and seen >= total:
                return "%s %d/%d" % (T.icon("check"), seen, total), T.SUCCESS
            if seen:
                return "%d/%d" % (seen, total), T.WARNING
            return ngettext("{n} episode", "{n} episodes", total).format(n=total), T.TEXT_DIM
        if watched:
            return "{} {}".format(T.icon("check"), _("watched")), T.SUCCESS
        resume = item.get("resume_time", 0) or 0
        if resume >= config.PROGRESS_SEED_THRESHOLD_SEC:
            return format_short_duration(resume), T.WARNING
        if item.get("_badge"):
            return safe_text(item["_badge"]), T.ACCENT
        return " ", T.TEXT_DIM

    def _update_pager(self):
        self.page_label.config(text="%d / %d" % (self.page + 1, self.total_pages))
        first = self.page <= 0
        last = self.page >= self.total_pages - 1
        self.btn_prev.config(
            fg=T.TEXT_DIM if first else T.TEXT, bg=T.BG_SURFACE if first else T.BG_RAISED
        )
        self.btn_next.config(
            fg=T.TEXT_DIM if last else T.TEXT, bg=T.BG_SURFACE if last else T.BG_RAISED
        )
