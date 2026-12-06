"""The shopping list.

A plain list of lines, each one ticked off or not, kept in
DATA_DIR/shopping.json. Lines come from a recipe ("add what is missing")
or are typed in. The same line is not added twice: adding "milk" again
when it is already on the list only un-ticks it.
"""

from __future__ import annotations

import threading
import time

from dornix_dashboard.core import state
from dornix_dashboard.core.text import to_text
from dornix_dashboard.core.utils import get_logger

log = get_logger("Shopping")

STATE_FILE = "shopping.json"
MAX_ITEMS = 300
MAX_TEXT = 120


def _key(text: str) -> str:
    return " ".join(to_text(text).split()).casefold()


class ShoppingList:
    def __init__(self, persist: bool = True):
        self.persist = persist
        self._lock = threading.Lock()
        self._listeners = []
        self.items: list[dict] = []
        if persist:
            self._load()

    # -- listeners -----------------------------------------------------------

    def add_listener(self, callback) -> None:
        """callback() after every change, on the thread that made it."""
        if callback not in self._listeners:
            self._listeners.append(callback)

    def _changed(self) -> None:
        if self.persist:
            with self._lock:
                data = [dict(item) for item in self.items]
            state.save(STATE_FILE, {"items": data})
        for callback in list(self._listeners):
            try:
                callback()
            except Exception:
                log.exception("Shopping list listener raised")

    # -- editing ----------------------------------------------------------------

    def add(self, text: str, source: str = "") -> bool:
        """Add one line. Returns True if the list changed."""
        if not self._add(text, source):
            return False
        self._changed()
        return True

    def add_many(self, lines, source: str = "") -> int:
        """Add several lines; returns how many were new or un-ticked."""
        changed = sum(1 for line in lines if self._add(line, source))
        if changed:
            self._changed()
        return changed

    def _add(self, text: str, source: str) -> bool:
        text = " ".join(to_text(text).split())[:MAX_TEXT]
        if not text:
            return False
        key = _key(text)
        with self._lock:
            for item in self.items:
                if _key(item["text"]) == key:
                    if not item["done"]:
                        return False
                    item["done"] = False
                    return True
            if len(self.items) >= MAX_ITEMS:
                log.warning("Shopping list is full (%d lines)", MAX_ITEMS)
                return False
            self.items.append(
                {"text": text, "done": False, "source": to_text(source), "added": time.time()}
            )
        return True

    def toggle(self, index: int) -> None:
        with self._lock:
            if not 0 <= index < len(self.items):
                return
            self.items[index]["done"] = not self.items[index]["done"]
        self._changed()

    def remove(self, index: int) -> None:
        with self._lock:
            if not 0 <= index < len(self.items):
                return
            del self.items[index]
        self._changed()

    def clear_done(self) -> int:
        with self._lock:
            before = len(self.items)
            self.items = [item for item in self.items if not item["done"]]
            removed = before - len(self.items)
        if removed:
            self._changed()
        return removed

    def clear(self) -> None:
        with self._lock:
            if not self.items:
                return
            self.items = []
        self._changed()

    # -- reading ------------------------------------------------------------------

    def get_items(self) -> list[dict]:
        """Open lines first, in the order they were added, then ticked ones."""
        with self._lock:
            items = [dict(item, index=index) for index, item in enumerate(self.items)]
        return [i for i in items if not i["done"]] + [i for i in items if i["done"]]

    def count_open(self) -> int:
        with self._lock:
            return sum(1 for item in self.items if not item["done"])

    def as_text(self) -> str:
        """The open lines, one per line - for copying elsewhere."""
        return "\n".join(item["text"] for item in self.get_items() if not item["done"])

    def _load(self) -> None:
        data = state.load(STATE_FILE, {}) or {}
        items = data.get("items") if isinstance(data, dict) else None
        for entry in items or []:
            if not isinstance(entry, dict):
                continue
            text = " ".join(to_text(entry.get("text")).split())[:MAX_TEXT]
            if text:
                self.items.append(
                    {
                        "text": text,
                        "done": bool(entry.get("done")),
                        "source": to_text(entry.get("source")),
                        "added": entry.get("added") or 0,
                    }
                )
        self.items = self.items[:MAX_ITEMS]
