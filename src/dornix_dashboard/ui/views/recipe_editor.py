# -*- coding: utf-8 -*-
"""Recipe editor.

JSON is precise but hostile to write by hand: one missing comma
invalidates the file. This is the other half of that trade — the format
stays strict, and nobody has to type a brace.

An ingredient is three fields rather than one line, because that is what
the format stores. Leaving the amount empty is how "salt to taste" is
written, and such an ingredient is left alone when a batch is scaled.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk

from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _
from dornix_dashboard.core.recipes import is_finite
from dornix_dashboard.core.utils import get_logger
from dornix_dashboard.ui.components import Button, ScrollableFrame, SectionTitle, bind_tap, safe_text

log = get_logger("RecipeEditor")


def _entry(parent, width=None):
    widget = tk.Entry(
        parent,
        bg=T.BG_RAISED,
        fg=T.TEXT,
        insertbackground=T.ACCENT,
        bd=0,
        highlightthickness=1,
        highlightbackground=T.BORDER,
        highlightcolor=T.ACCENT,
        font=T.font(T.SIZE_BODY),
    )
    if width:
        widget.config(width=width)
    return widget


class RecipeEditor(tk.Frame):
    def __init__(self, parent, manager, on_close, **kwargs):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, **kwargs)
        self.manager = manager
        self.on_close = on_close

        self.filename = None
        # Parts of the recipe this form does not show, saved back unchanged.
        self.kept = {}
        self.ingredient_rows = []
        self.step_rows = []

        self._build()

    # -- layout ------------------------------------------------------------

    def _build(self):
        header = tk.Frame(self, bg=T.BG_SURFACE)
        header.pack(side=tk.TOP, fill=tk.X, pady=(0, T.SP_S))

        inner = tk.Frame(header, bg=T.BG_SURFACE)
        inner.pack(fill=tk.X, padx=T.SP_M, pady=T.SP_S)

        self.heading = tk.Label(
            inner, text=_("New recipe"), bg=T.BG_SURFACE, fg=T.TEXT, font=T.font(T.SIZE_H2, "bold")
        )
        self.heading.pack(side=tk.LEFT)

        Button(inner, _("Cancel"), command=self._cancel, variant="ghost", size=T.SIZE_SMALL).pack(
            side=tk.RIGHT
        )
        Button(inner, _("Save"), command=self._save, variant="primary", size=T.SIZE_SMALL).pack(
            side=tk.RIGHT, padx=(0, T.SP_S)
        )

        self.message = tk.Label(
            self,
            text="",
            bg=T.BG_DEEP,
            fg=T.DANGER,
            font=T.font(T.SIZE_SMALL),
            anchor="w",
            justify="left",
            wraplength=max(280, int(520 * T.SCALE)),
        )

        self.scroller = ScrollableFrame(self, bg=T.BG_DEEP)
        self.scroller.pack(fill=tk.BOTH, expand=True)
        body = self.scroller.inner

        details = tk.Frame(body, bg=T.BG_DEEP)
        details.pack(fill=tk.X, pady=(0, T.SP_S))
        details.grid_columnconfigure(0, weight=3, uniform="detail")
        details.grid_columnconfigure(1, weight=1, uniform="detail")

        self.field_title = self._field(details, _("Title"), 0, 0, span=2)
        self.field_time = self._field(details, _("Time"), 1, 0)
        self.field_serves = self._field(details, _("Serves"), 1, 1)
        self.field_source = self._field(details, _("Source"), 2, 0)
        self.field_tags = self._field(details, _("Tags, comma separated"), 2, 1)

        ing_head = tk.Frame(body, bg=T.BG_DEEP)
        ing_head.pack(fill=tk.X, pady=(T.SP_S, T.SP_XS))
        SectionTitle(ing_head, _("Ingredients")).pack(side=tk.LEFT)
        Button(
            ing_head,
            _("+ Add"),
            command=lambda: self.add_ingredient(),
            variant="ghost",
            size=T.SIZE_TINY,
        ).pack(side=tk.RIGHT)
        tk.Label(
            ing_head,
            text=_(
                "amount \u00b7 unit \u00b7 name, leave the amount empty for \u201cto taste\u201d"
            ),
            bg=T.BG_DEEP,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_TINY),
        ).pack(side=tk.LEFT, padx=(T.SP_M, 0))

        self.ingredients_box = tk.Frame(body, bg=T.BG_DEEP)
        self.ingredients_box.pack(fill=tk.X)

        step_head = tk.Frame(body, bg=T.BG_DEEP)
        step_head.pack(fill=tk.X, pady=(T.SP_M, T.SP_XS))
        SectionTitle(step_head, _("Method")).pack(side=tk.LEFT)
        Button(
            step_head,
            _("+ Add"),
            command=lambda: self.add_step(),
            variant="ghost",
            size=T.SIZE_TINY,
        ).pack(side=tk.RIGHT)

        self.steps_box = tk.Frame(body, bg=T.BG_DEEP)
        self.steps_box.pack(fill=tk.X)

        SectionTitle(body, _("Notes")).pack(anchor="w", pady=(T.SP_M, T.SP_XS))
        self.field_notes = tk.Text(
            body,
            height=3,
            bg=T.BG_RAISED,
            fg=T.TEXT,
            insertbackground=T.ACCENT,
            bd=0,
            highlightthickness=1,
            highlightbackground=T.BORDER,
            highlightcolor=T.ACCENT,
            font=T.font(T.SIZE_BODY),
            wrap="word",
        )
        self.field_notes.pack(fill=tk.X, pady=(0, T.SP_M))

    def _field(self, parent, caption, row, column, span=1):
        holder = tk.Frame(parent, bg=T.BG_DEEP)
        holder.grid(
            row=row,
            column=column,
            columnspan=span,
            sticky="ew",
            padx=(0, T.SP_S),
            pady=(0, T.SP_XS),
        )
        tk.Label(
            holder,
            text=caption,
            bg=T.BG_DEEP,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_TINY, "bold"),
            anchor="w",
        ).pack(anchor="w")
        field = _entry(holder)
        field.pack(fill=tk.X)
        return field

    # -- rows --------------------------------------------------------------

    def add_ingredient(self, amount="", unit="", name=""):
        row = tk.Frame(self.ingredients_box, bg=T.BG_DEEP)
        row.pack(fill=tk.X, pady=1)

        field_amount = _entry(row, width=6)
        field_amount.pack(side=tk.LEFT, padx=(0, 2))
        field_amount.insert(0, safe_text(amount))

        field_unit = _entry(row, width=6)
        field_unit.pack(side=tk.LEFT, padx=2)
        field_unit.insert(0, safe_text(unit))

        field_name = _entry(row)
        field_name.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)
        field_name.insert(0, safe_text(name))

        entry = {"frame": row, "amount": field_amount, "unit": field_unit, "name": field_name}
        self._add_remove_button(row, entry, self.ingredient_rows)
        self.ingredient_rows.append(entry)
        return entry

    def add_step(self, text=""):
        row = tk.Frame(self.steps_box, bg=T.BG_DEEP)
        row.pack(fill=tk.X, pady=1)

        number = tk.Label(
            row,
            text="%d" % (len(self.step_rows) + 1),
            bg=T.BG_DEEP,
            fg=T.ACCENT,
            font=T.font(T.SIZE_TINY, "bold"),
            width=2,
        )
        number.pack(side=tk.LEFT)

        field = _entry(row)
        field.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)
        field.insert(0, safe_text(text))

        entry = {"frame": row, "text": field, "number": number}
        self._add_remove_button(row, entry, self.step_rows)
        self.step_rows.append(entry)
        return entry

    def _add_remove_button(self, row, entry, collection):
        remove = tk.Label(
            row,
            text=T.icon("delete"),
            bg=T.BG_RAISED,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_SMALL),
            padx=T.SP_S,
            pady=2,
        )
        remove.pack(side=tk.RIGHT)
        bind_tap(remove, lambda: self._remove(entry, collection))
        remove.bind("<Enter>", lambda e: remove.config(fg=T.DANGER))
        remove.bind("<Leave>", lambda e: remove.config(fg=T.TEXT_DIM))

    def _remove(self, entry, collection):
        try:
            entry["frame"].destroy()
        except Exception:
            pass
        if entry in collection:
            collection.remove(entry)
        if collection is self.step_rows:
            self._renumber_steps()

    def _renumber_steps(self):
        for index, entry in enumerate(self.step_rows, 1):
            try:
                entry["number"].config(text="%d" % index)
            except Exception:
                pass

    def _clear_rows(self):
        for collection in (self.ingredient_rows, self.step_rows):
            for entry in list(collection):
                try:
                    entry["frame"].destroy()
                except Exception:
                    pass
            del collection[:]

    # -- loading and saving ------------------------------------------------

    def load(self, recipe=None, filename=None):
        """Show a recipe for editing, or empty fields for a new one."""
        self.filename = filename
        self.kept = dict(recipe or {})
        self._clear_rows()
        self.message.pack_forget()
        self.scroller.scroll_to_top()

        for field in (
            self.field_title,
            self.field_time,
            self.field_serves,
            self.field_source,
            self.field_tags,
        ):
            field.delete(0, tk.END)
        self.field_notes.delete("1.0", tk.END)

        if not recipe:
            self.heading.config(text=_("New recipe"))
            # Start with a few rows rather than an empty form: nothing on
            # screen gives no hint that anything can be added.
            for _row in range(3):
                self.add_ingredient()
            for _row in range(2):
                self.add_step()
            return

        self.heading.config(text=_("Editing {title}").format(title=safe_text(recipe.get("title"))))
        self.field_title.insert(0, safe_text(recipe.get("title")))
        self.field_time.insert(0, safe_text(recipe.get("time") or ""))
        self.field_serves.insert(0, safe_text(recipe.get("serves") or ""))
        self.field_source.insert(0, safe_text(recipe.get("source") or ""))
        self.field_tags.insert(0, ", ".join(recipe.get("tags") or []))
        self.field_notes.insert("1.0", safe_text(recipe.get("notes") or ""))

        for ingredient in recipe.get("ingredients") or []:
            amount = ingredient.get("amount")
            if amount is None:
                shown = ""
            elif float(amount) == int(amount):
                shown = "%d" % int(amount)
            else:
                shown = '{}'.format(amount)
            self.add_ingredient(shown, ingredient.get("unit") or "", ingredient.get("name") or "")
        for step in recipe.get("steps") or []:
            self.add_step(step)

        if not self.ingredient_rows:
            self.add_ingredient()
        if not self.step_rows:
            self.add_step()

    def collect(self):
        """Build a recipe from the fields. Returns (recipe, error)."""
        title = self.field_title.get().strip()
        if not title:
            return None, _("A recipe needs a title.")

        ingredients = []
        for index, row in enumerate(self.ingredient_rows, 1):
            name = row["name"].get().strip()
            amount_text = row["amount"].get().strip().replace(",", ".")
            unit = row["unit"].get().strip()

            if not name and not amount_text:
                continue  # an untouched row

            amount = None
            if amount_text:
                try:
                    amount = float(amount_text)
                    if not is_finite(amount):
                        raise ValueError(amount_text)
                except ValueError:
                    return None, _(
                        "Ingredient {n}: {amount} is not a number. Leave the amount "
                        "empty when there is no quantity."
                    ).format(n=index, amount=amount_text)
            if not name:
                return None, _("Ingredient {n} has an amount but no name.").format(n=index)

            ingredients.append({"amount": amount, "unit": unit or None, "name": name})

        steps = [row["text"].get().strip() for row in self.step_rows]
        steps = [step for step in steps if step]

        tags = [tag.strip() for tag in self.field_tags.get().split(",")]

        return {
            "title": title,
            "time": self.field_time.get().strip() or None,
            "prep": self.kept.get("prep"),
            "cook": self.kept.get("cook"),
            "serves": self.field_serves.get().strip() or None,
            "source": self.field_source.get().strip() or None,
            "tags": [tag for tag in tags if tag],
            "ingredients": ingredients,
            "steps": steps,
            "notes": self.field_notes.get("1.0", tk.END).strip(),
        }, None

    def _save(self):
        recipe, error = self.collect()
        if error:
            self._complain(error)
            return

        filename, error = self.manager.save(recipe, self.filename)
        if error:
            self._complain(error)
            return

        log.info("Saved recipe %s", filename)
        self.on_close(saved=filename)

    def _cancel(self):
        self.on_close(saved=None)

    def _complain(self, text):
        self.message.config(text=safe_text(text))
        self.message.pack(side=tk.TOP, fill=tk.X, pady=(0, T.SP_S), before=self.scroller)
