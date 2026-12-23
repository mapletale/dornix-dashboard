#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A text-mode recipe editor, for editing over SSH.

Run it on the machine that holds the recipes, from anywhere:

    ssh user@dashboard-host
    cd dashboard && python tui_recipes.py

It writes through the same RecipeManager as the desktop app, so the
validation, the atomic writes and the checks that keep a filename inside
the recipes folder are one implementation rather than two that drift.

Everything is reachable by keyboard. Mouse clicks work where the terminal
sends them, which many SSH clients do not, so nothing depends on it.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

import curses
import locale
import os
import sys

from dornix_dashboard import config
from dornix_dashboard.core.recipes import RecipeManager, is_finite
from dornix_dashboard.core.compat import makedirs, print_any_text, to_text

MIN_WIDTH = 76
MIN_HEIGHT = 20

# curses needs the locale set before the first addstr, or wide
# characters (Cyrillic, accents) come out as escape sequences.
locale.setlocale(locale.LC_ALL, "")
ENCODING = locale.getpreferredencoding() or "utf-8"
if ENCODING.lower() in ("ascii", "ansi_x3.4-1968", "us-ascii"):
    # An SSH session with no locale: the terminal almost certainly speaks
    # UTF-8, and ASCII would turn every Cyrillic letter into "?".
    ENCODING = "utf-8"


def out(text):
    """Text as curses wants it."""
    if isinstance(text, bytes):
        return text
    try:
        return text.encode(ENCODING, "replace")
    except Exception:
        return text.encode("utf-8", "replace")


class Palette(object):
    """Colour pairs, with a monochrome fallback.

    A terminal without colour is not unusual over SSH, and it has to stay
    readable rather than merely not crash.
    """

    def __init__(self):
        self.enabled = False
        try:
            if curses.has_colors():
                curses.start_color()
                try:
                    curses.use_default_colors()
                except curses.error:
                    pass
                self.enabled = True
        except curses.error:
            pass

        if not self.enabled:
            self.NORMAL = curses.A_NORMAL
            self.FRAME = curses.A_NORMAL
            self.TITLE = curses.A_BOLD
            self.FIELD = curses.A_UNDERLINE
            self.FOCUS = curses.A_REVERSE
            self.BUTTON = curses.A_BOLD
            self.STATUS = curses.A_REVERSE
            self.HINT = curses.A_DIM
            self.WARN = curses.A_BOLD
            self.SELECT = curses.A_REVERSE
            return

        pairs = (
            (1, curses.COLOR_WHITE, curses.COLOR_BLUE),  # normal
            (2, curses.COLOR_CYAN, curses.COLOR_BLUE),  # frame
            (3, curses.COLOR_YELLOW, curses.COLOR_BLUE),  # title
            (4, curses.COLOR_WHITE, curses.COLOR_BLACK),  # field
            (5, curses.COLOR_BLACK, curses.COLOR_CYAN),  # focused field
            (6, curses.COLOR_BLACK, curses.COLOR_WHITE),  # status bar
            (7, curses.COLOR_CYAN, curses.COLOR_BLUE),  # hint
            (8, curses.COLOR_RED, curses.COLOR_BLUE),  # warning
        )
        for number, foreground, background in pairs:
            try:
                curses.init_pair(number, foreground, background)
            except curses.error:
                pass

        self.NORMAL = curses.color_pair(1)
        self.FRAME = curses.color_pair(2)
        self.TITLE = curses.color_pair(3) | curses.A_BOLD
        self.FIELD = curses.color_pair(4)
        self.FOCUS = curses.color_pair(5) | curses.A_BOLD
        self.BUTTON = curses.color_pair(3) | curses.A_BOLD
        self.STATUS = curses.color_pair(6)
        self.HINT = curses.color_pair(7)
        self.WARN = curses.color_pair(8) | curses.A_BOLD
        self.SELECT = curses.color_pair(5)


