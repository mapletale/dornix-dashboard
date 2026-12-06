"""News feed.

No heading: this is the screen the app opens on, and a column of headlines
needs no label to explain itself. That space goes to headlines instead.
"""

import tkinter as tk

from dornix_dashboard import config
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _
from dornix_dashboard.ui.components import ScrollableFrame, safe_text


def share_quota(groups, capacity):
    """Take items from each group in turn until the capacity is used.

    Round-robin rather than an arithmetic split: an equal share only works
    when every feed has enough to give, and a feed that returned two
    headlines should not leave its unused portion empty while another feed
    has plenty waiting. Taking one at a time from each hands the leftovers
    back automatically.

    Returns a flat list, interleaved so the feeds alternate down the
    column rather than appearing in blocks.
    """
    if capacity <= 0 or not groups:
        return []

    remaining = [list(group) for group in groups if group]
    taken = []

    while remaining and len(taken) < capacity:
        for group in list(remaining):
            if len(taken) >= capacity:
                break
            taken.append(group.pop(0))
            if not group:
                remaining.remove(group)

    return taken


class HomeView(tk.Frame):
    def __init__(self, parent, news_service, weather=None, agenda=None, **kwargs):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, **kwargs)
        self.news = news_service
        self.weather = weather
        # A widget factory for the calendar column (py3 calendar plugin),
        # or None.
        self.agenda_factory = agenda
        self._signature = None
        self._build()
        self._tick()

    def _build(self):
        if (
            self.weather is not None
            and getattr(self.weather, "enabled", False)
            and getattr(config, "HOME_SHOW_FORECAST", True)
        ):
            from dornix_dashboard.ui.widgets.forecast import ForecastStrip

            ForecastStrip(self, self.weather, bg=T.BG_SURFACE).pack(
                fill=tk.X, padx=T.SP_M, pady=(T.SP_S, 0)
            )
        body = tk.Frame(self, bg=T.BG_DEEP)
        body.pack(fill=tk.BOTH, expand=True)
        if self.agenda_factory is not None:
            width = max(220, int(T.CONTENT_W * 0.34))
            column = tk.Frame(body, bg=T.BG_SURFACE, width=width)
            column.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, T.SP_M), pady=T.SP_S)
            column.pack_propagate(False)
            self.agenda_factory(column).pack(fill=tk.BOTH, expand=True)
        self.scroller = ScrollableFrame(body, bg=T.BG_DEEP)
        self.scroller.pack(fill=tk.BOTH, expand=True, padx=T.SP_M, pady=T.SP_S)

    def refresh(self):
        self._signature = None
        self._render(self._visible_items())

    def _visible_items(self):
        """Headlines that will fit, shared evenly between the feeds."""
        groups = getattr(self.news, "by_source", None)
        flat = getattr(self.news, "items", []) or []

        if not config.NEWS_FILL_AVAILABLE_SPACE or not groups:
            return flat

        capacity = self._row_capacity()
        return share_quota(groups, capacity) or flat

    def _row_capacity(self):
        """How many rows fit in the column as it is right now.

        Measured from the widget rather than the theme so it stays correct
        on any screen, and after a resize.
        """
        height = self.winfo_height()
        if height <= 1:
            height = T.CONTENT_H

        padding = max(1, int(config.NEWS_ROW_PADDING * T.SCALE))
        # A rough line height for the news font; exact metrics would need
        # a font object and the estimate is close enough to fill a column.
        row_height = int(T.SIZE_NEWS * 1.35) + padding * 2
        usable = height - T.SP_S * 2
        return max(1, usable // max(1, row_height))

    def _tick(self):
        try:
            # Only rebuild when the content or the available space
            # actually changed; redrawing dozens of rows every few seconds
            # is wasted work.
            if not self.winfo_ismapped():
                # Hidden behind another screen: nothing to redraw.
                self.after(T.TICK_INFO_MS, self._tick)
                return
            visible = self._visible_items()
            # The whole list and the error line: comparing only the count
            # and the first headline missed most updates, and an error
            # that appeared or cleared was never redrawn at all.
            signature = (
                tuple(visible),
                getattr(self.news, "error", None),
                self._row_capacity(),
                self.winfo_width(),
            )
            if signature != self._signature:
                self._signature = signature
                self._render(visible)
        except Exception:
            pass
        self.after(T.TICK_INFO_MS, self._tick)

    def _render(self, items):
        for widget in self.scroller.inner.winfo_children():
            widget.destroy()

        error = getattr(self.news, "error", None)
        if error:
            tk.Label(
                self.scroller.inner,
                text=safe_text(error),
                bg=T.BG_DEEP,
                fg=T.DANGER,
                font=T.font(T.SIZE_TINY),
            ).pack(anchor="w", pady=(0, T.SP_XS))

        if not items:
            tk.Label(
                self.scroller.inner,
                text=_("No headlines yet") if config.NEWS_ENABLED else _("News are turned off"),
                bg=T.BG_DEEP,
                fg=T.TEXT_DIM,
                font=T.font(T.SIZE_NEWS),
            ).pack(anchor="w", pady=T.SP_M)
            return

        padding = max(1, int(config.NEWS_ROW_PADDING * T.SCALE))
        # A fixed-width source label keeps the headlines aligned; ragged
        # starts make a long column harder to scan.
        source_width = 6 if config.NEWS_SHOW_SOURCE else 0
        wrap = self._wrap_length(source_width)

        for index, (source, title) in enumerate(items):
            # Alternating backgrounds separate rows without spending any
            # vertical space on gaps or rules.
            background = T.BG_SURFACE if index % 2 else T.BG_DEEP

            row = tk.Frame(self.scroller.inner, bg=background)
            row.pack(fill=tk.X)

            if config.NEWS_SHOW_SOURCE:
                tk.Label(
                    row,
                    text=safe_text(source),
                    bg=background,
                    fg=T.ACCENT_DIM,
                    font=T.font(T.SIZE_NEWS_SOURCE, "bold"),
                    width=source_width,
                    anchor="w",
                ).pack(side=tk.LEFT, padx=(T.SP_S, T.SP_XS), pady=padding)

            label = tk.Label(
                row,
                text=safe_text(title),
                bg=background,
                fg=T.TEXT,
                font=T.font(T.SIZE_NEWS),
                anchor="w",
                justify="left",
            )
            if config.NEWS_WRAP_LONG_TITLES:
                label.config(wraplength=wrap)
            label.pack(side=tk.LEFT, fill=tk.X, expand=True, pady=padding, padx=(0, T.SP_S))

    def _wrap_length(self, source_width):
        """Width available to a headline.

        winfo_width returns zero until the frame has been mapped, so the
        theme's content width stands in until then.
        """
        width = self.winfo_width()
        if width <= 1:
            width = T.CONTENT_W
        source_px = int(source_width * T.SIZE_NEWS_SOURCE * 0.75)
        return max(200, width - source_px - T.SP_M * 4)
