# -*- coding: utf-8 -*-
"""The "Keys" panel of the video screen: shortcuts and how to leave a film.

A film covers the whole screen in VLC's own window, so the dashboard's
buttons are out of reach until it stops; the keyboard (or a remote that
sends the same keys) is the way back. This panel says which keys do what,
from HOTKEYS, and whether they work over the video on this machine.
"""

from __future__ import absolute_import, division, print_function, unicode_literals

try:
    import Tkinter as tk
except ImportError:  # Python 3, for development checks
    import tkinter as tk

from dornix_dashboard import config
from dornix_dashboard.core import theme as T
from dornix_dashboard.core.i18n import N_, _
from dornix_dashboard.core.utils import which
from dornix_dashboard.ui.components import Button
from dornix_dashboard.core.compat import to_text

ACTION_LABELS = {
    "stop": N_("Stop the film and return to the dashboard"),
    "pause": N_("Pause / resume"),
    "seek_fwd": N_("Jump forward"),
    "seek_back": N_("Jump back"),
    "vol_up": N_("Louder"),
    "vol_down": N_("Quieter"),
    "audio_track": N_("Next audio track (language)"),
    "subtitles": N_("Next subtitles"),
    "next": N_("Next track or station"),
    "prev": N_("Previous track or station"),
    "sleep": N_("Sleep timer"),
}

_KEY_NAMES = {
    "Control": "Ctrl",
    "space": N_("Space"),
    "Right": "→",
    "Left": "←",
    "Up": "↑",
    "Down": "↓",
    "Escape": "Esc",
    "XF86AudioPlay": N_("Play media key"),
    "XF86AudioStop": N_("Stop media key"),
    "XF86AudioNext": N_("Next media key"),
    "XF86AudioPrev": N_("Previous media key"),
}


def key_text(key):
    """'Control+Right' -> 'Ctrl+→', as printed on a keyboard."""
    parts = []
    for part in to_text(key).split("+"):
        name = _KEY_NAMES.get(part)
        if name is not None:
            parts.append(_(name))
        elif len(part) == 1:
            parts.append(part.upper())
        else:
            parts.append(part)
    return "+".join(parts)


def global_keys_work():
    """True when the shortcuts reach the dashboard over the video window."""
    return bool(
        getattr(config, "HOTKEYS_ENABLED", True)
        and getattr(config, "GLOBAL_HOTKEYS", True)
        and which("xbindkeys")
    )


def rows():
    """[(keys text, what it does)] in the order of HOTKEYS, one row per action."""
    by_action = {}
    order = []
    for key, action, _description in getattr(config, "HOTKEYS", None) or []:
        if action not in by_action:
            by_action[action] = []
            order.append(action)
        by_action[action].append(key_text(key))
    result = []
    for action in order:
        label = ACTION_LABELS.get(action)
        result.append((", ".join(by_action[action]), _(label) if label else action))
    return result


def notes():
    lines = []
    if not getattr(config, "HOTKEYS_ENABLED", True):
        lines.append(_("Keyboard shortcuts are switched off (HOTKEYS_ENABLED)."))
    elif global_keys_work():
        lines.append(_("These keys work while a film covers the screen."))
    else:
        lines.append(
            _(
                "Over a playing film these keys need the xbindkeys program "
                "(sudo apt-get install xbindkeys), then a restart. Without it they "
                "work only while the dashboard has the focus."
            )
        )
    lines.append(_("Esc also stops the film when the dashboard has the focus."))
    lines.append(_("Change the keys in Settings > Keys."))
    return lines


def show(parent):
    """Open the panel over the window; a tap anywhere closes it."""
    top = parent.winfo_toplevel()
    layer = tk.Frame(top, bg=T.BG_DEEP)
    layer.place(x=0, y=0, relwidth=1, relheight=1)
    layer.lift()

    def close(_event=None):
        layer.unbind_all("<Escape>")
        layer.destroy()

    width = max(320, min(int(top.winfo_width() * 0.75), 760))
    panel = tk.Frame(layer, bg=T.BG_SURFACE, highlightthickness=1, highlightbackground=T.ACCENT_DIM)
    panel.place(relx=0.5, rely=0.5, anchor="center", width=width)

    head = tk.Frame(panel, bg=T.BG_SURFACE)
    head.pack(fill=tk.X, padx=T.SP_M, pady=(T.SP_M, T.SP_S))
    tk.Label(
        head,
        text=_("Keys while watching"),
        bg=T.BG_SURFACE,
        fg=T.TEXT,
        font=T.font(T.SIZE_H2, "bold"),
    ).pack(side=tk.LEFT)
    Button(head, _("Close"), command=close, variant="ghost", size=T.SIZE_SMALL).pack(side=tk.RIGHT)

    table = tk.Frame(panel, bg=T.BG_SURFACE)
    table.pack(fill=tk.X, padx=T.SP_M)
    table.grid_columnconfigure(1, weight=1)
    for row, (keys, label) in enumerate(rows()):
        tk.Label(
            table,
            text=keys,
            bg=T.BG_SURFACE,
            fg=T.ACCENT,
            font=T.font(T.SIZE_SMALL, "bold"),
            anchor="w",
            justify="left",
            wraplength=int(width * 0.4),
        ).grid(row=row, column=0, sticky="nw", padx=(0, T.SP_M), pady=1)
        tk.Label(
            table,
            text=label,
            bg=T.BG_SURFACE,
            fg=T.TEXT,
            font=T.font(T.SIZE_SMALL),
            anchor="w",
            justify="left",
            wraplength=int(width * 0.5),
        ).grid(row=row, column=1, sticky="nw", pady=1)

    for line in notes():
        tk.Label(
            panel,
            text=line,
            bg=T.BG_SURFACE,
            fg=T.TEXT_MUTED,
            font=T.font(T.SIZE_SMALL),
            anchor="w",
            justify="left",
            wraplength=width - 2 * T.SP_M,
        ).pack(fill=tk.X, padx=T.SP_M, pady=(T.SP_S, 0))
    tk.Frame(panel, bg=T.BG_SURFACE, height=T.SP_M).pack()

    layer.bind("<Button-1>", close)
    layer.bind_all("<Escape>", close)
    return layer