class Field(object):
    """One editable line."""

    def __init__(self, y, x, width, value="", numeric=False, label=""):
        self.y = y
        self.x = x
        self.width = width
        self.value = value or ""
        self.numeric = numeric
        self.label = label
        self.cursor = len(self.value)
        self.offset = 0
        # curses hands over a Cyrillic letter as two separate bytes; they
        # are collected here until they decode into one character.
        self._pending = b""

    def hit(self, y, x):
        return y == self.y and self.x <= x < self.x + self.width

    def focus_at(self, x):
        self.cursor = max(0, min(len(self.value), self.offset + (x - self.x)))

    def draw(self, screen, palette, focused):
        # Keep the cursor in view on a field longer than its box.
        if self.cursor < self.offset:
            self.offset = self.cursor
        elif self.cursor >= self.offset + self.width:
            self.offset = self.cursor - self.width + 1

        shown = self.value[self.offset : self.offset + self.width]
        shown = shown + " " * (self.width - len(shown))
        attribute = palette.FOCUS if focused else palette.FIELD
        try:
            screen.addstr(self.y, self.x, out(shown), attribute)
        except curses.error:
            pass

        if focused:
            try:
                screen.move(self.y, self.x + self.cursor - self.offset)
            except curses.error:
                pass

    def key(self, code):
        """Handle a keypress. Returns True when the field consumed it."""
        if 128 <= code <= 255:
            return self._byte(code)
        self._pending = b""
        if code in (curses.KEY_LEFT,):
            self.cursor = max(0, self.cursor - 1)
        elif code in (curses.KEY_RIGHT,):
            self.cursor = min(len(self.value), self.cursor + 1)
        elif code == curses.KEY_HOME:
            self.cursor = 0
        elif code == curses.KEY_END:
            self.cursor = len(self.value)
        elif code in (curses.KEY_BACKSPACE, 127, 8):
            if self.cursor > 0:
                self.value = self.value[: self.cursor - 1] + self.value[self.cursor :]
                self.cursor -= 1
        elif code == curses.KEY_DC:
            if self.cursor < len(self.value):
                self.value = self.value[: self.cursor] + self.value[self.cursor + 1 :]
        elif 32 <= code < 127:
            return self._insert("%c" % code)
        else:
            # Function keys arrive as codes above 255 (KEY_F5 is 269);
            # turning those into characters typed junk into the field.
            return False
        return True

    def _insert(self, character):
        if self.numeric and character not in "0123456789.,":
            return False
        self.value = self.value[: self.cursor] + character + self.value[self.cursor :]
        self.cursor += 1
        return True

    def _byte(self, code):
        """One byte of a multi-byte character (UTF-8 or a local codepage)."""
        self._pending += bytes(bytearray([code]))
        try:
            character = self._pending.decode(ENCODING)
        except (UnicodeDecodeError, LookupError):
            if len(self._pending) >= 4:
                self._pending = b""  # not a character in this encoding
            return True
        self._pending = b""
        self._insert(character)
        return True


