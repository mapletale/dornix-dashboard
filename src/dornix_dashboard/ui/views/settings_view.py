# -*- coding: utf-8 -*-
"""Settings screen: every setting from core.settings_store, editable.

Sections on the left, the fields of one section on the right. Nothing is
written until Save; a field with a wrong value is marked in red and the
save is refused, so a typo can never leave the dashboard unable to start.
Saved values take effect after a restart, offered by a button here.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk
try:
    import tkFileDialog as filedialog
except ImportError:
    from tkinter import filedialog

from dornix_dashboard.core import settings_store as store
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import _, ngettext
from dornix_dashboard.core.compat import to_text
from dornix_dashboard.core.utils import get_logger
from dornix_dashboard.ui.components import Button, Card, FlowFrame, ScrollableFrame, SectionTitle
from dornix_dashboard.ui.widgets.dropdown import Dropdown

log = get_logger("SettingsView")


class Toggle(Button):
    """An on/off button: bigger to hit on a touch screen than a checkbox."""

    def __init__(self, parent, value=False, on_change=None, on_text=None, off_text=None, **kwargs):
        self.on_text = _("On") if on_text is None else on_text
        self.off_text = _("Off") if off_text is None else off_text
        self.on_change = on_change
        self.value = bool(value)
        Button.__init__(
            self, parent, self._caption(), command=self.flip, size=T.SIZE_SMALL, **kwargs
        )
        self._show()

    def _caption(self):
        return self.on_text if self.value else self.off_text

    def _show(self):
        self.set_text(self._caption())
        self.set_fg(T.ACCENT if self.value else T.TEXT_DIM)

    def flip(self):
        self.set(not self.value)
        if self.on_change:
            self.on_change()

    def set(self, value):
        self.value = bool(value)
        self._show()


class FieldEditor(object):
    """Widgets for one field; get()/set() speak the store's widget format."""

    def __init__(self, parent, field, on_change):
        self.field = field
        self.on_change = on_change
        self.frame = tk.Frame(parent, bg=T.BG_SURFACE)

        top = tk.Frame(self.frame, bg=T.BG_SURFACE)
        top.pack(fill=tk.X)
        tk.Label(
            top,
            text=_(field.label),
            bg=T.BG_SURFACE,
            fg=T.TEXT,
            font=T.font(T.SIZE_BODY, "bold"),
            anchor="w",
        ).pack(side=tk.LEFT)
        if field.help:
            tk.Label(
                self.frame,
                text=_(field.help),
                bg=T.BG_SURFACE,
                fg=T.TEXT_MUTED,
                font=T.font(T.SIZE_TINY),
                anchor="w",
                justify="left",
                wraplength=max(200, int(T.CONTENT_W * 0.55)),
            ).pack(fill=tk.X)

        self.body = tk.Frame(self.frame, bg=T.BG_SURFACE)
        self.body.pack(fill=tk.X, pady=(T.SP_XS, 0))
        self.message = tk.Label(
            self.frame,
            text="",
            bg=T.BG_SURFACE,
            fg=T.DANGER,
            font=T.font(T.SIZE_TINY, "bold"),
            anchor="w",
            justify="left",
        )
        self.message.pack(fill=tk.X)
        self._build()

    # -- widgets per kind ------------------------------------------------

    def _build(self):
        kind = self.field.kind
        if kind == "bool":
            self.toggle = Toggle(self.body, on_change=self.on_change)
            self.toggle.pack(side=tk.LEFT)
        elif kind == "choice" and self.field.dropdown:
            self.dropdown = Dropdown(
                self.body,
                [(value, _(label)) for value, label in self.field.choices],
                on_change=self.on_change,
                search=self.field.search() if self.field.search else None,
            )
            self.dropdown.pack(side=tk.LEFT)
        elif kind in ("choice", "multichoice"):
            # A flow of buttons: language and screen lists are too long for
            # one row on a small display.
            self.options = []
            flow = FlowFrame(self.body, bg=T.BG_SURFACE)
            flow.pack(fill=tk.X)
            for value, label in self.field.choices:
                text = _(label)
                button = Toggle(
                    flow,
                    on_text=text,
                    off_text=text,
                    on_change=lambda v=value: self._pick(v),
                )
                flow.add(button)
                self.options.append((value, button))
        elif self.field.multiline:
            self.text = tk.Text(
                self.body,
                height=5,
                wrap="none",
                bg=T.BG_RAISED,
                fg=T.TEXT,
                insertbackground=T.TEXT,
                relief="flat",
                font=T.font(T.SIZE_SMALL, "normal", T.FAMILY_MONO),
                padx=T.SP_S,
                pady=T.SP_XS,
            )
            self.text.pack(fill=tk.X)
            self.text.bind("<KeyRelease>", lambda e: self.on_change())
        else:
            self.var = tk.StringVar(value="")
            self.entry = tk.Entry(
                self.body,
                textvariable=self.var,
                bg=T.BG_RAISED,
                fg=T.TEXT,
                insertbackground=T.TEXT,
                relief="flat",
                font=T.font(T.SIZE_BODY),
            )
            if self.field.kind == "secret":
                self.entry.config(show="*")
            self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=T.SP_XS)
            self.entry.bind("<KeyRelease>", lambda e: self.on_change())
            if self.field.kind == "path":
                Button(
                    self.body, _("Browse"), command=self._browse, variant="ghost", size=T.SIZE_SMALL
                ).pack(side=tk.LEFT, padx=(T.SP_XS, 0))
            if self.field.kind == "secret":
                self.reveal = Toggle(
                    self.body, on_text=_("Hide"), off_text=_("Show"), on_change=self._reveal
                )
                self.reveal.pack(side=tk.LEFT, padx=(T.SP_XS, 0))

    def _pick(self, value):
        if self.field.kind == "choice":
            for option, button in self.options:
                button.set(option == value)
        self.on_change()

    def _reveal(self):
        self.entry.config(show="" if self.reveal.value else "*")

    def _browse(self):
        try:
            folder = filedialog.askdirectory(
                parent=self.frame,
                title=_(self.field.label),
                initialdir=self.var.get() or None,
                mustexist=False,
            )
        except Exception:
            log.exception("Folder dialog failed")
            return
        if folder:
            self.var.set(to_text(folder))
            self.on_change()

    # -- value in / out --------------------------------------------------

    def set(self, shown):
        kind = self.field.kind
        if kind == "bool":
            self.toggle.set(shown)
        elif kind == "choice" and self.field.dropdown:
            self.dropdown.set(shown)
        elif kind == "choice":
            for value, button in self.options:
                button.set(value == shown)
        elif kind == "multichoice":
            for value, button in self.options:
                button.set(value in (shown or []))
        elif self.field.multiline:
            self.text.delete("1.0", "end")
            self.text.insert("1.0", shown)
            lines = max(3, min(10, shown.count("\n") + 2))
            self.text.config(height=lines)
        else:
            self.var.set(shown)

    def get(self):
        kind = self.field.kind
        if kind == "bool":
            return self.toggle.value
        if kind == "choice" and self.field.dropdown:
            return self.dropdown.value
        if kind == "choice":
            for value, button in self.options:
                if button.value:
                    return value
            return None
        if kind == "multichoice":
            return [value for value, button in self.options if button.value]
        if self.field.multiline:
            return to_text(self.text.get("1.0", "end"))
        return to_text(self.var.get())

    def show_message(self, text, colour=None):
        self.message.config(text=text or "", fg=colour or T.DANGER)


