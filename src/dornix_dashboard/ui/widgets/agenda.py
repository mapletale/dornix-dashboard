"""Calendar column for the news screen: the coming events, by day."""

from __future__ import annotations

import datetime
import tkinter as tk
import tkinter.font as tkfont

from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _, format_short_date, ngettext
from dornix_dashboard.ui.components import SectionTitle, safe_text

ONE_DAY = datetime.timedelta(days=1)
# Events further away than this are not spread over every day they span.
MAX_SPAN_DAYS = 31


def day_heading(day: datetime.date, today: datetime.date) -> str:
    if day == today:
        return _("Today")
    if day == today + ONE_DAY:
        return _("Tomorrow")
    return format_short_date(day)


def _last_day(event) -> datetime.date:
    """The last date an event occupies; an end at midnight belongs to the day before."""
    last = event["end"].date()
    if event["end"].time() == datetime.time(0, 0) and event["end"] > event["start"]:
        last -= ONE_DAY
    return max(last, event["start"].date())


def event_time(event: dict, day: datetime.date) -> str:
    """What the time column shows for `event` on `day`."""
    if event["all_day"]:
        return _("all day")
    if event["start"].date() == day:
        return event["start"].strftime("%H:%M")
    if _last_day(event) == day:
        return _("until {time}").format(time=event["end"].strftime("%H:%M"))
    return _("all day")


def group_by_day(events, today):
    """[(date, [events])] from today on.

    An all-day event is listed on each of its days. A timed event is
    listed on the day it starts (or today, while it is still going on);
    one that lasts a day or more is also listed on the days it covers,
    while a late film night that ends at 1 am is not repeated tomorrow.
    """
    days: dict = {}
    for event in events:
        first = max(event["start"].date(), today)
        if event["all_day"] or event["end"] - event["start"] >= ONE_DAY:
            last = _last_day(event)
        else:
            last = first
        last = max(first, min(last, first + datetime.timedelta(days=MAX_SPAN_DAYS)))
        day = first
        while day <= last:
            days.setdefault(day, []).append(event)
            day += ONE_DAY
    for items in days.values():
        # All-day entries first, then by time.
        items.sort(key=lambda e: (not e["all_day"], e["start"], e["title"]))
    return sorted(days.items())


def fit_text(text: str, font, pixels: int) -> str:
    """`text` cut with an ellipsis so it is at most `pixels` wide."""
    text = safe_text(text)
    if pixels <= 0 or font.measure(text) <= pixels:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if font.measure(text[:middle].rstrip() + "…") <= pixels:
            low = middle
        else:
            high = middle - 1
    return text[:low].rstrip() + "…"


class Agenda(tk.Frame):
    def __init__(self, parent, worker, **kwargs):
        tk.Frame.__init__(self, parent, bg=T.BG_SURFACE, **kwargs)
        self.worker = worker
        self._shown = None
        self._size = None
        self._fonts = {
            "day": tkfont.Font(font=T.font(T.SIZE_SMALL, "bold")),
            "time": tkfont.Font(font=T.font(T.SIZE_SMALL, "bold", T.FAMILY_MONO)),
            "title": tkfont.Font(font=T.font(T.SIZE_SMALL)),
        }
        SectionTitle(self, _("Calendar")).pack(anchor="w", padx=T.SP_M, pady=(T.SP_S, 0))
        self.body = tk.Frame(self, bg=T.BG_SURFACE)
        self.body.pack(fill=tk.BOTH, expand=True, padx=T.SP_M, pady=(0, T.SP_S))
        self.body.bind("<Configure>", self._on_resize)
        self._tick()

    def _tick(self):
        today = datetime.date.today()
        signature = (
            self.worker.updated_at,
            bool(self.worker.error),
            today,
            datetime.datetime.now().strftime("%H"),
        )
        if signature != self._shown:
            self._shown = signature
            self.render()
        self.after(30000, self._tick)

    def _on_resize(self, event):
        size = (event.width, event.height)
        if size != self._size and event.width > 1 and event.height > 1:
            self._size = size
            self.render()

    def _message(self, text):
        tk.Label(
            self.body, text=text, bg=T.BG_SURFACE, fg=T.TEXT_DIM, font=T.font(T.SIZE_SMALL)
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=T.SP_S)

    def render(self):
        for widget in self.body.winfo_children():
            widget.destroy()
        today = datetime.date.today()
        events = self.worker.upcoming()
        if not events:
            text = _("Nothing planned") if self.worker.updated_at else _("Loading...")
            if self.worker.error and not self.worker.updated_at:
                text = _("Calendar unavailable")
            self._message(text)
            return

        groups = group_by_day(events, today)
        time_font, title_font = self._fonts["time"], self._fonts["title"]
        labels = [event_time(e, day) for day, items in groups for e in items]
        time_width = max(time_font.measure(text) for text in labels) + T.SP_S
        width = self._size[0] if self._size else int(T.CONTENT_W * 0.3)
        height = self._size[1] if self._size else int(T.CONTENT_H * 0.6)
        title_width = max(40, width - time_width - T.SP_XS)
        heading_height = self._fonts["day"].metrics("linespace") + T.SP_S
        row_height = title_font.metrics("linespace")
        self.body.grid_columnconfigure(0, minsize=time_width)
        self.body.grid_columnconfigure(1, weight=1)

        row = used = shown = 0
        total = sum(len(items) for _day, items in groups)
        more_height = row_height
        for day, items in groups:
            # A day heading only with at least one of its events under it.
            if used + heading_height + row_height + more_height > height and shown:
                break
            tk.Label(
                self.body,
                text=day_heading(day, today),
                bg=T.BG_SURFACE,
                fg=T.ACCENT if day == today else T.TEXT_MUTED,
                font=self._fonts["day"],
            ).grid(row=row, column=0, columnspan=2, sticky="w", pady=(T.SP_S, 0))
            row += 1
            used += heading_height
            for event in items:
                left = total - shown
                reserve = more_height if left > 1 else 0
                if used + row_height + reserve > height and shown:
                    break
                tk.Label(
                    self.body,
                    text=event_time(event, day),
                    bg=T.BG_SURFACE,
                    fg=T.GOLD,
                    font=time_font,
                    anchor="w",
                ).grid(row=row, column=0, sticky="nw")
                tk.Label(
                    self.body,
                    text=fit_text(event["title"] or _("(no title)"), title_font, title_width),
                    bg=T.BG_SURFACE,
                    fg=T.TEXT,
                    font=title_font,
                    anchor="w",
                ).grid(row=row, column=1, sticky="w")
                row += 1
                used += row_height
                shown += 1
            else:
                continue
            break
        hidden = total - shown
        if hidden > 0:
            tk.Label(
                self.body,
                text=ngettext("{n} more event", "{n} more events", hidden).format(n=hidden),
                bg=T.BG_SURFACE,
                fg=T.TEXT_DIM,
                font=title_font,
            ).grid(row=row, column=0, columnspan=2, sticky="w")