class Screen(object):
    """Shared drawing helpers."""

    def __init__(self, screen, palette, manager):
        self.screen = screen
        self.palette = palette
        self.manager = manager

    def size(self):
        height, width = self.screen.getmaxyx()
        return height, width

    def frame(self, top, left, height, width, title="", double=True):
        """A DOS-style box. Double lines for the outer frame."""
        palette = self.palette
        if double:
            corners = ("\u2554", "\u2557", "\u255a", "\u255d")
            horizontal, vertical = "\u2550", "\u2551"
        else:
            corners = ("\u250c", "\u2510", "\u2514", "\u2518")
            horizontal, vertical = "\u2500", "\u2502"

        try:
            self.screen.addstr(
                top, left, out(corners[0] + horizontal * (width - 2) + corners[1]), palette.FRAME
            )
            for row in range(top + 1, top + height - 1):
                self.screen.addstr(row, left, out(vertical), palette.FRAME)
                self.screen.addstr(row, left + 1, out(" " * (width - 2)), palette.NORMAL)
                self.screen.addstr(row, left + width - 1, out(vertical), palette.FRAME)
            self.screen.addstr(
                top + height - 1,
                left,
                out(corners[2] + horizontal * (width - 2) + corners[3]),
                palette.FRAME,
            )
            if title:
                caption = ' {} '.format(title)
                self.screen.addstr(top, left + 2, out(caption), palette.TITLE)
        except curses.error:
            pass

    def status(self, keys):
        """The key bar along the bottom, as DOS had it."""
        height, width = self.size()
        try:
            self.screen.addstr(height - 1, 0, out(" " * (width - 1)), self.palette.STATUS)
            column = 1
            for key, caption in keys:
                text = '{} {}  '.format(key, caption)
                if column + len(text) >= width - 1:
                    break
                self.screen.addstr(height - 1, column, out(text), self.palette.STATUS)
                column += len(text)
        except curses.error:
            pass

    def message(self, title, lines, keys="Press any key"):
        """A centred dialogue box."""
        height, width = self.size()
        body = list(lines)
        box_width = min(
            width - 4, max(len(title) + 6, max(len(line) for line in body) + 6, len(keys) + 6)
        )
        box_height = len(body) + 4
        top = max(0, (height - box_height) // 2)
        left = max(0, (width - box_width) // 2)

        self.frame(top, left, box_height, box_width, title)
        for index, line in enumerate(body):
            try:
                self.screen.addstr(top + 1 + index, left + 3, out(line), self.palette.NORMAL)
            except curses.error:
                pass
        try:
            self.screen.addstr(top + box_height - 2, left + 3, out(keys), self.palette.HINT)
        except curses.error:
            pass
        self.screen.refresh()

    def confirm(self, title, lines):
        """Ask a yes or no question. Returns True for yes."""
        self.message(title, lines, "Y = yes    N = no    Esc = no")
        while True:
            code = self.screen.getch()
            if code in (ord("y"), ord("Y")):
                return True
            if code in (ord("n"), ord("N"), 27):
                return False


class RecipeList(Screen):
    """The opening screen: which recipe to work on."""

    def __init__(self, screen, palette, manager):
        Screen.__init__(self, screen, palette, manager)
        self.index = 0
        self.top = 0

    def run(self):
        while True:
            self.manager.refresh_list()
            if self.index >= self.manager.get_count():
                self.index = max(0, self.manager.get_count() - 1)

            self.draw()
            code = self.screen.getch()

            if code == curses.KEY_RESIZE:
                continue
            if code in (curses.KEY_UP, ord("k")):
                self.index = max(0, self.index - 1)
            elif code in (curses.KEY_DOWN, ord("j")):
                self.index = min(max(0, self.manager.get_count() - 1), self.index + 1)
            elif code == curses.KEY_NPAGE:
                self.index = min(max(0, self.manager.get_count() - 1), self.index + 10)
            elif code == curses.KEY_PPAGE:
                self.index = max(0, self.index - 10)
            elif code in (curses.KEY_ENTER, 10, 13, curses.KEY_F2):
                self.edit()
            elif code in (curses.KEY_F3, ord("n"), ord("N")):
                self.create()
            elif code in (curses.KEY_F8, curses.KEY_DC):
                self.delete()
            elif code == curses.KEY_MOUSE:
                self.click()
            elif code in (curses.KEY_F10, ord("q"), ord("Q"), 27):
                if self.confirm("Quit", ["Leave the recipe editor?"]):
                    return

    def draw(self):
        height, width = self.size()
        self.screen.erase()
        try:
            # An int is accepted by every curses build; some reject str.
            self.screen.bkgd(ord(" "), self.palette.NORMAL)
        except (curses.error, TypeError):
            pass

        self.frame(
            0, 0, height - 1, width, 'Recipes  -  {}'.format(to_text(os.path.basename(self.manager.folder)))
        )

        rows = height - 5
        if self.index < self.top:
            self.top = self.index
        elif self.index >= self.top + rows:
            self.top = self.index - rows + 1

        if not self.manager.get_count():
            try:
                self.screen.addstr(2, 3, out("No recipes here yet."), self.palette.NORMAL)
                self.screen.addstr(3, 3, out("Press F3 to write the first one."), self.palette.HINT)
            except curses.error:
                pass
        else:
            titles = self.manager.get_titles()
            for offset in range(min(rows, len(titles) - self.top)):
                position = self.top + offset
                selected = position == self.index
                text = " %-3d %s" % (position + 1, to_text(titles[position]))
                text = text[: width - 6].ljust(width - 6)
                try:
                    self.screen.addstr(
                        2 + offset,
                        2,
                        out(text),
                        self.palette.SELECT if selected else self.palette.NORMAL,
                    )
                except curses.error:
                    pass

        self.status([("Enter", "Edit"), ("F3", "New"), ("F8", "Delete"), ("F10", "Quit")])
        self.screen.refresh()

    def click(self):
        try:
            _id, _x, y, _z, _state = curses.getmouse()
        except curses.error:
            return
        row = y - 2
        if row >= 0 and self.top + row < self.manager.get_count():
            was = self.index
            self.index = self.top + row
            if was == self.index:
                # A second click on the same line opens it, which is what
                # a double click amounts to without relying on timing.
                self.edit()

    def create(self):
        form = RecipeForm(self.screen, self.palette, self.manager)
        saved = form.run(None, None)
        if saved:
            self.manager.refresh_list()
            self.index = self.manager.index_of(saved)

    def edit(self):
        if not self.manager.get_count():
            return
        filename = self.manager.files[self.index]
        recipe = self.manager.get_recipe(self.index)

        if recipe.get("error"):
            self.message(
                "Cannot open",
                [
                    to_text(recipe["error"]).split("\n")[-1][:60],
                    "",
                    "Fix the file by hand, or delete it.",
                ],
            )
            self.screen.getch()
            return

        form = RecipeForm(self.screen, self.palette, self.manager)
        saved = form.run(recipe, filename)
        if saved:
            self.manager.refresh_list()
            self.index = self.manager.index_of(saved)

    def delete(self):
        if not self.manager.get_count():
            return
        filename = self.manager.files[self.index]
        title = self.manager.get_titles()[self.index]
        if not self.confirm(
            "Delete",
            ["Delete this recipe?", "", '  {}'.format(to_text(title)[:50]), "", "This cannot be undone."],
        ):
            return
        ok, error = self.manager.delete(filename)
        if not ok:
            self.message("Could not delete", [error or ""])
            self.screen.getch()
            return
        self.index = max(0, self.index - 1)


class RecipeForm(Screen):
    """The editing form."""

    def __init__(self, screen, palette, manager):
        Screen.__init__(self, screen, palette, manager)
        self.fields = []
        self.focus = 0
        self.scroll = 0
        self.filename = None
        # Parts of the recipe this form does not show, saved back unchanged.
        self.kept = {}
        self.loaded_at = None
        self.ingredients = []
        self.steps = []
        self.dirty = False

    # -- building ----------------------------------------------------------

    def run(self, recipe, filename):
        """Edit until saved or abandoned. Returns the filename or None."""
        height, width = self.size()
        if width < MIN_WIDTH or height < MIN_HEIGHT:
            self.message(
                "Window too small",
                [
                    "This needs at least %d columns by %d rows." % (MIN_WIDTH, MIN_HEIGHT),
                    "This one is %d by %d." % (width, height),
                    "",
                    "Resize the window and try again.",
                ],
            )
            self.screen.getch()
            return None

        self.filename = filename
        self.loaded_at = self._file_time(filename)
        self.kept = dict(recipe or {})
        self._load(recipe)

        while True:
            self.draw()
            code = self.screen.getch()

            if code == curses.KEY_RESIZE:
                # Lay the fields out again for the new width, keeping
                # what has been typed.
                self._harvest()
                self._rebuild_fields()
                self.focus = min(self.focus, len(self.fields) - 1)
                continue
            if code == curses.KEY_F2:
                saved = self.save()
                if saved:
                    return saved
                continue
            if code in (curses.KEY_F10, 27):
                if not self.dirty or self.confirm("Discard", ["Abandon the changes?"]):
                    return None
                continue
            if code == curses.KEY_F5:
                self._add_ingredient()
                continue
            if code == curses.KEY_F6:
                self._add_step()
                continue
            if code == curses.KEY_F8:
                self._remove_focused()
                continue
            if code == curses.KEY_MOUSE:
                self._click()
                continue
            if code in (9, curses.KEY_DOWN, curses.KEY_ENTER, 10, 13):
                self.focus = (self.focus + 1) % len(self.fields)
                continue
            if code in (curses.KEY_BTAB, curses.KEY_UP):
                self.focus = (self.focus - 1) % len(self.fields)
                continue

            if self.fields and self.fields[self.focus].key(code):
                self.dirty = True

    def _file_time(self, filename):
        if not filename:
            return None
        path = os.path.join(self.manager.folder, filename)
        try:
            return os.path.getmtime(path)
        except EnvironmentError:
            return None

    def _load(self, recipe):
        recipe = recipe or {}
        self.ingredients = []
        self.steps = []

        for entry in recipe.get("ingredients") or []:
            amount = entry.get("amount")
            if amount is None:
                shown = ""
            elif float(amount) == int(amount):
                shown = "%d" % int(amount)
            else:
                shown = '{}'.format(amount)
            self.ingredients.append([shown, entry.get("unit") or "", entry.get("name") or ""])
        for step in recipe.get("steps") or []:
            self.steps.append(step)

        # An empty form gives no hint that rows can be added.
        while len(self.ingredients) < 3:
            self.ingredients.append(["", "", ""])
        while len(self.steps) < 2:
            self.steps.append("")

        self.header = {
            "title": recipe.get("title") or "",
            "time": recipe.get("time") or "",
            "serves": recipe.get("serves") or "",
            "source": recipe.get("source") or "",
            "tags": ", ".join(recipe.get("tags") or []),
            "notes": recipe.get("notes") or "",
        }
        self.dirty = False
        self._rebuild_fields()
        self.focus = 0

    def _rebuild_fields(self):
        """Lay the fields out. Rebuilt whenever a row is added or removed."""
        _height, width = self.size()
        inner = width - 6
        self.fields = []

        row = 2
        self.fields.append(Field(row, 12, inner - 12, self.header["title"], label="Title"))
        row += 1
        self.fields.append(Field(row, 12, 20, self.header["time"], label="Time"))
        self.fields.append(Field(row, 46, 10, self.header["serves"], numeric=False, label="Serves"))
        row += 1
        self.fields.append(Field(row, 12, 20, self.header["source"], label="Source"))
        self.fields.append(Field(row, 46, inner - 46, self.header["tags"], label="Tags"))

        row += 2
        self.ingredient_start = len(self.fields)
        self.ingredient_row0 = row
        for entry in self.ingredients:
            self.fields.append(Field(row, 4, 8, entry[0], numeric=True, label="amount"))
            self.fields.append(Field(row, 13, 8, entry[1], label="unit"))
            self.fields.append(Field(row, 22, inner - 22, entry[2], label="name"))
            row += 1

        row += 1
        self.step_start = len(self.fields)
        self.step_row0 = row
        for step in self.steps:
            self.fields.append(Field(row, 7, inner - 7, step, label="step"))
            row += 1

        row += 1
        self.notes_index = len(self.fields)
        self.notes_row = row
        self.fields.append(Field(row, 4, inner - 4, self.header["notes"], label="Notes"))
        self.content_height = row + 2

    def _harvest(self):
        """Copy what is on screen back into the lists."""
        self.header["title"] = self.fields[0].value
        self.header["time"] = self.fields[1].value
        self.header["serves"] = self.fields[2].value
        self.header["source"] = self.fields[3].value
        self.header["tags"] = self.fields[4].value

        for index in range(len(self.ingredients)):
            base = self.ingredient_start + index * 3
            self.ingredients[index] = [
                self.fields[base].value,
                self.fields[base + 1].value,
                self.fields[base + 2].value,
            ]
        for index in range(len(self.steps)):
            self.steps[index] = self.fields[self.step_start + index].value

        self.header["notes"] = self.fields[self.notes_index].value

    # -- rows --------------------------------------------------------------

    def _add_ingredient(self):
        self._harvest()
        self.ingredients.append(["", "", ""])
        self._rebuild_fields()
        self.focus = self.ingredient_start + (len(self.ingredients) - 1) * 3
        self.dirty = True

    def _add_step(self):
        self._harvest()
        self.steps.append("")
        self._rebuild_fields()
        self.focus = self.step_start + len(self.steps) - 1
        self.dirty = True

    def _remove_focused(self):
        """Remove whichever row the cursor is in."""
        self._harvest()

        if self.ingredient_start <= self.focus < self.step_start:
            index = (self.focus - self.ingredient_start) // 3
            if len(self.ingredients) > 1:
                del self.ingredients[index]
                self.dirty = True
        elif self.step_start <= self.focus < self.notes_index:
            index = self.focus - self.step_start
            if len(self.steps) > 1:
                del self.steps[index]
                self.dirty = True
        else:
            return

        self._rebuild_fields()
        self.focus = min(self.focus, len(self.fields) - 1)

    # -- drawing -----------------------------------------------------------

    def draw(self):
        height, width = self.size()
        self.screen.erase()
        try:
            # An int is accepted by every curses build; some reject str.
            self.screen.bkgd(ord(" "), self.palette.NORMAL)
        except (curses.error, TypeError):
            pass

        caption = "Edit recipe" if self.filename else "New recipe"
        if self.dirty:
            caption += "  *"
        self.frame(0, 0, height - 1, width, caption)

        visible = height - 3
        focused = self.fields[self.focus] if self.fields else None
        if focused:
            if focused.y - self.scroll < 2:
                self.scroll = focused.y - 2
            elif focused.y - self.scroll > visible - 1:
                self.scroll = focused.y - visible + 1
        self.scroll = max(0, self.scroll)

        self._label(2, 4, "Title")
        self._label(3, 4, "Time")
        self._label(3, 38, "Serves")
        self._label(4, 4, "Source")
        self._label(4, 38, "Tags")

        self._heading(
            self.ingredient_row0 - 1,
            "Ingredients",
            "amount / unit / name   leave the amount empty for \u201cto taste\u201d",
        )
        self._heading(self.step_row0 - 1, "Method", "")
        for index in range(len(self.steps)):
            self._label(self.step_row0 + index, 4, "%d." % (index + 1))
        self._heading(self.notes_row - 1, "Notes", "")

        for index, field in enumerate(self.fields):
            screen_y = field.y - self.scroll
            if 1 <= screen_y < height - 2:
                shifted = Field(
                    screen_y, field.x, field.width, field.value, field.numeric, field.label
                )
                shifted.cursor = field.cursor
                shifted.offset = field.offset
                shifted.draw(self.screen, self.palette, index == self.focus)
                field.offset = shifted.offset

        self.status(
            [
                ("F2", "Save"),
                ("F5", "+Ingredient"),
                ("F6", "+Step"),
                ("F8", "Remove row"),
                ("Tab", "Next"),
                ("F10", "Cancel"),
            ]
        )
        self.screen.refresh()

    def _label(self, y, x, text):
        screen_y = y - self.scroll
        if not (1 <= screen_y < self.size()[0] - 2):
            return
        try:
            self.screen.addstr(screen_y, x, out(text), self.palette.NORMAL)
        except curses.error:
            pass

    def _heading(self, y, text, hint):
        screen_y = y - self.scroll
        height, width = self.size()
        if not (1 <= screen_y < height - 2):
            return
        try:
            self.screen.addstr(screen_y, 3, out('─ {} '.format(text)), self.palette.TITLE)
            if hint:
                column = 6 + len(text)
                if column + len(hint) < width - 3:
                    self.screen.addstr(screen_y, column, out(hint), self.palette.HINT)
        except curses.error:
            pass

    def _click(self):
        try:
            _id, x, y, _z, _state = curses.getmouse()
        except curses.error:
            return
        target = y + self.scroll
        for index, field in enumerate(self.fields):
            if field.hit(target, x):
                self.focus = index
                field.focus_at(x)
                return

    # -- saving ------------------------------------------------------------

    def collect(self):
        """Build a recipe from the fields. Returns (recipe, error)."""
        self._harvest()

        title = self.header["title"].strip()
        if not title:
            return None, "A recipe needs a title."

        ingredients = []
        for index, (amount_text, unit, name) in enumerate(self.ingredients, 1):
            amount_text = amount_text.strip().replace(",", ".")
            name = name.strip()
            unit = unit.strip()

            if not amount_text and not name:
                continue

            amount = None
            if amount_text:
                try:
                    amount = float(amount_text)
                    if not is_finite(amount):
                        raise ValueError(amount_text)
                except ValueError:
                    return None, ("Ingredient %d: %s is not a number." % (index, amount_text))
            if not name:
                return None, "Ingredient %d has an amount but no name." % index

            ingredients.append({"amount": amount, "unit": unit or None, "name": name})

        steps = [step.strip() for step in self.steps if step.strip()]
        tags = [tag.strip() for tag in self.header["tags"].split(",")]

        return {
            "title": title,
            "time": self.header["time"].strip() or None,
            "prep": self.kept.get("prep"),
            "cook": self.kept.get("cook"),
            "serves": self.header["serves"].strip() or None,
            "source": self.header["source"].strip() or None,
            "tags": [tag for tag in tags if tag],
            "ingredients": ingredients,
            "steps": steps,
            "notes": self.header["notes"].strip(),
        }, None

    def save(self):
        recipe, error = self.collect()
        if error:
            self.message("Not saved", [error], "Press any key")
            self.screen.getch()
            return None

        # The kitchen screen may have written the same file since this was
        # opened. Saving over it silently would lose that change.
        if self.filename and self.loaded_at is not None:
            current = self._file_time(self.filename)
            if current is not None and current > self.loaded_at + 0.5:
                if not self.confirm(
                    "Changed on disk",
                    [
                        "This recipe was modified elsewhere",
                        "since you opened it.",
                        "",
                        "Overwrite those changes?",
                    ],
                ):
                    return None

        # Reload first: working from a stale list would let two recipes
        # end up with one filename.
        self.manager.refresh_list()
        filename, error = self.manager.save(recipe, self.filename)
        if error:
            self.message("Not saved", [error], "Press any key")
            self.screen.getch()
            return None

        self.dirty = False
        return filename


def _main(screen):
    curses.curs_set(1)
    try:
        curses.mousemask(curses.ALL_MOUSE_EVENTS)
    except curses.error:
        # No mouse from this terminal. Everything has a key as well, so
        # this is worth noting and not worth stopping for.
        pass
    screen.keypad(1)

    palette = Palette()
    manager = RecipeManager()

    height, width = screen.getmaxyx()
    if width < MIN_WIDTH or height < MIN_HEIGHT:
        screen.addstr(
            0,
            0,
            out(
                "This needs at least %d by %d; "
                "the window is %d by %d." % (MIN_WIDTH, MIN_HEIGHT, width, height)
            ),
        )
        screen.addstr(2, 0, out("Resize and run it again. Press any key."))
        screen.getch()
        return

    RecipeList(screen, palette, manager).run()


def main():
    try:
        makedirs(config.RECIPES_DIR)
    except EnvironmentError as exc:
        print_any_text()
        print('Cannot use {}: {}'.format(config.RECIPES_DIR, exc))
        return 1
    curses.wrapper(_main)
    return 0


if __name__ == "__main__":
    sys.exit(main())