class SettingsView(tk.Frame):
    def __init__(self, parent, on_restart=None, **kwargs):
        tk.Frame.__init__(self, parent, bg=T.BG_DEEP, **kwargs)
        self.on_restart = on_restart
        self.editors = {}
        self.section_frames = {}
        self.section_buttons = {}
        self.section_of = {}
        self.current_section = None
        self.saved_pending_restart = False
        self._loading = False
        self._build()
        self.load()

    def _build(self):
        header = tk.Frame(self, bg=T.BG_DEEP)
        header.pack(fill=tk.X, padx=T.SP_L, pady=(T.SP_L, T.SP_S))
        tk.Label(
            header, text=_("SETTINGS"), bg=T.BG_DEEP, fg=T.TEXT, font=T.font(T.SIZE_H1, "bold")
        ).pack(side=tk.LEFT)
        self.file_label = tk.Label(
            header, text="", bg=T.BG_DEEP, fg=T.TEXT_DIM, font=T.font(T.SIZE_TINY)
        )
        self.file_label.pack(side=tk.RIGHT)

        footer = tk.Frame(self, bg=T.BG_DEEP)
        footer.pack(side=tk.BOTTOM, fill=tk.X, padx=T.SP_L, pady=(0, T.SP_L))
        # Buttons are packed before the status text so that a long
        # (translated) message wraps instead of squeezing them.
        self.btn_save = Button(
            footer, _("Save"), command=self.save, variant="primary", size=T.SIZE_SMALL
        )
        self.btn_save.pack(side=tk.RIGHT, padx=(T.SP_XS, 0))
        self.btn_discard = Button(
            footer, _("Undo changes"), command=self.load, variant="ghost", size=T.SIZE_SMALL
        )
        self.btn_discard.pack(side=tk.RIGHT, padx=(T.SP_XS, 0))
        self.btn_restart = Button(
            footer, _("Restart now"), command=self.restart, variant="primary", size=T.SIZE_SMALL
        )
        self.status = tk.Label(
            footer,
            text="",
            bg=T.BG_DEEP,
            fg=T.TEXT_MUTED,
            font=T.font(T.SIZE_SMALL),
            anchor="w",
            justify="left",
        )
        self.status.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.status.bind(
            "<Configure>", lambda e: self.status.config(wraplength=max(100, e.width - 4))
        )

        body = tk.Frame(self, bg=T.BG_DEEP)
        body.pack(fill=tk.BOTH, expand=True, padx=T.SP_L, pady=(0, T.SP_S))

        # The section list scrolls: with every option there are more
        # sections than fit beside a short (800x480) screen.
        menu_scroll = ScrollableFrame(body, bg=T.BG_DEEP, fit_width=True)
        menu_scroll.pack(side=tk.LEFT, fill=tk.Y, padx=(0, T.SP_M))
        menu = menu_scroll.inner
        self.menu_scroll = menu_scroll
        card = Card(body)
        card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.scroll = ScrollableFrame(card.inner, bg=T.BG_SURFACE)
        self.scroll.pack(fill=tk.BOTH, expand=True)

        for title, fields in store.SECTIONS:
            button = Button(
                menu,
                _(title),
                variant="ghost",
                size=T.SIZE_SMALL,
                command=lambda t=title: self.show_section(t),
            )
            button.pack(fill=tk.X, pady=(0, T.SP_XS))
            self.section_buttons[title] = button

            frame = tk.Frame(self.scroll.inner, bg=T.BG_SURFACE)
            SectionTitle(frame, _(title)).pack(anchor="w", pady=(0, T.SP_S))
            for field in fields:
                editor = FieldEditor(frame, field, self._changed)
                editor.frame.pack(fill=tk.X, pady=(0, T.SP_M))
                self.editors[field.key] = editor
                self.section_of[field.key] = title
            self.section_frames[title] = frame

        self.show_section(store.SECTIONS[0][0])

    def show_section(self, title):
        if self.current_section == title:
            return
        if self.current_section:
            self.section_frames[self.current_section].pack_forget()
            self.section_buttons[self.current_section].set_fg(T.TEXT_MUTED)
        self.section_frames[title].pack(fill=tk.BOTH, expand=True)
        self.section_buttons[title].set_fg(T.ACCENT)
        self.current_section = title
        try:
            self.scroll.scroll_to_top()
        except Exception:
            pass

    # -- data ------------------------------------------------------------

    def load(self):
        """Fill every field from the settings files (also: undo changes)."""
        self._loading = True
        try:
            values = store.current_values()
            for key, editor in self.editors.items():
                editor.set(store.format_value(editor.field, values.get(key)))
                editor.show_message("")
        finally:
            self._loading = False
        self.file_label.config(text=_("File: {path}").format(path=to_text(store.target_path())))
        problem = store.file_error()
        if problem:
            self._set_status(
                _("The settings file has an error and is not used: {error}").format(error=problem),
                T.DANGER,
            )
        elif not self.saved_pending_restart:
            self._set_status(
                _("Changes are saved to your personal settings file and apply after a restart.")
            )

    def refresh(self):
        """Called when the screen is shown; keeps unsaved edits."""

    def _changed(self):
        if not self._loading:
            self._set_status(_("Unsaved changes."), T.WARNING)

    def _set_status(self, text, colour=None):
        self.status.config(text=text, fg=colour or T.TEXT_MUTED)

    def collect(self):
        raw = dict((key, editor.get()) for key, editor in self.editors.items())
        return store.parse_all(raw)

    def save(self):
        values, errors = self.collect()
        for key, editor in self.editors.items():
            editor.show_message(errors.get(key, ""))
        if errors:
            first = next(field.key for field in store.FIELDS if field.key in errors)
            self.show_section(self.section_of[first])
            self._set_status(
                ngettext(
                    "Not saved: {n} field needs fixing.",
                    "Not saved: {n} fields need fixing.",
                    len(errors),
                ).format(n=len(errors)),
                T.DANGER,
            )
            return False
        for key, note in store.warnings_for(values).items():
            self.editors[key].show_message(note, T.WARNING)
        try:
            path = store.save(values)
        except EnvironmentError as exc:
            log.exception("Could not save settings")
            self._set_status(_("Could not save: {error}").format(error=to_text(exc)), T.DANGER)
            return False
        self.saved_pending_restart = True
        self._set_status(
            _("Saved to {path}. Restart to apply.").format(path=to_text(path)), T.SUCCESS
        )
        self.file_label.config(text=_("File: {path}").format(path=to_text(path)))
        if self.on_restart and not self.btn_restart.winfo_ismapped():
            self.btn_restart.pack(side=tk.RIGHT, padx=(T.SP_XS, 0), before=self.btn_discard)
        return True

    def restart(self):
        if self.on_restart:
            self.on_restart()
