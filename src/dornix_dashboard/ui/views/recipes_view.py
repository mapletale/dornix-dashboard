# -*- coding: utf-8 -*-
"""Recipe browser: list on the left, a working recipe card on the right.

The card is meant to be used while cooking, so ingredients are set larger
than body text, each one can be ticked off, and the batch multiplier
rewrites the quantities in place.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk
try:
    import tkMessageBox as messagebox
except ImportError:
    from tkinter import messagebox

from dornix_dashboard import config
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _, ngettext
from dornix_dashboard.core.recipes import (
    find_durations,
    format_amount,
    format_ingredient,
    scale_recipe,
)
from dornix_dashboard.core.timers import describe_duration
from dornix_dashboard.core.utils import get_logger
from dornix_dashboard.ui.components import (
    Button,
    Chip,
    ScrollableFrame,
    SectionTitle,
    bind_tap,
    safe_text,
    truncate,
)

log = get_logger("RecipesView")

PLACEHOLDER = "\u2014"


class RecipesView(tk.Frame):
    def __init__(self, parent, recipe_manager, timer_service=None, shopping=None, **kwargs):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, **kwargs)
        self.manager = recipe_manager
        # Optional: without them the step timers and the shopping button
        # are simply not shown.
        self.timers = timer_service
        self.shopping = shopping
        self.index = 0
        self.factor = 1
        self.recipe = None
        self.checked = set()
        self.ingredient_rows = []
        self._build()
        self.reload()

    def _build(self):
        body = tk.Frame(self, bg=T.BG_DEEP)
        body.pack(fill=tk.BOTH, expand=True, padx=T.SP_M, pady=T.SP_M)

        sidebar = tk.Frame(body, bg=T.BG_SURFACE, width=max(170, int(200 * T.SCALE)))
        sidebar.pack(side=tk.LEFT, fill=tk.Y)
        sidebar.pack_propagate(False)

        header = tk.Frame(sidebar, bg=T.BG_SURFACE)
        header.pack(fill=tk.X, padx=T.SP_M, pady=T.SP_S)
        SectionTitle(header, _("Recipes")).pack(side=tk.LEFT)
        Button(header, _("Reload"), command=self.reload, variant="ghost", size=T.SIZE_TINY).pack(
            side=tk.RIGHT
        )

        self.listbox = tk.Listbox(
            sidebar,
            bg=T.BG_SURFACE,
            fg=T.TEXT_MUTED,
            selectbackground=T.ACCENT_DIM,
            selectforeground=T.TEXT,
            bd=0,
            highlightthickness=0,
            activestyle="none",
            font=T.font(T.SIZE_SMALL),
            exportselection=False,
        )
        self.listbox.pack(fill=tk.BOTH, expand=True, padx=T.SP_S, pady=(0, T.SP_S))
        self.listbox.bind("<<ListboxSelect>>", self._on_select)

        actions = tk.Frame(sidebar, bg=T.BG_SURFACE)
        actions.pack(fill=tk.X, side=tk.BOTTOM, padx=T.SP_S, pady=(0, T.SP_S))
        for column in range(3):
            actions.grid_columnconfigure(column, weight=1, uniform="act")

        # Narrow padding: three translated words share a narrow sidebar.
        compact = {"size": T.SIZE_TINY, "padx": T.SP_XS}
        Button(actions, _("New"), command=self.new_recipe, variant="primary", **compact).grid(
            row=0, column=0, sticky="ew", padx=1
        )
        Button(actions, _("Edit"), command=self.edit_recipe, **compact).grid(
            row=0, column=1, sticky="ew", padx=1
        )
        Button(actions, _("Delete"), command=self.delete_recipe, variant="danger", **compact).grid(
            row=0, column=2, sticky="ew", padx=1
        )
        self.btn_examples = Button(
            actions, _("Add example recipes"), command=self.add_examples, variant="ghost", **compact
        )
        self.btn_examples.grid(row=1, column=0, columnspan=3, sticky="ew", padx=1, pady=(2, 0))
        # A long translation wraps to two lines instead of being cut off
        # at the edges of the narrow list column.
        self.btn_examples.label.config(justify="center")
        self.btn_examples.bind(
            "<Configure>",
            lambda e: self.btn_examples.label.config(wraplength=max(60, e.width - 2 * T.SP_XS)),
        )

        self.body = body
        self.card = tk.Frame(body, bg=T.BG_SURFACE)
        self.card.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(T.SP_M, 0))
        self._build_card()

        # Built on first use: it is a lot of widgets for a screen that is
        # mostly used for reading.
        self.editor = None

    def _build_card(self):
        head = tk.Frame(self.card, bg=T.BG_SURFACE)
        head.pack(fill=tk.X, padx=T.SP_L, pady=(T.SP_L, T.SP_S))

        titles = tk.Frame(head, bg=T.BG_SURFACE)
        titles.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.title_label = tk.Label(
            titles,
            text=PLACEHOLDER,
            bg=T.BG_SURFACE,
            fg=T.GOLD,
            font=T.font(T.SIZE_H1, "bold"),
            anchor="w",
            justify="left",
        )
        self.title_label.pack(anchor="w")

        self.source_label = tk.Label(
            titles, text="", bg=T.BG_SURFACE, fg=T.TEXT_DIM, font=T.font(T.SIZE_TINY), anchor="w"
        )
        self.source_label.pack(anchor="w")

        nav = tk.Frame(head, bg=T.BG_SURFACE)
        nav.pack(side=tk.RIGHT)
        Button(nav, T.icon("right"), command=self.next, size=T.SIZE_H2, width=2).pack(side=tk.RIGHT)
        Button(nav, T.icon("left"), command=self.previous, size=T.SIZE_H2, width=2).pack(
            side=tk.RIGHT, padx=(0, 2)
        )

        # Batch multipliers sit right above the ingredients they affect.
        self.scale_bar = tk.Frame(head, bg=T.BG_SURFACE)
        self.scale_bar.pack(side=tk.RIGHT, padx=(0, T.SP_L))
        self.scale_buttons = {}
        for factor in config.RECIPE_SCALE_FACTORS:
            caption = "x%s" % format_amount(factor)
            button = tk.Label(
                self.scale_bar,
                text=caption,
                bg=T.BG_RAISED,
                fg=T.TEXT_MUTED,
                font=T.font(T.SIZE_SMALL, "bold"),
                padx=T.SP_M,
                pady=T.SP_XS,
            )
            button.pack(side=tk.LEFT, padx=1)
            button.bind("<Button-1>", lambda e, f=factor: self.set_factor(f))
            self.scale_buttons[factor] = button

        self.warning_label = tk.Label(
            self.card,
            text="",
            bg=T.BG_SURFACE,
            fg=T.WARNING,
            font=T.font(T.SIZE_SMALL),
            anchor="w",
            justify="left",
            wraplength=max(300, int(600 * T.SCALE)),
        )

        self.chips = tk.Frame(self.card, bg=T.BG_SURFACE)
        self.chips.pack(fill=tk.X, padx=T.SP_L, pady=(0, T.SP_M))

        tk.Frame(self.card, bg=T.BORDER, height=1).pack(fill=tk.X, padx=T.SP_L)

        self.scroller = ScrollableFrame(self.card, bg=T.BG_SURFACE)
        self.scroller.pack(fill=tk.BOTH, expand=True, padx=T.SP_L, pady=T.SP_M)

        content = self.scroller.inner
        columns = tk.Frame(content, bg=T.BG_SURFACE)
        columns.pack(fill=tk.BOTH, expand=True)

        # Ingredients get a column of their own so they can be scanned
        # without reading through the method.
        self.ingredients_column = tk.Frame(
            columns, bg=T.BG_SURFACE, width=max(190, int(250 * T.SCALE))
        )
        self.ingredients_column.pack(side=tk.LEFT, fill=tk.Y, anchor="n")
        self.ingredients_column.pack_propagate(False)

        ing_head = tk.Frame(self.ingredients_column, bg=T.BG_SURFACE)
        ing_head.pack(fill=tk.X, pady=(0, T.SP_S))
        SectionTitle(ing_head, _("Ingredients")).pack(side=tk.LEFT)
        self.clear_checks = tk.Label(
            ing_head,
            text=_("clear"),
            bg=T.BG_SURFACE,
            fg=T.TEXT_DIM,
            font=T.font(T.SIZE_TINY, "bold"),
        )
        self.clear_checks.pack(side=tk.RIGHT)
        self.clear_checks.bind("<Button-1>", lambda e: self.reset_checks())

        # Everything not ticked off goes on the shopping list: tick what
        # is in the cupboard, then one tap for the rest.
        self.to_list = tk.Label(
            self.ingredients_column,
            text="",
            bg=T.BG_RAISED,
            fg=T.ACCENT,
            font=T.font(T.SIZE_TINY, "bold"),
            padx=T.SP_S,
            pady=max(2, T.SP_XS // 2),
            anchor="w",
        )
        if self.shopping is not None:
            self.to_list.pack(side=tk.BOTTOM, fill=tk.X, pady=(T.SP_S, 0))
            self.to_list.bind("<Button-1>", lambda e: self.add_missing_to_list())

        self.ingredients_body = tk.Frame(self.ingredients_column, bg=T.BG_SURFACE)
        self.ingredients_body.pack(fill=tk.BOTH, expand=True)

        self.steps_column = tk.Frame(columns, bg=T.BG_SURFACE)
        self.steps_column.pack(
            side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(T.SP_L, 0), anchor="n"
        )
        SectionTitle(self.steps_column, _("Method")).pack(anchor="w", pady=(0, T.SP_S))
        self.steps_body = tk.Frame(self.steps_column, bg=T.BG_SURFACE)
        self.steps_body.pack(fill=tk.BOTH, expand=True)

        self.notes_frame = tk.Frame(content, bg=T.BG_SURFACE)
        self.notes_frame.pack(fill=tk.X, pady=(T.SP_L, 0))
        SectionTitle(self.notes_frame, _("Notes")).pack(anchor="w")
        self.notes_label = tk.Label(
            self.notes_frame,
            text="",
            bg=T.BG_SURFACE,
            fg=T.TEXT_MUTED,
            font=T.font(T.SIZE_SMALL),
            anchor="w",
            justify="left",
        )
        self.notes_label.pack(anchor="w", fill=tk.X, pady=(T.SP_XS, 0))

        self.bind("<Configure>", self._on_resize)

    def _on_resize(self, event):
        self.notes_label.config(wraplength=max(200, event.width - int(120 * T.SCALE)))

    # -- data --------------------------------------------------------------

    def reload(self):
        try:
            self.manager.refresh_list()
            self.listbox.delete(0, tk.END)

            if self.manager.get_count() == 0:
                self.listbox.insert(tk.END, "  " + _("No recipes"))
                self.listbox.itemconfig(tk.END, fg=T.TEXT_DIM)
            else:
                for title in self.manager.get_titles():
                    self.listbox.insert(tk.END, "  " + truncate(title, 22))

            self.show(self.index)
        except Exception:
            log.exception("Could not reload recipes")

    def show(self, index):
        count = self.manager.get_count()
        if count:
            new_index = index % count
            if new_index != self.index and config.RECIPE_RESET_CHECKS_ON_SWITCH:
                self.checked = set()
            self.index = new_index
            self.listbox.selection_clear(0, tk.END)
            self.listbox.selection_set(self.index)
            self.listbox.see(self.index)

        self.recipe = self.manager.get_recipe(self.index if count else -1)
        self._render()
        self.scroller.scroll_to_top()

    def refresh(self):
        if self.recipe is None:
            self.reload()
        else:
            self._render()

    def set_factor(self, factor):
        self.factor = factor
        self._render()

    def reset_checks(self):
        self.checked = set()
        self._paint_checks()

    def toggle_check(self, position):
        if position in self.checked:
            self.checked.discard(position)
        else:
            self.checked.add(position)
        self._paint_checks()

    # -- rendering ---------------------------------------------------------

    def _render(self):
        recipe = self.recipe or {}
        scaled = scale_recipe(recipe, self.factor)

        self.title_label.config(text=safe_text(scaled.get("title")) or PLACEHOLDER)
        source = scaled.get("source")
        self.source_label.config(
            text=_("from {source}").format(source=safe_text(source)) if source else ""
        )

        for factor, button in self.scale_buttons.items():
            active = factor == self.factor
            button.config(
                bg=T.ACCENT_DIM if active else T.BG_RAISED, fg=T.TEXT if active else T.TEXT_MUTED
            )

        # A broken file says so, with the line and column from the JSON
        # parser, instead of showing an empty card that looks like a
        # recipe with nothing in it.
        error = recipe.get("error")
        if error:
            self.warning_label.config(
                text=safe_text(error)
                + "\n\n"
                + _("Fix the file in a text editor (or with tui_recipes.py) and press Reload.")
            )
            self.warning_label.pack(fill=tk.X, padx=T.SP_L, pady=(0, T.SP_S), before=self.chips)
        else:
            self.warning_label.pack_forget()

        self._render_chips(recipe, scaled)
        self._render_ingredients(scaled.get("ingredients") or [])
        self._render_steps(scaled.get("steps") or [])

        notes = safe_text(scaled.get("notes") or "")
        if notes:
            self.notes_frame.pack(fill=tk.X, pady=(T.SP_L, 0))
            self.notes_label.config(text=notes)
        else:
            self.notes_frame.pack_forget()

    def _render_chips(self, recipe, scaled):
        for widget in self.chips.winfo_children():
            widget.destroy()

        # Time and servings always appear, with a dash when the file does
        # not say, so the row does not jump about between recipes.
        self._chip(
            _("Time"),
            scaled.get("time") or PLACEHOLDER,
            T.ACCENT if scaled.get("time") else T.TEXT_DIM,
        )

        serves = scaled.get("serves")
        original = recipe.get("serves")
        if serves and self.factor > 1 and original:
            label = _("{now} (was {before})").format(
                now=safe_text(serves), before=safe_text(original)
            )
            self._chip(_("Serves"), label, T.WARNING)
        else:
            self._chip(_("Serves"), serves or PLACEHOLDER, T.ACCENT if serves else T.TEXT_DIM)

        if scaled.get("prep"):
            self._chip(_("Prep"), scaled["prep"], T.TEXT_MUTED)
        if scaled.get("cook"):
            self._chip(_("Cook"), scaled["cook"], T.TEXT_MUTED)
        for tag in (scaled.get("tags") or [])[:4]:
            Chip(self.chips, safe_text(tag), colour=T.GOLD).pack(side=tk.LEFT, padx=(0, T.SP_XS))

    def _chip(self, label, value, colour):
        Chip(self.chips, '{} {}'.format(label, safe_text(value)), colour=colour).pack(
            side=tk.LEFT, padx=(0, T.SP_XS)
        )

    def _render_ingredients(self, ingredients):
        for widget in self.ingredients_body.winfo_children():
            widget.destroy()
        self.ingredient_rows = []

        if not ingredients:
            tk.Label(
                self.ingredients_body,
                text=_("Not listed"),
                bg=T.BG_SURFACE,
                fg=T.TEXT_DIM,
                font=T.font(T.SIZE_RECIPE_INGREDIENT),
            ).pack(anchor="w")
            self.clear_checks.config(text="")
            self._paint_to_list()
            return

        self.clear_checks.config(text=_("clear"))
        wrap = max(140, int(190 * T.SCALE))

        for position, line in enumerate(ingredients):
            row = tk.Frame(self.ingredients_body, bg=T.BG_SURFACE)
            row.pack(fill=tk.X, pady=1)

            box = tk.Label(
                row,
                text=T.icon("unchecked"),
                bg=T.BG_SURFACE,
                fg=T.TEXT_DIM,
                font=T.font(T.SIZE_RECIPE_INGREDIENT),
            )
            box.pack(side=tk.LEFT, padx=(0, T.SP_S), anchor="n")

            # An ingredient is amount, unit and name, not a string. Passing
            # the dict to safe_text produced an empty label, so the list
            # showed checkboxes with nothing beside them.
            text = tk.Label(
                row,
                text=format_ingredient(line),
                bg=T.BG_SURFACE,
                fg=T.TEXT,
                font=T.font(T.SIZE_RECIPE_INGREDIENT),
                anchor="w",
                justify="left",
                wraplength=wrap,
            )
            text.pack(side=tk.LEFT, fill=tk.X, expand=True)

            self.ingredient_rows.append({"box": box, "text": text})

            bind_tap((row, box, text), lambda p=position: self.toggle_check(p))

        self._paint_checks()

    def _paint_checks(self):
        """Repaint tick marks without rebuilding the rows."""
        for position, row in enumerate(self.ingredient_rows):
            ticked = position in self.checked
            try:
                row["box"].config(
                    text=T.icon("checked") if ticked else T.icon("unchecked"),
                    fg=T.SUCCESS if ticked else T.TEXT_DIM,
                )
                row["text"].config(fg=T.TEXT_DIM if ticked else T.TEXT)
            except Exception:
                pass

        done = len(self.checked)
        total = len(self.ingredient_rows)
        if total and done:
            self.clear_checks.config(
                text=_("clear ({done}/{total})").format(done=done, total=total), fg=T.SUCCESS
            )
        elif total:
            self.clear_checks.config(text=_("clear"), fg=T.TEXT_DIM)
        self._paint_to_list()

    def _render_steps(self, steps):
        for widget in self.steps_body.winfo_children():
            widget.destroy()

        if not steps:
            tk.Label(
                self.steps_body,
                text=_("No steps in this file"),
                bg=T.BG_SURFACE,
                fg=T.TEXT_DIM,
                font=T.font(T.SIZE_SMALL),
            ).pack(anchor="w")
            return

        wrap = max(220, int(360 * T.SCALE))
        for number, line in enumerate(steps, 1):
            row = tk.Frame(self.steps_body, bg=T.BG_SURFACE)
            row.pack(fill=tk.X, pady=(0, T.SP_S))
            tk.Label(
                row,
                text="%d" % number,
                bg=T.BG_RAISED,
                fg=T.ACCENT,
                font=T.font(T.SIZE_TINY, "bold"),
                width=2,
                pady=1,
            ).pack(side=tk.LEFT, padx=(0, T.SP_S), anchor="n")
            text_column = tk.Frame(row, bg=T.BG_SURFACE)
            text_column.pack(side=tk.LEFT, fill=tk.X, expand=True)
            tk.Label(
                text_column,
                text=safe_text(line),
                bg=T.BG_SURFACE,
                fg=T.TEXT,
                font=T.font(T.SIZE_RECIPE_STEP),
                anchor="w",
                justify="left",
                wraplength=wrap,
            ).pack(fill=tk.X)
            if self.timers is not None:
                self._step_timers(text_column, line, number)

    def _step_timers(self, parent, line, number):
        """A button for every time the step mentions: one tap, one timer."""
        durations = find_durations(line)
        if not durations:
            return
        holder = tk.Frame(parent, bg=T.BG_SURFACE)
        holder.pack(anchor="w", pady=(T.SP_XS, 0))
        title = safe_text((self.recipe or {}).get("title"))
        for _start, _end, seconds in durations[:4]:
            label = _("{recipe}, step {n}").format(recipe=truncate(title, 18), n=number)
            chip = tk.Label(
                holder,
                text="%s %s" % (T.icon("clock"), describe_duration(seconds)),
                bg=T.BG_RAISED,
                fg=T.ACCENT,
                font=T.font(T.SIZE_SMALL, "bold"),
                padx=T.SP_S,
                pady=max(2, T.SP_XS // 2),
            )
            chip.pack(side=tk.LEFT, padx=(0, T.SP_XS))
            bind_tap(chip, lambda c=chip, s=seconds, t=label: self._start_step_timer(c, s, t))

    def _start_step_timer(self, chip, seconds, label):
        text = chip.cget("text")
        if self.timers.start(seconds, label) is None:
            chip.config(text=_("Too many timers"), fg=T.WARNING)
        else:
            chip.config(text="%s %s" % (T.icon("check"), _("Started")), fg=T.SUCCESS)
        chip.after(2500, lambda: chip.winfo_exists() and chip.config(text=text, fg=T.ACCENT))

    # -- shopping list -----------------------------------------------------

    def _missing_lines(self):
        scaled = scale_recipe(self.recipe or {}, self.factor)
        lines = []
        for position, ingredient in enumerate(scaled.get("ingredients") or []):
            if position not in self.checked:
                line = format_ingredient(ingredient).strip()
                if line:
                    lines.append(line)
        return lines

    def _paint_to_list(self):
        if self.shopping is None:
            return
        count = len(self._missing_lines()) if self.recipe and not self.recipe.get("error") else 0
        if count:
            self.to_list.config(
                text="+ " + _("Shopping list ({n})").format(n=count), fg=T.ACCENT, bg=T.BG_RAISED
            )
        else:
            self.to_list.config(text="", bg=T.BG_SURFACE)

    def add_missing_to_list(self):
        """Put every ingredient not ticked off on the shopping list."""
        lines = self._missing_lines()
        if not lines:
            return 0
        added = self.shopping.add_many(lines, source=safe_text((self.recipe or {}).get("title")))
        self.to_list.config(
            text="%s %s" % (T.icon("check"), _("Added to the list: {n}").format(n=added)),
            fg=T.SUCCESS,
        )
        self.after(2500, self._paint_to_list)
        return added

    # -- navigation --------------------------------------------------------

    def add_examples(self):
        added = self.manager.install_samples()
        self.reload()
        if added:
            text = ngettext("{n} recipe added", "{n} recipes added", added).format(n=added)
        else:
            text = _("The examples are already here")
        self.btn_examples.set_text(text)
        self.after(4000, lambda: self.btn_examples.set_text(_("Add example recipes")))

    def new_recipe(self):
        self._open_editor(None, None)

    def edit_recipe(self):
        if not self.manager.get_count():
            return
        filename = self.manager.files[self.index]
        recipe = self.manager.get_recipe(self.index)
        if recipe.get("error"):
            # Opening a file that could not be read would show empty
            # fields, and Save would then overwrite the real content.
            messagebox.showwarning(
                _("Cannot edit"),
                _("This file could not be read, so editing it here would lose its content.")
                + "\n\n"
                + safe_text(recipe["error"]),
            )
            return
        self._open_editor(recipe, filename)

    def _open_editor(self, recipe, filename):
        if self.editor is None:
            from dornix_dashboard.ui.views.recipe_editor import RecipeEditor

            self.editor = RecipeEditor(self.body, self.manager, on_close=self._editor_closed)

        self.card.pack_forget()
        self.editor.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(T.SP_M, 0))
        self.editor.load(recipe, filename)

    def _editor_closed(self, saved=None):
        self.editor.pack_forget()
        self.card.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(T.SP_M, 0))
        self.reload()
        if saved:
            # Land on what was just saved rather than wherever the list
            # happened to be.
            self.show(self.manager.index_of(saved))

    def delete_recipe(self):
        if not self.manager.get_count():
            return
        filename = self.manager.files[self.index]
        recipe = self.manager.get_recipe(self.index)
        if not messagebox.askyesno(
            _("Delete recipe"),
            _("Delete permanently?\n\n{name}\n\nThis cannot be undone.").format(
                name=safe_text(recipe.get("title") or filename)
            ),
        ):
            return

        ok, error = self.manager.delete(filename)
        if not ok:
            messagebox.showerror(_("Could not delete"), error or "")
            return
        self.index = max(0, self.index - 1)
        self.checked = set()
        self.reload()

    def _on_select(self, _event=None):
        selection = self.listbox.curselection()
        if selection:
            self.show(int(selection[0]))

    def next(self, _event=None):
        self.show(self.index + 1)

    def previous(self, _event=None):
        self.show(self.index - 1)
